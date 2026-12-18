from __future__ import annotations

import inspect
import json
import re
from collections.abc import Callable
from typing import Any, Protocol

from app.agents.base import BaseAgent
from app.agents.prompts import ORCHESTRATOR_SYSTEM_INSTRUCTION, build_orchestrator_prompt
from app.agents.registry import AgentRegistry
from app.agents.schemas import AgentInput, AgentReport, AgentValidationError
from app.config.settings import get_settings
from app.gemini import client as gemini_client
from app.models.nutrition import AnalysisContext, AnalysisResult, AnalysisStatus

_CONTEXT_JSON_RE = re.compile(
    r"CONTEXTO DO PRODUTO E PERFIL \(JSON\):\s*(\{.*?\})\s*(?:\n\n[A-ZÁÉÍÓÚÇ]|$)",
    re.DOTALL,
)


class LLMCallable(Protocol):
    """Callable interface for invoking an LLM with a prompt and optional system instruction."""

    def __call__(self, prompt: str, system_instruction: str | None = None) -> str: ...


def default_gemini_llm(
    prompt: str,
    system_instruction: str | None = None,
) -> str:
    """Invoke the configured Gemini client requesting a JSON response."""
    return gemini_client.generate_response(
        prompt,
        system_instruction=system_instruction,
        response_mime_type="application/json",
    )


def _extract_payload_from_prompt(prompt: str) -> dict[str, Any] | None:
    match = _CONTEXT_JSON_RE.search(prompt)
    if not match:
        return None
    try:
        parsed = json.loads(match.group(1))
    except json.JSONDecodeError:
        return None
    return parsed if isinstance(parsed, dict) else None


def _normalize_terms(raw_items: Any) -> list[str]:
    if not isinstance(raw_items, list):
        return []
    return [str(item).strip() for item in raw_items if str(item).strip()]


def mock_orchestrator_llm(
    prompt: str,
    system_instruction: str | None = None,
) -> str:
    """Offline mock LLM adapter returning valid JSON matching OrchestratorRawOutput."""
    del system_instruction
    payload = _extract_payload_from_prompt(prompt)
    if payload is None:
        return json.dumps(
            {
                "status": AnalysisStatus.RECOMMENDED.value,
                "product_name": None,
                "summary": "Análise simulada concluída para desenvolvimento offline.",
                "reasons": ["Resposta simulada gerada pelo provedor offline."],
                "conflicts": [],
                "evidence": [],
            },
            ensure_ascii=False,
        )

    product = payload.get("product") or {}
    profile = payload.get("profile") or {}
    blocking_reasons = payload.get("blocking_reasons") or []
    food_safety = product.get("food_safety") or {}

    product_name = product.get("name") or product.get("ean")
    ingredients_list = product.get("ingredients") or []
    ingredients_text = product.get("ingredients_text") or ", ".join(
        str(item) for item in ingredients_list if item
    )
    allergen_statement = food_safety.get("allergen_statement") or ""
    cross_contact_statement = food_safety.get("cross_contact_statement") or ""
    ingredients_status = food_safety.get("ingredients_status") or "unknown"

    searchable_parts = [
        part for part in (ingredients_text, allergen_statement) if part
    ]
    searchable_text = " | ".join(searchable_parts).lower()

    conflicts: list[dict[str, str]] = []
    evidence: list[str] = []

    for category, key in (
        ("allergy", "allergies"),
        ("restriction", "restrictions"),
        ("preference", "preferences"),
    ):
        for profile_item in _normalize_terms(profile.get(key)):
            lowered_item = profile_item.lower()
            if lowered_item and lowered_item in searchable_text:
                excerpt = allergen_statement if lowered_item in allergen_statement.lower() else ingredients_text
                conflicts.append(
                    {
                        "term": profile_item,
                        "category": category,
                        "profile_item": profile_item,
                        "evidence": f"O item '{profile_item}' foi identificado nos dados do produto.",
                        "source_excerpt": excerpt,
                    }
                )
                if excerpt and excerpt not in evidence:
                    evidence.append(excerpt)

    has_allergy_conflict = any(c["category"] == "allergy" for c in conflicts)
    has_other_conflict = any(c["category"] != "allergy" for c in conflicts)

    if has_allergy_conflict:
        status = AnalysisStatus.NOT_RECOMMENDED
        summary = "Produto não recomendado devido a conflito com alergia do perfil."
        reasons = [c["evidence"] for c in conflicts]
    elif blocking_reasons or ingredients_status in {"incomplete", "unreadable"}:
        status = AnalysisStatus.INSUFFICIENT_INFORMATION
        summary = "Informações insuficientes para concluir a análise nutricional com segurança."
        reasons = [str(reason) for reason in blocking_reasons if str(reason).strip()] or [
            f"Status da lista de ingredientes: {ingredients_status}."
        ]
    elif has_other_conflict or cross_contact_statement:
        status = AnalysisStatus.ATTENTION
        summary = "Produto requer atenção devido a restrições, preferências ou contaminação cruzada."
        reasons = [c["evidence"] for c in conflicts]
        if cross_contact_statement:
            reasons.append(f"Declaração de contaminação cruzada: {cross_contact_statement}")
            if cross_contact_statement not in evidence:
                evidence.append(cross_contact_statement)
    else:
        status = AnalysisStatus.RECOMMENDED
        summary = "Produto compatível com o perfil informado na análise simulada."
        reasons = ["Nenhum conflito identificado entre os ingredientes e o perfil do usuário."]
        if ingredients_text:
            evidence.append(ingredients_text)

    status, summary, reasons = _apply_mock_health_conditions(
        payload, status, summary, reasons, conflicts, evidence
    )

    return json.dumps(
        {
            "status": status.value,
            "product_name": product_name,
            "summary": summary,
            "reasons": reasons,
            "conflicts": conflicts,
            "evidence": evidence,
        },
        ensure_ascii=False,
    )


