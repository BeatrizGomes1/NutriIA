from __future__ import annotations

import json

import pytest

from app.agents.base import BaseAgent
from app.agents.orchestrator import (
    OrchestratorAgent,
    build_default_orchestrator,
    default_gemini_llm,
    mock_orchestrator_llm,
)
from app.agents.registry import AgentRegistry
from app.agents.schemas import AgentExecutionError, AgentInput, AgentReport
from app.models.nutrition import (
    AnalysisContext,
    AnalysisResult,
    AnalysisStatus,
    Conflict,
    FoodSafetyData,
    Product,
)


def _make_context(
    *,
    name: str = "Barra Proteica de Chocolate",
    ean: str = "7891234567890",
    ingredients: list[str] | None = None,
    allergies: list[str] | None = None,
) -> AnalysisContext:
    resolved_ingredients = (
        ingredients
        if ingredients is not None
        else ["proteína concentrada do soro do leite", "cacau", "maltitol"]
    )
    return AnalysisContext(
        product=Product(
            name=name,
            ean=ean,
            ingredients=resolved_ingredients,
            ingredients_text=", ".join(resolved_ingredients),
            food_safety=FoodSafetyData(
                ingredients_status="complete",
                allergen_statement="Contém derivados de leite.",
            ),
        ),
        profile={
            "goal": "ganho_massa",
            "allergies": allergies if allergies is not None else ["leite"],
            "restrictions": [],
            "preferences": [],
        },
    )


class _StubSpecialist(BaseAgent):
    def __init__(self, name: str, role: str, report: AgentReport) -> None:
        super().__init__(name=name, role=role)
        self._report = report

    def _execute(self, agent_input: AgentInput) -> AgentReport:
        del agent_input
        return self._report.model_copy(deep=True)


def test_orchestrator_standalone_mode_preserves_ai_decision() -> None:
    captured_calls: list[tuple[str, str | None]] = []
    expected_payload = {
        "status": "not_recommended",
        "product_name": "Barra Proteica de Chocolate",
        "summary": "Produto incompatível com alergia a leite declarada no perfil.",
        "reasons": [
            "Presença de proteína concentrada do soro do leite nos ingredientes.",
            "Declaração literal de alergênicos confirma derivados de leite.",
        ],
        "conflicts": [
            {
                "term": "proteína concentrada do soro do leite",
                "category": "allergy",
                "profile_item": "leite",
                "evidence": "O soro do leite é derivado lácteo e oferece risco alérgico.",
                "source_excerpt": "proteína concentrada do soro do leite",
            }
        ],
        "evidence": [
            "proteína concentrada do soro do leite",
            "Contém derivados de leite.",
        ],
    }

    def fake_llm(prompt: str, system_instruction: str | None = None) -> str:
        captured_calls.append((prompt, system_instruction))
        return json.dumps(expected_payload, ensure_ascii=False)

    orchestrator = OrchestratorAgent(llm_callable=fake_llm, provider_name="gemini")
    result = orchestrator.analyze(_make_context())

    assert isinstance(result, AnalysisResult)
    assert len(captured_calls) == 1
    prompt, system_instruction = captured_calls[0]
    assert "MODO ANÁLISE DIRETA" in prompt
    assert "RELATÓRIOS DOS AGENTES ESPECIALISTAS" not in prompt
    assert system_instruction is not None

    assert result.status == AnalysisStatus.NOT_RECOMMENDED
    assert result.product_name == expected_payload["product_name"]
    assert result.summary == expected_payload["summary"]
    assert result.reasons == expected_payload["reasons"]
    assert result.evidence == expected_payload["evidence"]
    assert result.provider == "gemini"
    assert len(result.conflicts) == 1
    assert result.conflicts[0] == Conflict.model_validate(expected_payload["conflicts"][0])


def test_orchestrator_tree_mode_synthesizes_child_reports() -> None:
    captured_prompts: list[str] = []

    allergen_child = _StubSpecialist(
        name="allergen_specialist",
        role="Especialista em Alergênicos",
        report=AgentReport(
            agent_name="allergen_specialist",
            role="Especialista em Alergênicos",
            status=AnalysisStatus.NOT_RECOMMENDED,
            summary="Detectado derivado de leite com risco alérgico.",
            findings=["Soro do leite identificado na lista de ingredientes."],
            conflicts=[
                Conflict(
                    term="proteína concentrada do soro do leite",
                    category="allergy",
                    profile_item="leite",
                    evidence="Derivado de leite conflita com alergia.",
                    source_excerpt="proteína concentrada do soro do leite",
                )
            ],
            evidence=["Contém derivados de leite."],
        ),
    )
    nutrition_child = _StubSpecialist(
        name="nutrition_specialist",
        role="Especialista Nutricional",
        report=AgentReport(
            agent_name="nutrition_specialist",
            role="Especialista Nutricional",
            status=AnalysisStatus.RECOMMENDED,
            summary="Perfil proteico adequado ao objetivo de ganho de massa.",
            findings=["Aporte proteico compatível com hipertrofia."],
            evidence=["cacau, maltitol"],
        ),
    )

    def fake_llm(prompt: str, system_instruction: str | None = None) -> str:
        del system_instruction
        captured_prompts.append(prompt)
        return json.dumps(
            {
                "status": "not_recommended",
                "summary": "Síntese dos especialistas: risco alérgico prevalece sobre benefício proteico.",
                "reasons": [
                    "Especialista em alergênicos confirmou derivado de leite.",
                    "Segurança alimentar tem prioridade sobre objetivo nutricional.",
                ],
                "conflicts": [
                    {
                        "term": "proteína concentrada do soro do leite",
                        "category": "allergy",
                        "profile_item": "leite",
                        "evidence": "Derivado de leite conflita com alergia.",
                        "source_excerpt": "proteína concentrada do soro do leite",
                    }
                ],
                "evidence": ["Contém derivados de leite."],
            },
            ensure_ascii=False,
        )

    orchestrator = OrchestratorAgent(
        llm_callable=fake_llm,
        provider_name="gemini",
        children=[allergen_child, nutrition_child],
    )
    result = orchestrator.analyze(_make_context())

    assert len(captured_prompts) == 1
    prompt = captured_prompts[0]
    assert "MODO ORQUESTRAÇÃO DE ESPECIALISTAS" in prompt
    assert "RELATÓRIOS DOS AGENTES ESPECIALISTAS (JSON):" in prompt
    assert "allergen_specialist" in prompt
    assert "nutrition_specialist" in prompt
    assert "Detectado derivado de leite com risco alérgico." in prompt
    assert "Perfil proteico adequado ao objetivo de ganho de massa." in prompt

    assert result.status == AnalysisStatus.NOT_RECOMMENDED
    assert "risco alérgico prevalece" in result.summary
    assert len(result.conflicts) == 1


