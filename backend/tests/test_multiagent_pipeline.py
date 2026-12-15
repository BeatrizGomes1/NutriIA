"""Integration tests for the multi-agent nutrition analysis pipeline."""

from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime, timezone
from threading import Barrier
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.agents import base as base_module
from app.agents.base import BaseAgent
from app.agents.orchestrator import OrchestratorAgent
from app.agents.prompts import (
    COMPOSITION_SYSTEM_INSTRUCTION,
    CRITICAL_SYSTEM_INSTRUCTION,
    NUTRITION_SYSTEM_INSTRUCTION,
    ORCHESTRATOR_SYSTEM_INSTRUCTION,
    PERSONALIZATION_SYSTEM_INSTRUCTION,
)
from app.agents.schemas import AgentExecutionError, AgentInput, AgentReport
from app.agents.specialists import build_specialist_registry
from app.api.routes import get_current_profile, get_workflow_service
from app.config.settings import Settings
from app.db.models import AnalysisVerdict, IngredientMatchType, UserObjective
from app.gemini import client as gemini_client
from app.main import create_app
from app.models.nutrition import AnalysisResult, AnalysisStatus, Product
from app.models.user import DietaryGoal, UserProfile
from app.services import nutrition_service as service_module
from app.services import nutrition_workflow_service as workflow_module
from app.services.nutrition_service import NutritionService
from app.services.nutrition_workflow_service import (
    NutritionWorkflowService,
    build_analysis_cache_key,
)


class _DummyChildAgent(BaseAgent):
    """Minimal child agent used to test topology changes in the orchestrator tree."""

    def __init__(self, name: str = "allergy_specialist") -> None:
        super().__init__(
            name=name,
            role="Especialista em Alergênicos",
            description="Analisa alergênicos declarados.",
            max_retries=0,
        )

    def _execute(self, agent_input: AgentInput) -> AgentReport:
        return AgentReport(
            agent_name=self.name,
            role=self.role,
            status=AnalysisStatus.RECOMMENDED,
            summary="Nenhum alergênico crítico encontrado pelo especialista.",
            findings=["Verificação de especialista concluída."],
        )


def test_nutrition_service_delegates_not_recommended_with_conflicts_without_override():
    def custom_llm(_prompt: str, _system_instruction: str | None = None) -> str:
        return json.dumps(
            {
                "status": "not_recommended",
                "product_name": "Biscoito Teste",
                "summary": "Contém amendoim, incompatível com alergia declarada.",
                "reasons": ["Presença de amendoim na lista de ingredientes."],
                "conflicts": [
                    {
                        "term": "amendoim",
                        "category": "allergy",
                        "profile_item": "amendoim",
                        "evidence": "Ingrediente amendoim listado no rótulo.",
                        "source_excerpt": "farinha de trigo, amendoim, açúcar",
                    }
                ],
                "evidence": ["farinha de trigo, amendoim, açúcar"],
            },
            ensure_ascii=False,
        )

    orchestrator = OrchestratorAgent(
        llm_callable=custom_llm,
        provider_name="gemini",
        max_retries=0,
    )
    service = NutritionService(orchestrator=orchestrator)
    product = Product(name="Biscoito Teste", ingredients_text="farinha de trigo, amendoim, açúcar")
    profile = UserProfile(goal=DietaryGoal.WEIGHT_LOSS, allergies=["amendoim"])

    result = service.analyze(product, profile)

    assert result.status == AnalysisStatus.NOT_RECOMMENDED
    assert result.provider == "gemini"
    assert result.provider != "deterministic_nutrition"
    assert len(result.conflicts) == 1
    assert result.conflicts[0].term == "amendoim"
    assert result.conflicts[0].category == "allergy"
    assert result.reasons == ["Presença de amendoim na lista de ingredientes."]


def test_nutrition_service_preserves_orchestrator_recommended_without_deterministic_override():
    def custom_llm(_prompt: str, _system_instruction: str | None = None) -> str:
        return json.dumps(
            {
                "status": "recommended",
                "product_name": "Bebida Láctea",
                "summary": "Aprovado pelo agente orquestrador.",
                "reasons": ["Decisão soberana da IA preservada."],
                "conflicts": [],
                "evidence": ["leite integral"],
            },
            ensure_ascii=False,
        )

    orchestrator = OrchestratorAgent(
        llm_callable=custom_llm,
        provider_name="gemini",
        max_retries=0,
    )
    service = NutritionService(orchestrator=orchestrator)
    # Even with a declared allergy matching text, NutritionService does not apply deterministic overrides.
    product = Product(name="Bebida Láctea", ingredients_text="leite integral")
    profile = UserProfile(goal=DietaryGoal.MUSCLE_GAIN, allergies=["leite"])

    result = service.analyze(product, profile)

    assert result.status == AnalysisStatus.RECOMMENDED
    assert result.conflicts == []
    assert result.summary == "Aprovado pelo agente orquestrador."


