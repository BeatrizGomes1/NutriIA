from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest

from app.db.models import ProductRecord, UserObjective, UserProfileRecord
from app.services.open_food_facts import OpenFoodFactsClient
from app.services.recommendation_service import (
    ProductRatingService,
    RecommendationService,
)


def _fake_session_factory(
    *,
    profile_row=None,
    product_rows=None,
    avoided_ids=None,
    rating_rows=None,
    product_lookup=None,
):
    product_rows = product_rows or []
    avoided_ids = avoided_ids or []
    rating_rows = rating_rows or []
    product_lookup = product_lookup or {}

    class FakeSession:
        def __init__(self):
            self._scalar_calls = 0
            self.executed = []

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def begin(self):
            return self

        def get(self, model, key):
            if model is UserProfileRecord:
                return profile_row
            if model is ProductRecord:
                return product_lookup.get(key)
            return None

        def scalars(self, _stmt):
            self._scalar_calls += 1
            if self._scalar_calls == 1:
                return list(product_rows)
            return list(avoided_ids)

        def execute(self, stmt):
            self.executed.append(stmt)
            return list(rating_rows)

        def flush(self):
            pass

    session = FakeSession()
    return (lambda: session), session


def test_recommendation_service_filters_ranks_and_paginates():
    uid = uuid4()
    pid_1 = uuid4()
    pid_2 = uuid4()
    profile_row = SimpleNamespace(
        id=uid,
        name_or_nickname="Juliana",
        email="juliana@example.com",
        age_range="25-34",
        onboarding_completed=True,
        objective=UserObjective.WEIGHT_LOSS,
        declared_allergies=["amendoim"],
        avoided_ingredients=["açúcar"],
        food_preferences=["sem lactose", "baixo sódio"],
    )
    prod_1 = SimpleNamespace(
        id=pid_1,
        ean="7891025101017",
        name="Iogurte natural zero lactose",
        brand="Verde Campo",
        category="laticinios",
        serving_information={"serving_size": "170 g"},
        nutrition_table={
            "schema_version": 2,
            "values": {
                "basis": "per_100g",
                "calories_kcal": 58.0,
                "sugars_g": 0.0,
                "protein_g": 6.0,
                "sodium_mg": 45.0,
            },
            "food_safety": {"ingredients_status": "complete"},
        },
        ingredients_raw="Leite desnatado, enzima lactase, fermento lácteo",
        ingredients_normalized=["leite desnatado", "enzima lactase", "fermento lacteo"],
    )
    prod_2 = SimpleNamespace(
        id=pid_2,
        ean="7891025202013",
        name="Pasta de amendoim",
        brand="Marca",
        category="snacks",
        serving_information=None,
        nutrition_table={
            "schema_version": 2,
            "values": {
                "basis": "per_100g",
                "calories_kcal": 580.0,
                "sugars_g": 4.0,
                "protein_g": 26.0,
                "sodium_mg": 10.0,
            },
            "food_safety": {"ingredients_status": "complete"},
        },
        ingredients_raw="Amendoim torrado",
        ingredients_normalized=["amendoim torrado"],
    )

    factory, _ = _fake_session_factory(
        profile_row=profile_row,
        product_rows=[prod_1, prod_2],
        rating_rows=[(pid_1, 48, 4.7, 44, 48)],
    )
    service = RecommendationService(session_factory=factory)

    outcome = service.recommend(uid, limit=10, offset=0)

    assert outcome.selected_category == "todos"
    assert outcome.total == 1
    assert len(outcome.items) == 1
    assert outcome.items[0].product.id == str(pid_1)
    assert outcome.items[0].recommendation_percentage == 92
    assert outcome.items[0].evaluations_count == 48
    assert "Sem lactose" in outcome.items[0].tags


def test_recommendation_service_raises_lookup_for_unknown_profile():
    factory, _ = _fake_session_factory(profile_row=None)
    service = RecommendationService(session_factory=factory)

    with pytest.raises(LookupError, match="User profile"):
        service.recommend(uuid4())


def test_rating_service_upserts_and_returns_updated_aggregates():
    uid = uuid4()
    pid = uuid4()
    profile_row = SimpleNamespace(id=uid)
    product_row = SimpleNamespace(id=pid)

    factory, session = _fake_session_factory(
        profile_row=profile_row,
        product_lookup={pid: product_row},
        rating_rows=[(pid, 10, 4.5, 9, 10)],
    )
    service = ProductRatingService(session_factory=factory)

    outcome = service.upsert_rating(uid, pid, rating=5, recommends=True)

    assert outcome.product_id == str(pid)
    assert outcome.user_id == str(uid)
    assert outcome.rating == 5
    assert outcome.recommends is True
    assert outcome.average_rating == 4.5
    assert outcome.recommendation_percentage == 90
    assert outcome.evaluations_count == 10
    assert len(session.executed) == 2


def test_rating_service_validates_bounds_and_missing_records():
    uid = uuid4()
    pid = uuid4()
    factory, _ = _fake_session_factory(profile_row=SimpleNamespace(id=uid), product_lookup={})
    service = ProductRatingService(session_factory=factory)

    with pytest.raises(ValueError, match="between 1 and 5"):
        service.upsert_rating(uid, pid, rating=6)

    with pytest.raises(LookupError, match="Product"):
        service.upsert_rating(uid, pid, rating=4, recommends=True)


@pytest.mark.parametrize(
    ("tags", "expected"),
    [
        (["en:dairies", "en:yogurts"], "laticinios"),
        (["en:plant-based-beverages", "en:milk-substitutes"], "bebidas"),
        (["en:snacks", "en:cereal-bars"], "snacks"),
        (["en:breads", "en:sliced-breads"], "paes_e_massas"),
        (["en:unclassified-item"], None),
    ],
)
def test_open_food_facts_infers_canonical_category_from_tags(tags, expected):
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "status": 1,
                "code": "7890000000001",
                "product": {
                    "product_name": "Produto Teste",
                    "categories_tags": tags,
                },
            },
        )

    client = OpenFoodFactsClient(transport=httpx.MockTransport(handler))
    product = client.get_product("7890000000001")
    assert product.category == expected
