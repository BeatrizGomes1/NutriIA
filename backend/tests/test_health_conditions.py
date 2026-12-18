"""Testes de integração de condições de saúde no domínio, mock, cache e multiagentes."""

from uuid import uuid4

import pytest

from app.agents.orchestrator import OrchestratorAgent
from app.models.nutrition import AnalysisContext, AnalysisStatus, NutritionBasis, Product
from app.models.user import DietaryGoal, UserProfile
from app.services.analysis_provider import MockAnalysisProvider
from app.services.nutrition_service import NutritionService
from app.services.nutrition_workflow_service import build_analysis_cache_key
from app.utils.health_conditions import (
    HealthConditionSlug,
    canonicalize_health_condition,
    extract_known_conditions,
    strip_negated_gluten_phrases,
)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Diabetes", HealthConditionSlug.DIABETES),
        ("diabetes tipo 2", HealthConditionSlug.DIABETES),
        ("Pré-diabetes", HealthConditionSlug.DIABETES),
        ("Hipertensão", HealthConditionSlug.HYPERTENSION),
        ("pressão alta", HealthConditionSlug.HYPERTENSION),
        ("Colesterol alto", HealthConditionSlug.HIGH_CHOLESTEROL),
        ("dislipidemia", HealthConditionSlug.HIGH_CHOLESTEROL),
        ("Doença renal", HealthConditionSlug.KIDNEY_DISEASE),
        ("insuficiência renal", HealthConditionSlug.KIDNEY_DISEASE),
        ("Doença celíaca", HealthConditionSlug.CELIAC_DISEASE),
        ("Celíaco", HealthConditionSlug.CELIAC_DISEASE),
        ("Gastrite", None),
        ("Refluxo gastroesofágico", None),
        ("   ", None),
    ],
)
def test_canonicalize_health_condition_handles_known_and_custom_terms(raw, expected):
    assert canonicalize_health_condition(raw) is expected


def test_extract_known_conditions_ignores_custom_and_blank_entries():
    extracted = extract_known_conditions(
        ["Diabetes", "Hipertensão", "Gastrite", "", "  ", "Doença celíaca"]
    )
    assert extracted == {
        HealthConditionSlug.DIABETES,
        HealthConditionSlug.HYPERTENSION,
        HealthConditionSlug.CELIAC_DISEASE,
    }


def test_strip_negated_gluten_phrases_preserves_other_ingredients():
    assert strip_negated_gluten_phrases("NÃO CONTÉM GLÚTEN.") == ""
    assert "farinha de trigo" in strip_negated_gluten_phrases("Farinha de trigo, sal")


def test_analysis_context_authorizes_health_conditions_without_private_fields():
    profile = UserProfile(
        id="user-1",
        name="Maria",
        email="maria@example.com",
        age_range="35 a 44 anos",
        goal=DietaryGoal.WEIGHT_LOSS,
        allergies=["Amendoim"],
        restrictions=["Açúcar"],
        preferences=["Baixo sódio"],
        health_conditions=["Diabetes", "Hipertensão", "Gastrite"],
    )
    service = NutritionService(provider=MockAnalysisProvider())
    context = service.prepare(Product(id="prod-1", name="Pão", ingredients_text="aveia, água"), profile)
    payload = context.to_provider_payload()

    assert payload["profile"] == {
        "goal": DietaryGoal.WEIGHT_LOSS,
        "allergies": ["Amendoim"],
        "restrictions": ["Açúcar"],
        "preferences": ["Baixo sódio"],
        "health_conditions": ["Diabetes", "Hipertensão", "Gastrite"],
    }
    assert "id" not in payload["profile"]
    assert "name" not in payload["profile"]
    assert "email" not in payload["profile"]
    assert "age_range" not in payload["profile"]
    assert "id" not in payload["product"]


def test_cache_key_changes_when_health_conditions_change():
    user_id = uuid4()
    product = Product(ean="7890000000001", name="Iogurte", ingredients_text="leite desnatado")
    base_profile = UserProfile(goal=DietaryGoal.WEIGHT_LOSS)
    with_diabetes = base_profile.model_copy(update={"health_conditions": ["Diabetes"]})
    with_both_a = base_profile.model_copy(update={"health_conditions": ["Diabetes", "Hipertensão"]})
    with_both_b = base_profile.model_copy(update={"health_conditions": ["Hipertensão", "Diabetes"]})

    common = {"provider": "gemini", "model": "gemini-3.6-flash", "prompt_version": "v0022"}
    key_base = build_analysis_cache_key(user_id, product, base_profile, **common)
    key_diabetes = build_analysis_cache_key(user_id, product, with_diabetes, **common)
    key_both_a = build_analysis_cache_key(user_id, product, with_both_a, **common)
    key_both_b = build_analysis_cache_key(user_id, product, with_both_b, **common)

    assert key_base != key_diabetes
    assert key_diabetes != key_both_a
    assert key_both_a == key_both_b