def test_nutrition_service_with_mock_orchestrator_handles_allergy_and_safe_products():
    orchestrator = OrchestratorAgent(provider_name="mock", max_retries=0)
    service = NutritionService(orchestrator=orchestrator)

    unsafe_result = service.analyze(
        Product(name="Leite Integral", ingredients_text="Leite integral, estabilizante"),
        UserProfile(allergies=["leite"]),
    )
    assert unsafe_result.status == AnalysisStatus.NOT_RECOMMENDED
    assert unsafe_result.conflicts
    assert unsafe_result.provider == "mock"

    safe_result = service.analyze(
        Product(name="Arroz Branco", ingredients_text="Arroz polido"),
        UserProfile(allergies=["leite"]),
    )
    assert safe_result.status == AnalysisStatus.RECOMMENDED
    assert safe_result.conflicts == []
    assert safe_result.provider == "mock"


def test_nutrition_service_iterative_retry_recovers_on_second_attempt():
    prompts_seen: list[str] = []

    def flaky_llm(prompt: str, _system_instruction: str | None = None) -> str:
        prompts_seen.append(prompt)
        if len(prompts_seen) == 1:
            return "not-valid-json"
        return json.dumps(
            {
                "status": "recommended",
                "product_name": "Aveia",
                "summary": "Análise recuperada após retry.",
                "reasons": ["Aveia compatível com o perfil."],
                "conflicts": [],
                "evidence": ["aveia em flocos"],
            },
            ensure_ascii=False,
        )

    orchestrator = OrchestratorAgent(
        llm_callable=flaky_llm,
        provider_name="gemini",
        max_retries=1,
    )
    service = NutritionService(orchestrator=orchestrator)

    result = service.analyze(
        Product(name="Aveia", ingredients_text="aveia em flocos"),
        UserProfile(goal=DietaryGoal.WEIGHT_LOSS),
    )

    assert len(prompts_seen) == 2
    assert "Tentativa 1 falhou" in prompts_seen[1]
    assert result.status == AnalysisStatus.RECOMMENDED
    assert result.summary == "Análise recuperada após retry."


def test_nutrition_service_propagates_agent_execution_error_when_retries_exhausted():
    attempts = 0

    def always_invalid_llm(_prompt: str, _system_instruction: str | None = None) -> str:
        nonlocal attempts
        attempts += 1
        return "{broken-json"

    orchestrator = OrchestratorAgent(
        llm_callable=always_invalid_llm,
        provider_name="gemini",
        max_retries=2,
    )
    service = NutritionService(orchestrator=orchestrator)

    with pytest.raises(AgentExecutionError) as exc_info:
        service.analyze(
            Product(name="Aveia", ingredients_text="aveia em flocos"),
            UserProfile(goal=DietaryGoal.WEIGHT_LOSS),
        )

    assert attempts == 3
    assert exc_info.value.agent_name == "orchestrator"
    assert exc_info.value.attempts == 3
    assert len(exc_info.value.errors) == 3


def test_cache_key_changes_when_orchestrator_agent_topology_changes():
    user_id = uuid4()
    product = Product(ean="7891000325858", name="Ninho", ingredients_text="Leite integral")
    profile = UserProfile(goal=DietaryGoal.MUSCLE_GAIN, allergies=["amendoim"])

    orchestrator = OrchestratorAgent(provider_name="mock")
    service = NutritionService(orchestrator=orchestrator)

    topology_before = service.get_agent_topology()
    key_before = build_analysis_cache_key(
        user_id,
        product,
        profile,
        provider="mock",
        model="gemini-3.6-flash",
        prompt_version="v0008",
        agent_topology=topology_before,
    )

    orchestrator.add_child(_DummyChildAgent("allergy_specialist"))
    topology_after = service.get_agent_topology()
    key_after = build_analysis_cache_key(
        user_id,
        product,
        profile,
        provider="mock",
        model="gemini-3.6-flash",
        prompt_version="v0008",
        agent_topology=topology_after,
    )

    assert topology_before != topology_after
    assert len(topology_after["children"]) == 1
    assert key_before != key_after


