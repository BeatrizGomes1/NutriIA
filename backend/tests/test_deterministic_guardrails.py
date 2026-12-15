from app.agents.orchestrator import OrchestratorAgent
from app.models.nutrition import (
    AnalysisContext,
    AnalysisResult,
    AnalysisStatus,
    Product,
)
from app.models.user import UserProfile
from app.services.deterministic_guardrails import apply_deterministic_guardrails
from app.services.nutrition_service import NutritionService


def _context(product: Product, profile: UserProfile) -> AnalysisContext:
    return AnalysisContext(
        product=product,
        profile={
            "goal": profile.goal,
            "allergies": profile.allergies,
            "restrictions": profile.restrictions,
            "preferences": profile.preferences,
        },
    )


def _recommended() -> AnalysisResult:
    return AnalysisResult(
        status=AnalysisStatus.RECOMMENDED,
        summary="Compatível com o perfil.",
        reasons=["Nenhum conflito."],
    )


def test_verified_allergen_overrides_provider_recommendation():
    context = _context(
        Product(name="Bebida", ingredients_text="leite integral, açúcar"),
        UserProfile(allergies=["leite"]),
    )

    result = apply_deterministic_guardrails(_recommended(), context)

    assert result.status == AnalysisStatus.NOT_RECOMMENDED
    assert len(result.conflicts) == 1
    assert result.conflicts[0].category == "allergy"
    assert result.conflicts[0].source_excerpt == "leite integral"


def test_possible_cross_contact_is_not_reported_as_confirmed_presence():
    context = _context(
        Product(
            name="Biscoito",
            ingredients_text="farinha de arroz",
            food_safety={"ingredients_status": "complete", "cross_contact_statement": "Pode conter leite"},
        ),
        UserProfile(allergies=["leite"]),
    )

    result = apply_deterministic_guardrails(_recommended(), context)

    assert result.status == AnalysisStatus.NOT_RECOMMENDED
    assert "aviso de possível contato cruzado" in result.summary
    assert "possível contato cruzado" in result.conflicts[0].evidence
    assert "não confirma presença" in result.conflicts[0].evidence
    assert "não garante" in result.disclaimer


def test_incomplete_ingredient_list_cannot_return_recommended():
    context = _context(
        Product(
            name="Produto",
            ingredients_text="farinha de trigo",
            food_safety={"ingredients_status": "incomplete"},
        ),
        UserProfile(),
    )

    result = apply_deterministic_guardrails(_recommended(), context)

    assert result.status == AnalysisStatus.INSUFFICIENT_INFORMATION
    assert "incompleta ou ilegível" in result.reasons[0]


def test_unverified_ai_safety_conflict_fails_closed():
    context = _context(
        Product(name="Aveia", ingredients_text="aveia, sal"),
        UserProfile(allergies=["amendoim"]),
    )
    provider_result = AnalysisResult(
        status=AnalysisStatus.RECOMMENDED,
        summary="Compatível.",
        conflicts=[{
            "term": "amendoim",
            "category": "allergy",
            "profile_item": "amendoim",
            "evidence": "Presente no produto.",
            "source_excerpt": "amendoim",
        }],
    )

    result = apply_deterministic_guardrails(provider_result, context)

    assert result.status == AnalysisStatus.INSUFFICIENT_INFORMATION
    assert result.conflicts == []
    assert "não pôde ser confirmado" in result.summary


def test_lactose_alone_does_not_confirm_milk_protein_allergy():
    context = _context(
        Product(
            name="Produto",
            ingredients_text="lactose, açúcar",
            food_safety={"ingredients_status": "complete"},
        ),
        UserProfile(allergies=["leite"]),
    )

    result = apply_deterministic_guardrails(_recommended(), context)

    assert result.status == AnalysisStatus.ATTENTION
    assert result.conflicts == []
    assert "não garante" in result.summary


def test_indirect_restriction_match_requires_attention_not_rejection():
    context = _context(
        Product(
            name="Produto",
            ingredients_text="maltodextrina",
            food_safety={"ingredients_status": "complete"},
        ),
        UserProfile(restrictions=["açúcar"]),
    )

    result = apply_deterministic_guardrails(_recommended(), context)

    assert result.status == AnalysisStatus.ATTENTION
    assert "relação indireta" in result.conflicts[0].evidence


def test_nutrition_service_applies_guardrails_after_orchestrator():
    orchestrator = OrchestratorAgent(
        provider_name="gemini",
        max_retries=0,
        llm_callable=lambda *_args: (
            '{"status":"recommended","summary":"Seguro.",'
            '"reasons":["Pode consumir."],"conflicts":[],"evidence":[]}'
        ),
    )
    service = NutritionService(orchestrator=orchestrator)

    result = service.analyze(
        Product(name="Bebida", ingredients_text="leite integral"),
        UserProfile(allergies=["leite"]),
    )

    assert result.status == AnalysisStatus.NOT_RECOMMENDED
    assert result.summary.startswith("Produto não recomendado")
    assert result.conflicts[0].source_excerpt == "leite integral"