def test_orchestrator_iterative_retry_with_feedback_succeeds_on_third_attempt() -> None:
    captured_prompts: list[str] = []
    responses = [
        "{invalid-json",
        json.dumps(
            {
                "status": "invalid_status",
                "summary": "Resumo parcial",
                "reasons": ["Motivo parcial"],
            },
            ensure_ascii=False,
        ),
        json.dumps(
            {
                "status": "attention",
                "summary": "Produto exige atenção após correção da resposta.",
                "reasons": ["Justificativa validada na terceira tentativa."],
                "conflicts": [],
                "evidence": ["aveia"],
            },
            ensure_ascii=False,
        ),
    ]

    def flaky_llm(prompt: str, system_instruction: str | None = None) -> str:
        del system_instruction
        index = len(captured_prompts)
        captured_prompts.append(prompt)
        return responses[index]

    orchestrator = OrchestratorAgent(
        llm_callable=flaky_llm,
        provider_name="gemini",
        max_retries=2,
    )
    result = orchestrator.analyze(
        _make_context(ingredients=["aveia", "cacau"], allergies=[])
    )

    assert len(captured_prompts) == 3
    assert "CORREÇÃO NECESSÁRIA" not in captured_prompts[0]

    assert "CORREÇÃO NECESSÁRIA (TENTATIVAS ANTERIORES):" in captured_prompts[1]
    assert "Tentativa atual: 2." in captured_prompts[1]
    assert "Tentativa 1 falhou" in captured_prompts[1]
    assert "JSON válido" in captured_prompts[1]

    assert "CORREÇÃO NECESSÁRIA (TENTATIVAS ANTERIORES):" in captured_prompts[2]
    assert "Tentativa atual: 3." in captured_prompts[2]
    assert "Tentativa 1 falhou" in captured_prompts[2]
    assert "Tentativa 2 falhou" in captured_prompts[2]
    assert "summary" in captured_prompts[2]

    assert result.status == AnalysisStatus.ATTENTION
    assert result.summary == "Produto exige atenção após correção da resposta."
    assert result.reasons == ["Justificativa validada na terceira tentativa."]


def test_orchestrator_retry_exhaustion_raises_agent_execution_error() -> None:
    call_count = 0

    def always_invalid_llm(prompt: str, system_instruction: str | None = None) -> str:
        del prompt, system_instruction
        nonlocal call_count
        call_count += 1
        return "not valid json at all"

    orchestrator = OrchestratorAgent(
        llm_callable=always_invalid_llm,
        provider_name="gemini",
        max_retries=2,
    )

    with pytest.raises(AgentExecutionError) as exc_info:
        orchestrator.analyze(_make_context())

    err = exc_info.value
    assert call_count == 3
    assert err.agent_name == "orchestrator"
    assert err.attempts == 3
    assert len(err.errors) == 3


def test_build_default_orchestrator_mock_and_gemini_with_registry() -> None:
    mock_orchestrator = build_default_orchestrator(provider_name="mock")
    assert mock_orchestrator.provider_name == "mock"
    assert mock_orchestrator._llm_callable is mock_orchestrator_llm

    mock_result = mock_orchestrator.analyze(_make_context())
    assert isinstance(mock_result, AnalysisResult)
    assert mock_result.provider == "mock"
    assert mock_result.status == AnalysisStatus.NOT_RECOMMENDED

    registry = AgentRegistry()
    registry.register(
        "label_reader",
        _StubSpecialist(
            name="label_reader",
            role="Leitor de Rótulo",
            report=AgentReport(
                agent_name="label_reader",
                role="Leitor de Rótulo",
                summary="Rótulo legível.",
            ),
        ),
    )
    registry.register(
        "goal_checker",
        lambda: _StubSpecialist(
            name="goal_checker",
            role="Avaliador de Objetivo",
            report=AgentReport(
                agent_name="goal_checker",
                role="Avaliador de Objetivo",
                summary="Compatível com meta.",
            ),
        ),
    )

    gemini_orchestrator = build_default_orchestrator(
        provider_name="gemini",
        registry=registry,
    )
    assert gemini_orchestrator.provider_name == "gemini"
    assert gemini_orchestrator._llm_callable is default_gemini_llm
    assert [child.name for child in gemini_orchestrator.children] == [
        "label_reader",
        "goal_checker",
    ]