class _FakeSession:
    def __init__(self, profile_row: SimpleNamespace, product_row: SimpleNamespace) -> None:
        self._profile_row = profile_row
        self._product_row = product_row

    def __enter__(self) -> _FakeSession:
        return self

    def __exit__(self, *_args: object) -> bool:
        return False

    def begin(self) -> _FakeSession:
        return self

    def get(self, model: type, key: object) -> SimpleNamespace | None:
        if model is workflow_module.UserProfileRecord and key == self._profile_row.id:
            return self._profile_row
        if model is workflow_module.ProductRecord and key == self._product_row.id:
            return self._product_row
        if model is workflow_module.ProductCaptureRecord:
            return SimpleNamespace(
                id=key,
                analysis_id=None,
                analysis_origin=None,
                processing_status="pending",
            )
        return None

    def scalar(self, *_args: object) -> None:
        return None

    def scalars(self, *_args: object) -> SimpleNamespace:
        return SimpleNamespace(one=lambda: self._product_row)

    def add(self, _obj: object) -> None:
        return None

    def flush(self) -> None:
        return None

    def refresh(self, _obj: object) -> None:
        return None


_STAGES = {
    NUTRITION_SYSTEM_INSTRUCTION: "nutrition",
    COMPOSITION_SYSTEM_INSTRUCTION: "composition",
    PERSONALIZATION_SYSTEM_INSTRUCTION: "personalization",
    CRITICAL_SYSTEM_INSTRUCTION: "critical",
    ORCHESTRATOR_SYSTEM_INSTRUCTION: "orchestrator",
}
_CONFLICT = {
    "term": "amendoim",
    "category": "allergy",
    "profile_item": "amendoim",
    "evidence": "Presença descrita na lista.",
    "source_excerpt": "amendoim torrado",
}


def _simulate_gemini(prompt, *, system_instruction, response_mime_type):
    stage = _STAGES[system_instruction]
    assert response_mime_type == "application/json"
    assert "ana@example.test" not in prompt
    assert "Nome Privado" not in prompt
    if stage == "critical":
        assert all(f'"agent_name": "{name}"' in prompt for name in (
            "nutrition", "composition", "personalization",
        ))
        return json.dumps({
            "summary": "Revisão simulada.", "findings": ["Ressalva da revisão."],
            "conflicts": [_CONFLICT], "evidence": ["amendoim torrado"],
        })
    if stage == "orchestrator":
        assert '"agent_name": "critical"' in prompt
        assert "original_reports" not in prompt
        assert "Ressalva da revisão." in prompt
        assert _CONFLICT["evidence"] in prompt
        return json.dumps({
            "status": "not_recommended", "summary": "Síntese simulada.",
            "conflicts": [_CONFLICT], "evidence": ["amendoim torrado"],
        })
    return json.dumps({"summary": f"Relatório de {stage}."})


@pytest.fixture
def default_gemini_workflow(monkeypatch):
    settings = Settings(_env_file=None, nutrition_provider="gemini", multiagent_max_retries=0)
    monkeypatch.setattr(service_module, "get_settings", lambda: settings)
    monkeypatch.setattr(base_module, "get_settings", lambda: settings)
    monkeypatch.setattr(workflow_module, "get_settings", lambda: settings)
    generate = Mock(side_effect=_simulate_gemini)
    monkeypatch.setattr(gemini_client, "generate_response", generate)
    profile = SimpleNamespace(
        id=uuid4(), name_or_nickname="Nome Privado", email="ana@example.test", age_range="30-39",
        objective=UserObjective.WEIGHT_LOSS, declared_allergies=["amendoim"],
        avoided_ingredients=[], food_preferences=[], onboarding_completed=True,
    )
    product = SimpleNamespace(
        id=uuid4(), ean="7891000325858", name="Snack", brand=None,
        ingredients_raw="amendoim torrado", ingredients_normalized=["amendoim torrado"],
        serving_information=None, nutrition_table=None,
    )
    workflow = NutritionWorkflowService(
        session_factory=lambda: _FakeSession(profile, product),
        open_food_facts=SimpleNamespace(),
    )
    cache = {}
    monkeypatch.setattr(workflow, "_find_cached", cache.get)
    persist_analysis = workflow_module.persist_analysis

    def save(session, *, user_id, product, result, cache_key):
        assert user_id == profile.id
        assert isinstance(result, AnalysisResult)
        row = persist_analysis(
            session, user_id=user_id, product=product, result=result, cache_key=cache_key
        )
        # A sessão simulada fornece os campos que o PostgreSQL preenche na gravação.
        row.id = uuid4()
        row.created_at = datetime.now(timezone.utc)
        row.product = workflow_module.ProductRecord(id=product.id, name=product.name)
        cache[cache_key] = row
        return row

    persist = Mock(side_effect=save)
    monkeypatch.setattr(workflow_module, "persist_analysis", persist)
    return SimpleNamespace(
        workflow=workflow, generate=generate, persist=persist, cache=cache,
        profile=profile, product=product, settings=settings,
    )


