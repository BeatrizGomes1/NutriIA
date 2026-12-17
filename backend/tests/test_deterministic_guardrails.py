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
            "health_conditions": profile.health_conditions,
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
    assert any("incompleta ou ilegível" in reason for reason in result.reasons)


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

    assert result.status == AnalysisStatus.RECOMMENDED
    assert result.conflicts == []
    assert result.summary == "Compatível com o perfil."
    assert "não garante" in result.disclaimer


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


def test_semantic_ai_conflict_outside_alias_dictionary_is_preserved():
    context = _context(
        Product(name="Bolo", ingredients_text="farinha de trigo, albumina, açúcar"),
        UserProfile(allergies=["ovo"]),
    )
    provider_result = AnalysisResult(
        status=AnalysisStatus.NOT_RECOMMENDED,
        summary="Contém albumina, proteína derivada do ovo.",
        reasons=["Albumina é derivada da clara de ovo e conflita com a alergia declarada."],
        conflicts=[{
            "term": "albumina",
            "category": "allergy",
            "profile_item": "ovo",
            "evidence": "Albumina é proteína derivada do ovo.",
            "source_excerpt": "albumina",
        }],
        evidence=["albumina"],
    )

    result = apply_deterministic_guardrails(provider_result, context)

    assert result.status == AnalysisStatus.NOT_RECOMMENDED
    assert result.summary == "Contém albumina, proteína derivada do ovo."
    assert len(result.conflicts) == 1
    assert result.conflicts[0].term == "albumina"
    assert "albumina" in result.evidence


def test_nutritional_evidence_from_ai_is_preserved():
    context = _context(
        Product(
            name="Iogurte",
            ingredients_text="leite desnatado, fermento lácteo",
            nutrition={
                "basis": "per_serving",
                "serving_quantity": 26.0,
                "serving_unit": "g",
                "calories_kcal": 131.0,
                "protein_g": 6.4,
                "sodium_mg": 96.0,
            },
        ),
        UserProfile(goal="weight_loss"),
    )
    provider_result = AnalysisResult(
        status=AnalysisStatus.RECOMMENDED,
        summary="Bom aporte proteico para a porção.",
        reasons=["6.4 g de proteína em 131 kcal por porção."],
        evidence=["131 kcal", "6.4 g", "96 mg", "valor inventado 999"],
    )

    result = apply_deterministic_guardrails(provider_result, context)

    assert result.status == AnalysisStatus.RECOMMENDED
    assert "131 kcal" in result.evidence
    assert "6.4 g" in result.evidence
    assert "96 mg" in result.evidence
    assert "valor inventado 999" not in result.evidence


def test_non_recommended_or_attention_summary_from_ai_is_preserved():
    context = _context(
        Product(name="Bebida", ingredients_text="leite integral, açúcar"),
        UserProfile(allergies=["leite"]),
    )
    provider_result = AnalysisResult(
        status=AnalysisStatus.NOT_RECOMMENDED,
        summary="Resumo detalhado gerado pelos multiagentes sobre leite integral.",
        reasons=["Explicação contextualizada da IA."],
        conflicts=[{
            "term": "leite integral",
            "category": "allergy",
            "profile_item": "leite",
            "evidence": "Leite integral conflita com a alergia a leite.",
            "source_excerpt": "leite integral",
        }],
        evidence=["leite integral"],
    )

    result = apply_deterministic_guardrails(provider_result, context)

    assert result.status == AnalysisStatus.NOT_RECOMMENDED
    assert result.summary == "Resumo detalhado gerado pelos multiagentes sobre leite integral."
    assert "Explicação contextualizada da IA." in result.reasons
    assert len(result.conflicts) == 1
    assert result.conflicts[0].evidence == "Leite integral conflita com a alergia a leite."