def _apply_mock_health_conditions(
    payload: dict[str, Any],
    status: AnalysisStatus,
    summary: str,
    reasons: list[str],
    conflicts: list[dict[str, str]],
    evidence: list[str],
) -> tuple[AnalysisStatus, str, list[str]]:
    """Aplica no mock as mesmas regras de condições de saúde do MockAnalysisProvider.

    Sem isso, com NUTRITION_PROVIDER=mock as condições declaradas eram ignoradas
    e um produto com trigo saía "recomendado" para quem tem doença celíaca.
    """
    profile = payload.get("profile") or {}
    if not _normalize_terms(profile.get("health_conditions")):
        return status, summary, reasons

    # Import local: analysis_provider não depende dos agentes, mas evita ciclo futuro.
    from app.models.nutrition import AnalysisContext, Product
    from app.services.analysis_provider import MockAnalysisProvider

    try:
        context = AnalysisContext(
            product=Product.model_validate(payload.get("product") or {}),
            profile=profile,
        )
    except ValueError:
        return status, summary, reasons
    health_conflicts, health_reasons, has_critical = (
        MockAnalysisProvider._evaluate_health_conditions(context)
    )

    for conflict in health_conflicts:
        conflicts.append(conflict.model_dump())
        if conflict.source_excerpt and conflict.source_excerpt not in evidence:
            evidence.append(conflict.source_excerpt)

    if health_conflicts and status == AnalysisStatus.RECOMMENDED:
        # A frase "nenhum conflito" deixa de ser verdadeira.
        reasons = []
    reasons = [*reasons, *(r for r in health_reasons if r not in reasons)]

    if has_critical and status != AnalysisStatus.NOT_RECOMMENDED:
        status = AnalysisStatus.NOT_RECOMMENDED
        summary = "Produto não recomendado para uma condição de saúde declarada no perfil."
    elif health_conflicts and status == AnalysisStatus.RECOMMENDED:
        status = AnalysisStatus.ATTENTION
        summary = "Produto requer atenção para uma condição de saúde declarada no perfil."
    return status, summary, reasons