def test_default_gemini_api_cache_miss_then_hit(default_gemini_workflow):
    case = default_gemini_workflow
    service = case.workflow.nutrition_service
    topology = service.get_agent_topology()
    assert topology["name"] == "orchestrator"
    assert [child["name"] for child in topology["children"]] == ["critical"]
    assert [child["name"] for child in topology["children"][0]["children"]] == [
        "nutrition", "composition", "personalization",
    ]
    fresh = NutritionService()
    assert fresh.get_agent_topology() == topology
    assert fresh.orchestrator.children[0] is not service.orchestrator.children[0]
    key_params = dict(
        provider="gemini", model=case.settings.gemini_model,
        prompt_version=case.settings.analysis_prompt_version,
    )
    direct_key = build_analysis_cache_key(
        case.profile.id, workflow_module.product_to_domain(case.product),
        workflow_module.profile_to_domain(case.profile), **key_params,
        agent_topology=OrchestratorAgent().get_tree_topology(),
    )
    case.cache[direct_key] = object()
    parallel = Barrier(3, timeout=5)

    def respond(prompt, **kwargs):
        if _STAGES[kwargs["system_instruction"]] in {"nutrition", "composition", "personalization"}:
            parallel.wait()
        return _simulate_gemini(prompt, **kwargs)

    case.generate.side_effect = respond
    app = create_app(case.settings)
    app.dependency_overrides[get_current_profile] = lambda: UserProfile(id=str(case.profile.id))
    app.dependency_overrides[get_workflow_service] = lambda: case.workflow
    url = f"/api/v1/profiles/{case.profile.id}/products/{case.product.id}/analysis"
    with TestClient(app) as client:
        first = client.post(url)
        cached = client.post(url)

    assert first.status_code == cached.status_code == 200
    assert first.json() == cached.json()
    result = AnalysisResult.model_validate(first.json())
    assert result.status == AnalysisStatus.NOT_RECOMMENDED
    assert result.conflicts[0].source_excerpt == "amendoim torrado"
    assert result.evidence == ["amendoim torrado"]
    case.persist.assert_called_once()
    persisted = case.persist.call_args.kwargs
    assert persisted["cache_key"] != direct_key
    assert persisted["result"].evidence == ["amendoim torrado"]
    stages = [_STAGES[call.kwargs["system_instruction"]] for call in case.generate.call_args_list]
    assert set(stages[:3]) == {"nutrition", "composition", "personalization"}
    assert stages[3:] == ["critical", "orchestrator"]


@pytest.mark.parametrize("failing_stage", list(_STAGES.values()))
def test_default_gemini_failure_does_not_persist(default_gemini_workflow, failing_stage):
    case = default_gemini_workflow

    def respond(prompt, **kwargs):
        if _STAGES[kwargs["system_instruction"]] == failing_stage:
            return "{"
        return _simulate_gemini(prompt, **kwargs)

    case.generate.side_effect = respond
    app = create_app(case.settings)
    app.dependency_overrides[get_current_profile] = lambda: UserProfile(id=str(case.profile.id))
    app.dependency_overrides[get_workflow_service] = lambda: case.workflow
    with TestClient(app) as client:
        response = client.post(
            f"/api/v1/profiles/{case.profile.id}/products/{case.product.id}/analysis"
        )

    assert response.status_code == 502
    assert response.json() == {"detail": "Analysis provider failed"}
    case.persist.assert_not_called()
    assert not case.cache
    stages = [_STAGES[call.kwargs["system_instruction"]] for call in case.generate.call_args_list]
    assert stages.count(failing_stage) == 1
    assert ("orchestrator" in stages) == (failing_stage == "orchestrator")