def test_guardrails_preserve_grounded_health_condition_conflict_and_do_not_override_ai():
    context = _context(
        Product(
            name="Bolo de cenoura",
            ingredients_text="farinha de arroz, açúcar, cenoura",
            nutrition={"basis": "per_100g", "carbohydrates_g": 52.5, "sodium_mg": 820.0},
            food_safety={"ingredients_status": "complete"},
        ),
        UserProfile(health_conditions=["Diabetes", "Hipertensão"]),
    )
    provider_result = AnalysisResult(
        status=AnalysisStatus.ATTENTION,
        summary="Produto merece moderação por açúcar, carboidratos e sódio.",
        reasons=["Contém açúcar e 52,5 g de carboidratos por 100 g."],
        conflicts=[
            {
                "term": "açúcar",
                "category": "health_condition",
                "profile_item": "Diabetes",
                "evidence": "Açúcar presente nos ingredientes exige atenção para diabetes.",
                "source_excerpt": "açúcar",
            },
            {
                "term": "sódio",
                "category": "health_condition",
                "profile_item": "Hipertensão",
                "evidence": "Teor de sódio de 820 mg por 100 g merece atenção para hipertensão.",
                "source_excerpt": "820 mg de sódio",
            },
            {
                "term": "carboidratos",
                "category": "health_condition",
                "profile_item": "Diabetes",
                "evidence": "52,5 g de carboidratos por 100 g.",
                "source_excerpt": "52,5 g de carboidratos",
            },
        ],
        evidence=["açúcar", "52,5 g de carboidratos", "820 mg de sódio"],
    )

    result = apply_deterministic_guardrails(provider_result, context)

    assert result.status == AnalysisStatus.ATTENTION
    assert result.summary == "Produto merece moderação por açúcar, carboidratos e sódio."
    assert len(result.conflicts) == 3
    assert all(c.category == "health_condition" for c in result.conflicts)
    assert "52,5 g de carboidratos" in result.evidence
    assert "820 mg de sódio" in result.evidence


def test_guardrails_never_override_ai_recommended_status_for_health_conditions():
    context = _context(
        Product(
            name="Iogurte adoçado",
            ingredients_text="leite desnatado, açúcar",
            nutrition={"basis": "per_100g", "sugars_g": 18.0, "sodium_mg": 700.0},
            food_safety={"ingredients_status": "complete"},
        ),
        UserProfile(health_conditions=["Diabetes", "Hipertensão"]),
    )
    provider_result = AnalysisResult(
        status=AnalysisStatus.RECOMMENDED,
        summary="Decisão da IA preservada sem override determinístico.",
        reasons=["Avaliação contextualizada pelos multiagentes."],
    )

    result = apply_deterministic_guardrails(provider_result, context)

    assert result.status == AnalysisStatus.RECOMMENDED
    assert result.summary == "Decisão da IA preservada sem override determinístico."
    assert result.conflicts == []


def test_guardrails_filter_ungrounded_health_condition_conflicts_without_hijacking_verdict():
    context = _context(
        Product(
            name="Água com gás",
            ingredients_text="água gaseificada",
            nutrition={"basis": "per_100ml", "sodium_mg": 5.0},
            food_safety={"ingredients_status": "complete"},
        ),
        UserProfile(health_conditions=["Diabetes"]),
    )
    provider_result = AnalysisResult(
        status=AnalysisStatus.RECOMMENDED,
        summary="Compatível com o perfil.",
        reasons=["Sem açúcares declarados."],
        conflicts=[
            {
                "term": "açúcar",
                "category": "health_condition",
                "profile_item": "Diabetes",
                "evidence": "Conflito inventado sem trecho real.",
                "source_excerpt": "xarope de milho",
            },
            {
                "term": "sódio",
                "category": "health_condition",
                "profile_item": "Hipertensão",
                "evidence": "Condição não declarada pelo usuário.",
                "source_excerpt": "5 mg",
            },
        ],
    )

    result = apply_deterministic_guardrails(provider_result, context)

    assert result.status == AnalysisStatus.RECOMMENDED
    assert result.summary == "Compatível com o perfil."
    assert result.conflicts == []
