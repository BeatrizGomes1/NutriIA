"""O mock padrão (NUTRITION_PROVIDER=mock) precisa considerar as condições de saúde."""

import pytest

from app.agents.orchestrator import build_default_orchestrator
from app.models.nutrition import AnalysisStatus, NutritionFacts, Product
from app.models.user import UserProfile
from app.services.nutrition_service import NutritionService

BISCOITO = Product(
    name="Biscoito",
    ean="7890000000001",
    ingredients_text="Farinha de trigo, açúcar, sal",
    nutrition=NutritionFacts(basis="per_100g", sugars_g=30.0, sodium_mg=700.0),
)


def _analisar(condicoes, produto=BISCOITO):
    service = NutritionService(orchestrator=build_default_orchestrator(provider_name="mock"))
    return service.analyze(produto, UserProfile(goal="weight_loss", health_conditions=condicoes))


@pytest.mark.parametrize(
    ("condicao", "status", "termo"),
    [
        ("Doença celíaca", AnalysisStatus.NOT_RECOMMENDED, "farinha de trigo"),
        ("Diabetes", AnalysisStatus.ATTENTION, "açúcar"),
        ("Hipertensão", AnalysisStatus.ATTENTION, "sódio"),
    ],
)
def test_mock_padrao_relata_conflito_com_condicao_de_saude(condicao, status, termo):
    resultado = _analisar([condicao])

    assert resultado.status == status
    conflitos = [c for c in resultado.conflicts if c.category == "health_condition"]
    assert [c.profile_item for c in conflitos] == [condicao]
    assert termo in conflitos[0].term.lower()
    assert not any(r.startswith("Nenhum conflito") for r in resultado.reasons)


def test_mock_padrao_sem_condicoes_continua_igual():
    resultado = _analisar([])

    assert resultado.status == AnalysisStatus.RECOMMENDED
    assert resultado.conflicts == []


def test_alergia_continua_mais_grave_que_condicao():
    service = NutritionService(orchestrator=build_default_orchestrator(provider_name="mock"))
    perfil = UserProfile(goal="weight_loss", allergies=["sal"], health_conditions=["Diabetes"])

    resultado = service.analyze(BISCOITO, perfil)

    assert resultado.status == AnalysisStatus.NOT_RECOMMENDED
    assert {c.category for c in resultado.conflicts} >= {"allergy", "health_condition"}