def _invoke_llm(
    llm_callable: Callable[..., str],
    prompt: str,
    system_instruction: str | None,
) -> str:
    try:
        params = inspect.signature(llm_callable).parameters
    except (TypeError, ValueError):
        return llm_callable(prompt, system_instruction)

    sys_param = params.get("system_instruction")
    if sys_param is not None and sys_param.kind is inspect.Parameter.KEYWORD_ONLY:
        return llm_callable(prompt, system_instruction=system_instruction)
    if len(params) == 1 and not any(
        p.kind is inspect.Parameter.VAR_POSITIONAL for p in params.values()
    ):
        return llm_callable(prompt)
    return llm_callable(prompt, system_instruction)


def _parse_raw_response(
    raw_response: str | dict[str, Any],
    *,
    context: AnalysisContext,
    provider_name: str,
) -> AnalysisResult:
    """Deserialize raw LLM JSON into AnalysisResult without deterministic post-validation."""
    if isinstance(raw_response, str):
        cleaned = raw_response.strip()
        if cleaned.startswith("```"):
            cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
            cleaned = re.sub(r"\s*```$", "", cleaned)
        try:
            payload = json.loads(cleaned)
        except json.JSONDecodeError as error:
            raise AgentValidationError(f"Resposta da IA não é um JSON válido: {error}") from error
    elif isinstance(raw_response, dict):
        payload = dict(raw_response)
    else:
        raise AgentValidationError("Resposta da IA em formato não suportado.")

    if not isinstance(payload, dict):
        raise AgentValidationError("Resposta da IA deve ser um objeto JSON.")

    payload.setdefault("product_name", context.product.name or context.product.ean)
    payload["provider"] = provider_name
    return AnalysisResult.model_validate(payload)


class OrchestratorAgent(BaseAgent):
    """Root hierarchical agent that orchestrates nutritional and food-safety analysis."""

    name = "orchestrator"
    role = "Orquestrador Principal de Análise Nutricional"
    description = (
        "Avalia contexto do produto, segurança alimentar, perfil do usuário e relatórios "
        "de especialistas para produzir um AnalysisResult validado."
    )

    def __init__(
        self,
        *,
        llm_callable: Callable[..., str] | None = None,
        provider_name: str = "gemini",
        max_retries: int | None = None,
        children: list[BaseAgent] | None = None,
    ) -> None:
        super().__init__(
            name=self.name,
            role=self.role,
            description=self.description,
            max_retries=max_retries,
            children=children,
        )
        self.provider_name = provider_name
        if llm_callable is not None:
            self._llm_callable = llm_callable
        elif provider_name == "mock":
            self._llm_callable = mock_orchestrator_llm
        else:
            self._llm_callable = default_gemini_llm

    def _execute(self, agent_input: AgentInput) -> AgentReport:
        prompt = build_orchestrator_prompt(agent_input)
        raw_response = _invoke_llm(
            self._llm_callable,
            prompt,
            ORCHESTRATOR_SYSTEM_INSTRUCTION,
        )
        result = _parse_raw_response(
            raw_response,
            context=agent_input.context,
            provider_name=self.provider_name,
        )
        return AgentReport(
            agent_name=self.name,
            role=self.role,
            status=result.status,
            summary=result.summary,
            findings=list(result.reasons),
            conflicts=list(result.conflicts),
            evidence=list(result.evidence),
            raw_data={"analysis_result": result.model_dump(mode="json")},
        )

    def analyze(self, context: AnalysisContext) -> AnalysisResult:
        """Execute the agent tree and return the validated AnalysisResult."""
        report = self.run(context)
        return AnalysisResult.model_validate(report.raw_data["analysis_result"])


def build_default_orchestrator(
    *,
    provider_name: str | None = None,
    registry: AgentRegistry | None = None,
    llm_callable: Callable[..., str] | None = None,
) -> OrchestratorAgent:
    """Build the default OrchestratorAgent configured for the active provider and registry."""
    resolved_provider = (
        provider_name if provider_name is not None else get_settings().nutrition_provider
    ).strip().lower()

    if llm_callable is None:
        resolved_llm: Callable[..., str] = (
            mock_orchestrator_llm if resolved_provider == "mock" else default_gemini_llm
        )
    else:
        resolved_llm = llm_callable

    orchestrator = OrchestratorAgent(
        llm_callable=resolved_llm,
        provider_name=resolved_provider,
    )
    if registry is not None:
        registry.attach_to(orchestrator)
    return orchestrator
