"""Seed idempotente de produtos e avaliações para demonstração do motor de recomendação.

Execute a partir da pasta `backend/`:
    python -m scripts.seed_recommendations
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.db.models import (
    ProductRatingRecord,
    ProductRecord,
    UserObjective,
    UserProfileRecord,
)
from app.db.session import get_session_factory
from app.models.nutrition import FoodSafetyData, NutritionBasis, NutritionFacts, Product, ProductSource
from app.services.database_service import product_values


@dataclass(frozen=True)
class SeedCatalogEntry:
    product: Product
    positive_ratings: int
    negative_ratings: int
    avg_stars_positive: int = 5
    avg_stars_negative: int = 2


DEMO_CATALOG: tuple[SeedCatalogEntry, ...] = (
    # --- Laticínios ---
    SeedCatalogEntry(
        product=Product(
            ean="7891025101017",
            name="Iogurte natural zero lactose",
            brand="Verde Campo",
            category="laticinios",
            source=ProductSource.EAN,
            ingredients_text="Leite desnatado, enzima lactase e fermento lácteo.",
            food_safety=FoodSafetyData(
                ingredients_status="complete",
                allergen_statement="Contém leite.",
            ),
            nutrition=NutritionFacts(
                basis=NutritionBasis.PER_100G,
                serving_quantity=170.0,
                serving_unit="g",
                calories_kcal=58.0,
                sugars_g=3.8,
                carbohydrates_g=4.5,
                protein_g=5.2,
                fiber_g=0.0,
                sodium_mg=52.0,
            ),
        ),
        positive_ratings=14,
        negative_ratings=1,
    ),
    SeedCatalogEntry(
        product=Product(
            ean="7891025101024",
            name="Queijo minas frescal sem lactose",
            brand="Tirolez",
            category="laticinios",
            source=ProductSource.EAN,
            ingredients_text="Leite pasteurizado semidesnatado, enzima lactase, cloreto de sódio, coalho.",
            food_safety=FoodSafetyData(
                ingredients_status="complete",
                allergen_statement="Contém leite.",
            ),
            nutrition=NutritionFacts(
                basis=NutritionBasis.PER_100G,
                serving_quantity=30.0,
                serving_unit="g",
                calories_kcal=210.0,
                sugars_g=0.0,
                carbohydrates_g=1.2,
                protein_g=17.5,
                fiber_g=0.0,
                sodium_mg=290.0,
            ),
        ),
        positive_ratings=11,
        negative_ratings=2,
    ),
    SeedCatalogEntry(
        product=Product(
            ean="7891025101031",
            name="Iogurte proteico natural zero açúcar",
            brand="YoPRO",
            category="laticinios",
            source=ProductSource.EAN,
            ingredients_text="Leite desnatado, concentrado proteico de leite, enzima lactase, fermento lácteo.",
            food_safety=FoodSafetyData(
                ingredients_status="complete",
                allergen_statement="Contém leite.",
            ),
            nutrition=NutritionFacts(
                basis=NutritionBasis.PER_100G,
                serving_quantity=160.0,
                serving_unit="g",
                calories_kcal=68.0,
                sugars_g=0.0,
                carbohydrates_g=3.5,
                protein_g=12.5,
                fiber_g=0.0,
                sodium_mg=48.0,
            ),
        ),
        positive_ratings=13,
        negative_ratings=1,
    ),
    SeedCatalogEntry(
        product=Product(
            ean="7891025101048",
            name="Leite fermentado tradicional adoçado",
            brand="Yakult",
            category="laticinios",
            source=ProductSource.EAN,
            ingredients_text="Leite desnatado reconstituído, açúcar, glicose, fermento lácteo, aroma.",
            food_safety=FoodSafetyData(
                ingredients_status="complete",
                allergen_statement="Contém leite e lactose.",
            ),
            nutrition=NutritionFacts(
                basis=NutritionBasis.PER_100ML,
                serving_quantity=80.0,
                serving_unit="ml",
                calories_kcal=64.0,
                sugars_g=13.5,
                carbohydrates_g=14.0,
                protein_g=1.3,
                fiber_g=0.0,
                sodium_mg=20.0,
            ),
        ),
        positive_ratings=7,
        negative_ratings=4,
    ),
    # --- Snacks ---
    SeedCatalogEntry(
        product=Product(
            ean="7891025202013",
            name="Barra de cereal sem açúcar",
            brand="Trio Zero",
            category="snacks",
            source=ProductSource.EAN,
            ingredients_text="Aveia sem glúten, flocos de arroz, fibra de chicória, castanha de caju, cacau em pó, edulcorante stevia.",
            food_safety=FoodSafetyData(
                ingredients_status="complete",
                allergen_statement="Contém castanha de caju. Não contém glúten.",
            ),
            nutrition=NutritionFacts(
                basis=NutritionBasis.PER_100G,
                serving_quantity=25.0,
                serving_unit="g",
                calories_kcal=310.0,
                sugars_g=0.0,
                carbohydrates_g=42.0,
                protein_g=8.5,
                fiber_g=11.0,
                sodium_mg=85.0,
            ),
        ),
        positive_ratings=13,
        negative_ratings=2,
    ),
    SeedCatalogEntry(
        product=Product(
            ean="7891025202020",
            name="Castanhas assadas sem sal",
            brand="Natural Life",
            category="snacks",
            source=ProductSource.EAN,
            ingredients_text="Castanha de caju, amêndoas, castanha-do-pará.",
            food_safety=FoodSafetyData(
                ingredients_status="complete",
                allergen_statement="Contém oleaginosas. Não contém glúten.",
            ),
            nutrition=NutritionFacts(
                basis=NutritionBasis.PER_100G,
                serving_quantity=30.0,
                serving_unit="g",
                calories_kcal=590.0,
                sugars_g=0.4,
                carbohydrates_g=18.0,
                protein_g=19.0,
                fiber_g=7.5,
                sodium_mg=10.0,
            ),
        ),
        positive_ratings=11,
        negative_ratings=2,
    ),
    SeedCatalogEntry(
        product=Product(
            ean="7891025202037",
            name="Barra proteica vegana de cacau",
            brand="Bold Plant",
            category="snacks",
            source=ProductSource.EAN,
            ingredients_text="Proteína isolada de ervilha, fibra de tapioca, pasta de amendoim, cacau alcalino, óleo de coco, stevia.",
            food_safety=FoodSafetyData(
                ingredients_status="complete",
                allergen_statement="Contém amendoim. Não contém glúten.",
            ),
            nutrition=NutritionFacts(
                basis=NutritionBasis.PER_100G,
                serving_quantity=60.0,
                serving_unit="g",
                calories_kcal=340.0,
                sugars_g=0.0,
                carbohydrates_g=24.0,
                protein_g=33.0,
                fiber_g=10.0,
                sodium_mg=115.0,
            ),
        ),
        positive_ratings=12,
        negative_ratings=1,
    ),
    SeedCatalogEntry(
        product=Product(
            ean="7891025202044",
            name="Biscoito de arroz integral sem sal",
            brand="Camil",
            category="snacks",
            source=ProductSource.EAN,
            ingredients_text="Arroz integral.",
            food_safety=FoodSafetyData(
                ingredients_status="complete",
                allergen_statement="Não contém glúten.",
            ),
            nutrition=NutritionFacts(
                basis=NutritionBasis.PER_100G,
                serving_quantity=30.0,
                serving_unit="g",
                calories_kcal=370.0,
                sugars_g=0.0,
                carbohydrates_g=78.0,
                protein_g=8.0,
                fiber_g=4.0,
                sodium_mg=5.0,
            ),
        ),
        positive_ratings=10,
        negative_ratings=3,
    ),
    SeedCatalogEntry(
        product=Product(
            ean="7891025202051",
            name="Biscoito recheado sabor chocolate",
            brand="Bono",
            category="snacks",
            source=ProductSource.EAN,
            ingredients_text="Farinha de trigo enriquecida, açúcar, gordura vegetal, cacau, soro de leite, sal.",
            food_safety=FoodSafetyData(
                ingredients_status="complete",
                allergen_statement="Contém trigo, glúten e derivados de leite.",
            ),
            nutrition=NutritionFacts(
                basis=NutritionBasis.PER_100G,
                serving_quantity=30.0,
                serving_unit="g",
                calories_kcal=485.0,
                sugars_g=34.0,
                carbohydrates_g=68.0,
                protein_g=5.5,
                fiber_g=2.0,
                sodium_mg=260.0,
            ),
        ),
        positive_ratings=3,
        negative_ratings=9,
    ),
    # --- Bebidas ---
    SeedCatalogEntry(
        product=Product(
            ean="7891025303019",
            name="Bebida vegetal de aveia sem açúcar",
            brand="Naveia",
            category="bebidas",
            source=ProductSource.EAN,
            ingredients_text="Água, aveia sem glúten, carbonato de cálcio, sal marinho, vitamina D2, vitamina B12.",
            food_safety=FoodSafetyData(
                ingredients_status="complete",
                allergen_statement="Não contém glúten. Sem lactose.",
            ),
            nutrition=NutritionFacts(
                basis=NutritionBasis.PER_100ML,
                serving_quantity=200.0,
                serving_unit="ml",
                calories_kcal=38.0,
                sugars_g=0.0,
                carbohydrates_g=6.2,
                protein_g=1.4,
                fiber_g=1.2,
                sodium_mg=42.0,
            ),
        ),
        positive_ratings=12,
        negative_ratings=2,
    ),
    SeedCatalogEntry(
        product=Product(
            ean="7891025303026",
            name="Bebida proteica vegetal sabor baunilha",
            brand="NotMilk High Protein",
            category="bebidas",
            source=ProductSource.EAN,
            ingredients_text="Água, proteína de ervilha, fibra de chicória, óleo de girassol, aroma natural de baunilha, cálcio.",
            food_safety=FoodSafetyData(
                ingredients_status="complete",
                allergen_statement="Não contém glúten. Sem lactose.",
            ),
            nutrition=NutritionFacts(
                basis=NutritionBasis.PER_100ML,
                serving_quantity=250.0,
                serving_unit="ml",
                calories_kcal=56.0,
                sugars_g=0.0,
                carbohydrates_g=2.0,
                protein_g=8.0,
                fiber_g=2.4,
                sodium_mg=70.0,
            ),
        ),
        positive_ratings=11,
        negative_ratings=2,
    ),
    SeedCatalogEntry(
        product=Product(
            ean="7891025303033",
            name="Chá verde natural sem açúcar",
            brand="Feel Good",
            category="bebidas",
            source=ProductSource.EAN,
            ingredients_text="Água, extrato de chá verde, vitamina C, aroma natural de limão.",
            food_safety=FoodSafetyData(
                ingredients_status="complete",
                allergen_statement="Não contém glúten.",
            ),
            nutrition=NutritionFacts(
                basis=NutritionBasis.PER_100ML,
                serving_quantity=200.0,
                serving_unit="ml",
                calories_kcal=0.0,
                sugars_g=0.0,
                carbohydrates_g=0.0,
                protein_g=0.0,
                fiber_g=0.0,
                sodium_mg=12.0,
            ),
        ),
        positive_ratings=10,
        negative_ratings=2,
    ),
    SeedCatalogEntry(
        product=Product(
            ean="7891025303040",
            name="Refrigerante de cola tradicional",
            brand="Marca Clássica",
            category="bebidas",
            source=ProductSource.EAN,
            ingredients_text="Água gaseificada, açúcar, extrato de noz de cola, cafeína, corante caramelo IV, ácido fosfórico.",
            food_safety=FoodSafetyData(
                ingredients_status="complete",
                allergen_statement="Não contém glúten.",
            ),
            nutrition=NutritionFacts(
                basis=NutritionBasis.PER_100ML,
                serving_quantity=350.0,
                serving_unit="ml",
                calories_kcal=44.0,
                sugars_g=10.6,
                carbohydrates_g=10.6,
                protein_g=0.0,
                fiber_g=0.0,
                sodium_mg=5.0,
            ),
        ),
        positive_ratings=2,
        negative_ratings=10,
    ),
    # --- Pães e massas ---
    SeedCatalogEntry(
        product=Product(
            ean="7891025404015",
            name="Pão de forma 100% integral zero açúcar",
            brand="Wickbold",
            category="paes_e_massas",
            source=ProductSource.EAN,
            ingredients_text="Farinha de trigo integral, glúten de trigo, fibra de trigo, fermento biológico, sal com teor reduzido de sódio.",
            food_safety=FoodSafetyData(
                ingredients_status="complete",
                allergen_statement="Contém trigo e glúten.",
            ),
            nutrition=NutritionFacts(
                basis=NutritionBasis.PER_100G,
                serving_quantity=50.0,
                serving_unit="g",
                calories_kcal=230.0,
                sugars_g=0.0,
                carbohydrates_g=36.0,
                protein_g=12.0,
                fiber_g=8.5,
                sodium_mg=280.0,
            ),
        ),
        positive_ratings=11,
        negative_ratings=2,
    ),
    SeedCatalogEntry(
        product=Product(
            ean="7891025404022",
            name="Macarrão de grão-de-bico sem glúten",
            brand="Fit Food",
            category="paes_e_massas",
            source=ProductSource.EAN,
            ingredients_text="Farinha de grão-de-bico.",
            food_safety=FoodSafetyData(
                ingredients_status="complete",
                allergen_statement="Não contém glúten. Sem lactose.",
            ),
            nutrition=NutritionFacts(
                basis=NutritionBasis.PER_100G,
                serving_quantity=80.0,
                serving_unit="g",
                calories_kcal=345.0,
                sugars_g=2.5,
                carbohydrates_g=52.0,
                protein_g=21.0,
                fiber_g=11.0,
                sodium_mg=18.0,
            ),
        ),
        positive_ratings=13,
        negative_ratings=1,
    ),
    SeedCatalogEntry(
        product=Product(
            ean="7891025404039",
            name="Pão sem glúten multigrãos",
            brand="Schär",
            category="paes_e_massas",
            source=ProductSource.EAN,
            ingredients_text="Água, amido de milho, farinha de arroz, semente de linhaça, semente de girassol, fibra de psyllium, fermento biológico, sal.",
            food_safety=FoodSafetyData(
                ingredients_status="complete",
                allergen_statement="Não contém glúten. Sem lactose.",
            ),
            nutrition=NutritionFacts(
                basis=NutritionBasis.PER_100G,
                serving_quantity=50.0,
                serving_unit="g",
                calories_kcal=255.0,
                sugars_g=1.8,
                carbohydrates_g=41.0,
                protein_g=5.5,
                fiber_g=7.2,
                sodium_mg=320.0,
            ),
        ),
        positive_ratings=10,
        negative_ratings=2,
    ),
)

DEMO_RATER_COUNT = 15


def _ensure_demo_raters(session) -> list[UUID]:
    rater_ids: list[UUID] = []
    for index in range(1, DEMO_RATER_COUNT + 1):
        email = f"demo-rater-{index:02d}@nutriia.local"
        objective = UserObjective.WEIGHT_LOSS if index % 2 else UserObjective.MUSCLE_GAIN
        statement = (
            pg_insert(UserProfileRecord)
            .values(
                name_or_nickname=f"Avaliador Demo {index:02d}",
                email=email,
                objective=objective,
                onboarding_completed=True,
            )
            .on_conflict_do_update(
                index_elements=[UserProfileRecord.email],
                set_={"name_or_nickname": f"Avaliador Demo {index:02d}"},
            )
            .returning(UserProfileRecord.id)
        )
        rater_ids.append(session.scalar(statement))
    return rater_ids


def seed_recommendations(session_factory=None) -> dict[str, int]:
    """Insere ou atualiza produtos de demonstração e avaliações comunitárias."""
    factory = session_factory or get_session_factory()
    now = datetime.now(timezone.utc)
    products_upserted = 0
    ratings_upserted = 0

    with factory() as session, session.begin():
        rater_ids = _ensure_demo_raters(session)

        for entry in DEMO_CATALOG:
            values = product_values(entry.product, fetched_at=now)
            updates = {key: val for key, val in values.items() if key != "ean"}
            updates["updated_at"] = now
            statement = (
                pg_insert(ProductRecord)
                .values(**values)
                .on_conflict_do_update(index_elements=[ProductRecord.ean], set_=updates)
                .returning(ProductRecord.id)
            )
            product_id = session.scalar(statement)
            products_upserted += 1

            total_votes = min(
                len(rater_ids),
                entry.positive_ratings + entry.negative_ratings,
            )
            for vote_idx in range(total_votes):
                is_positive = vote_idx < entry.positive_ratings
                rating_stmt = (
                    pg_insert(ProductRatingRecord)
                    .values(
                        user_id=rater_ids[vote_idx],
                        product_id=product_id,
                        rating=entry.avg_stars_positive if is_positive else entry.avg_stars_negative,
                        recommends=is_positive,
                        created_at=now,
                        updated_at=now,
                    )
                    .on_conflict_do_update(
                        index_elements=[
                            ProductRatingRecord.user_id,
                            ProductRatingRecord.product_id,
                        ],
                        set_={
                            "rating": (
                                entry.avg_stars_positive
                                if is_positive
                                else entry.avg_stars_negative
                            ),
                            "recommends": is_positive,
                            "updated_at": now,
                        },
                    )
                )
                session.execute(rating_stmt)
                ratings_upserted += 1

    return {
        "raters": len(rater_ids),
        "products": products_upserted,
        "ratings": ratings_upserted,
    }


if __name__ == "__main__":
    summary = seed_recommendations()
    print(
        f"Seed concluído: {summary['products']} produtos, "
        f"{summary['ratings']} avaliações ({summary['raters']} avaliadores)."
    )