def test_mock_provider_evaluates_celiac_diabetes_hypertension_cholesterol_kidney_and_custom():
    service = NutritionService(provider=MockAnalysisProvider())

    celiac_res = service.analyze(
        Product(name="Pão", ingredients_text="farinha de trigo, água, sal"),
        UserProfile(health_conditions=["Doença celíaca"]),
    )
    assert celiac_res.status == AnalysisStatus.NOT_RECOMMENDED
    assert any(c.category == "health_condition" and c.profile_item == "Doença celíaca" for c in celiac_res.conflicts)

    celiac_safe = service.analyze(
        Product(
            name="Biscoito de arroz",
            ingredients_text="arroz integral, sal",
            food_safety={"ingredients_status": "complete", "allergen_statement": "NÃO CONTÉM GLÚTEN."},
        ),
        UserProfile(health_conditions=["Doença celíaca"]),
    )
    assert celiac_safe.status == AnalysisStatus.RECOMMENDED
    assert celiac_safe.conflicts == []

    diabetes_res = service.analyze(
        Product(
            name="Achocolatado",
            ingredients_text="açúcar, cacau em pó",
            nutrition={"basis": NutritionBasis.PER_100G, "sugars_g": 45.0},
        ),
        UserProfile(health_conditions=["Diabetes"]),
    )
    assert diabetes_res.status == AnalysisStatus.ATTENTION
    assert any(c.category == "health_condition" and c.profile_item == "Diabetes" for c in diabetes_res.conflicts)

    hypertension_res = service.analyze(
        Product(
            name="Macarrão instantâneo",
            ingredients_text="farinha de arroz, tempero",
            nutrition={"basis": NutritionBasis.PER_100G, "sodium_mg": 1200.0},
        ),
        UserProfile(health_conditions=["Hipertensão"]),
    )
    assert hypertension_res.status == AnalysisStatus.ATTENTION
    assert any(c.category == "health_condition" and c.profile_item == "Hipertensão" for c in hypertension_res.conflicts)

    cholesterol_res = service.analyze(
        Product(
            name="Biscoito recheado",
            ingredients_text="farinha de arroz, gordura vegetal hidrogenada",
        ),
        UserProfile(health_conditions=["Colesterol alto"]),
    )
    assert cholesterol_res.status == AnalysisStatus.ATTENTION
    assert any(c.category == "health_condition" and c.profile_item == "Colesterol alto" for c in cholesterol_res.conflicts)
    assert any("gorduras saturadas ou trans" in r for r in cholesterol_res.reasons)

    kidney_res = service.analyze(
        Product(
            name="Refrigerante cola",
            ingredients_text="água gaseificada, ácido fosfórico, aroma",
            nutrition={"basis": NutritionBasis.PER_100ML, "sodium_mg": 15.0},
        ),
        UserProfile(health_conditions=["Doença renal"]),
    )
    assert kidney_res.status == AnalysisStatus.ATTENTION
    assert any(c.category == "health_condition" and c.profile_item == "Doença renal" for c in kidney_res.conflicts)
    assert any("potássio ou fósforo" in r for r in kidney_res.reasons)

    custom_res = service.analyze(
        Product(name="Molho", ingredients_text="tomate, pimenta"),
        UserProfile(health_conditions=["Gastrite"]),
    )
    assert custom_res.status == AnalysisStatus.RECOMMENDED
    assert any("Gastrite" in r for r in custom_res.reasons)


def test_mock_provider_does_not_draw_quantitative_conclusions_when_basis_is_unknown():
    service = NutritionService(provider=MockAnalysisProvider())
    result = service.analyze(
        Product(
            name="Sopa",
            ingredients_text="batata, cenoura",
            nutrition={"basis": NutritionBasis.UNKNOWN, "sodium_mg": 1500.0},
        ),
        UserProfile(health_conditions=["Hipertensão"]),
    )
    assert result.status == AnalysisStatus.RECOMMENDED
    assert result.conflicts == []


def test_orchestrator_decision_for_health_conditions_is_preserved_by_guardrails():
    captured_prompts: list[str] = []

    def fake_llm(prompt: str, _system: str | None) -> str:
        captured_prompts.append(prompt)
        return (
            '{"status":"attention",'
            '"summary":"Alto teor de sódio exige moderação para hipertensão.",'
            '"reasons":["O rótulo informa 820 mg de sódio por 100 g."],'
            '"conflicts":[{'
            '"term":"sódio",'
            '"category":"health_condition",'
            '"profile_item":"Hipertensão",'
            '"evidence":"Teor de sódio de 820 mg por 100 g merece atenção para hipertensão.",'
            '"source_excerpt":"820 mg de sódio"'
            '}],'
            '"evidence":["820 mg de sódio"]}'
        )

    orchestrator = OrchestratorAgent(provider_name="gemini", max_retries=0, llm_callable=fake_llm)
    service = NutritionService(orchestrator=orchestrator)

    result = service.analyze(
        Product(
            name="Caldo",
            ingredients_text="água, legumes, especiarias",
            nutrition={"basis": NutritionBasis.PER_100G, "sodium_mg": 820.0},
        ),
        UserProfile(health_conditions=["Hipertensão"]),
    )

    assert '"health_conditions": [\n      "Hipertensão"\n    ]' in captured_prompts[0]
    assert result.status == AnalysisStatus.ATTENTION
    assert result.summary == "Alto teor de sódio exige moderação para hipertensão."
    assert len(result.conflicts) == 1
    assert result.conflicts[0].category == "health_condition"
    assert result.conflicts[0].profile_item == "Hipertensão"
    assert "820 mg de sódio" in result.evidence