def test_default_mock_and_explicit_injections_keep_direct_paths(monkeypatch):
    monkeypatch.setattr(
        service_module, "get_settings", lambda: Settings(_env_file=None, nutrition_provider="mock")
    )
    product = Product(name="Aveia", ingredients=["aveia"])
    profile = UserProfile()
    mock_service = NutritionService()
    assert mock_service.get_agent_topology()["children"] == []
    assert mock_service.analyze(product, profile).provider == "mock"

    injected_llm = Mock(return_value='{"status": "attention", "summary": "Injetado."}')
    orchestrator = OrchestratorAgent(llm_callable=injected_llm)
    injected_service = NutritionService(orchestrator=orchestrator)
    assert injected_service.orchestrator is orchestrator
    assert injected_service.analyze(product, profile).summary == "Injetado."
    assert "MODO ANÁLISE DIRETA" in injected_llm.call_args.args[0]
    provider = Mock(return_value={
        "status": "attention", "summary": "Provider injetado.",
    })
    provider.name = "injected_provider"
    assert NutritionService(provider=provider).analyze(product, profile).summary == "Provider injetado."
    provider.assert_called_once()


def test_specialist_registry_injection_and_overlapping_contexts():
    parallel = Barrier(2, timeout=5)

    def personalize(prompt, _instruction):
        parallel.wait()
        data = json.loads(prompt.split("\n", 1)[1])
        term = data["profile"]["allergies"][0]
        assert data["product"]["ingredients"] == [term]
        assert "privado@example.test" not in prompt
        return json.dumps({"summary": term})

    def review(prompt, _instruction):
        original, reports = prompt.split("\n\n", 1)
        term = json.loads(original.split("\n", 1)[1])["profile"]["allergies"][0]
        assert json.loads(reports.split("\n", 1)[1])[2]["summary"] == term
        return json.dumps({"summary": term})

    def synthesize(prompt, _instruction):
        section = prompt.split("RELATÓRIOS DOS AGENTES ESPECIALISTAS (JSON):\n", 1)[1]
        term = json.loads(section.split("\n\n", 1)[0])[0]["summary"]
        return json.dumps({"status": "attention", "summary": term})

    registry = build_specialist_registry(
        nutrition_llm=Mock(return_value='{"summary": "Tabela."}'),
        composition_llm=Mock(return_value='{"summary": "Composição."}'),
        personalization_llm=personalize,
        critical_llm=review,
    )
    assert registry.list_names() == ["critical"]
    root = OrchestratorAgent(llm_callable=synthesize, max_retries=0)
    registry.attach_to(root)
    service = NutritionService(orchestrator=root)

    def analyze(term):
        product = Product(name="Produto", ingredients=[term])
        profile = UserProfile(email="privado@example.test", allergies=[term])
        return service.analyze(product, profile).summary

    with ThreadPoolExecutor(max_workers=2) as executor:
        assert list(executor.map(analyze, ["leite", "soja"])) == ["leite", "soja"]


@contextmanager
def _noop_lock(_key: str):
    yield


def test_workflow_analyze_product_end_to_end_with_orchestrator_and_mocked_db(monkeypatch):
    user_id = uuid4()
    product_id = uuid4()
    now = datetime.now(timezone.utc)

    profile_row = SimpleNamespace(
        id=user_id,
        name_or_nickname="Ana",
        email="ana@example.com",
        age_range="30-39",
        objective=UserObjective.WEIGHT_LOSS,
        declared_allergies=["amendoim"],
        avoided_ingredients=[],
        food_preferences=[],
        onboarding_completed=True,
    )
    product_row = SimpleNamespace(
        id=product_id,
        ean="7891000325858",
        name="Snack de Amendoim",
        brand="Marca Teste",
        ingredients_raw="Milho, amendoim torrado, sal",
        ingredients_normalized=["milho", "amendoim torrado", "sal"],
        serving_information=None,
        nutrition_table=None,
    )

    persisted_calls: list[dict[str, object]] = []

    def fake_persist_analysis(_session, *, user_id, product, result: AnalysisResult, cache_key: str):
        persisted_calls.append({"user_id": user_id, "result": result, "cache_key": cache_key})
        return SimpleNamespace(
            id=uuid4(),
            created_at=now,
            verdict=AnalysisVerdict.AVOID,
            summary=result.summary,
            reasons=result.reasons,
            product=product,
            ingredient_matches=[
                SimpleNamespace(
                    match_type=IngredientMatchType.ALLERGEN,
                    raw_name="amendoim",
                    matched_profile_term="amendoim",
                    explanation="Contém amendoim",
                    evidence_reference="Milho, amendoim torrado, sal",
                )
            ],
        )

    monkeypatch.setattr(workflow_module, "analysis_lock", _noop_lock)
    monkeypatch.setattr(workflow_module, "persist_analysis", fake_persist_analysis)

    orchestrator = OrchestratorAgent(provider_name="mock", max_retries=0)
    nutrition_service = NutritionService(orchestrator=orchestrator)
    workflow = NutritionWorkflowService(
        session_factory=lambda: _FakeSession(profile_row, product_row),
        open_food_facts=SimpleNamespace(),
        nutrition_service=nutrition_service,
    )

    result = workflow.analyze_product(user_id, product_id)

    assert len(persisted_calls) == 1
    assert result.status == AnalysisStatus.NOT_RECOMMENDED
    assert result.provider == "mock"
    assert result.provider != "deterministic_nutrition"
    assert result.conflicts
    assert result.conflicts[0].term == "amendoim"


def test_workflow_capture_ean_end_to_end_with_mocked_off_and_orchestrator(monkeypatch):
    user_id = uuid4()
    product_id = uuid4()
    capture_id = uuid4()
    now = datetime.now(timezone.utc)

    profile_row = SimpleNamespace(
        id=user_id,
        name_or_nickname="Carlos",
        email="carlos@example.com",
        age_range="25-29",
        objective=UserObjective.MUSCLE_GAIN,
        declared_allergies=[],
        avoided_ingredients=[],
        food_preferences=[],
        onboarding_completed=True,
    )
    product_row = SimpleNamespace(
        id=product_id,
        ean="7891000325858",
        name="Iogurte Natural",
        brand="Laticínios",
        ingredients_raw="Leite integral, fermento lácteo",
        ingredients_normalized=["leite integral", "fermento lacteo"],
        serving_information=None,
        nutrition_table=None,
    )

    class _CaptureFakeSession(_FakeSession):
        def add(self, obj: object) -> None:
            if getattr(obj, "id", None) is None:
                obj.id = capture_id

    def fake_off_get_product(ean: str) -> Product:
        return Product(
            ean=ean,
            name="Iogurte Natural",
            brand="Laticínios",
            ingredients_text="Leite integral, fermento lácteo",
        )

    def fake_persist_analysis(_session, *, user_id, product, result: AnalysisResult, cache_key: str):
        del user_id, cache_key
        return SimpleNamespace(
            id=uuid4(),
            created_at=now,
            verdict=AnalysisVerdict.RECOMMENDED,
            summary=result.summary,
            reasons=result.reasons,
            product=product,
            ingredient_matches=[],
        )

    monkeypatch.setattr(workflow_module, "analysis_lock", _noop_lock)
    monkeypatch.setattr(workflow_module, "persist_analysis", fake_persist_analysis)

    orchestrator = OrchestratorAgent(
        llm_callable=lambda _p, _s=None: json.dumps(
            {
                "status": "recommended",
                "product_name": "Iogurte Natural",
                "summary": "Produto adequado ao objetivo de ganho muscular.",
                "reasons": ["Boa fonte proteica sem conflitos."],
                "conflicts": [],
                "evidence": ["Leite integral, fermento lácteo"],
            },
            ensure_ascii=False,
        ),
        provider_name="gemini",
        max_retries=0,
    )
    workflow = NutritionWorkflowService(
        session_factory=lambda: _CaptureFakeSession(profile_row, product_row),
        open_food_facts=SimpleNamespace(get_product=fake_off_get_product),
        nutrition_service=NutritionService(orchestrator=orchestrator),
    )

    outcome = workflow.capture_ean(user_id, "7891000325858")

    assert outcome.capture_id == str(capture_id)
    assert outcome.source_status == "found"
    assert outcome.product is not None
    assert outcome.product.ean == "7891000325858"
    assert outcome.analysis is not None
    assert outcome.analysis.status == AnalysisStatus.RECOMMENDED
    assert outcome.analysis.provider == "gemini"
    assert outcome.analysis.provider != "deterministic_nutrition"
