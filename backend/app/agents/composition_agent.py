from __future__ import annotations

import json

from app.agents.base import BaseAgent
from app.agents.orchestrator import LLMCallable, default_gemini_llm
from app.agents.prompts import (
    COMPOSITION_SYSTEM_INSTRUCTION,
    build_composition_payload,
    build_composition_prompt,
)
from app.agents.schemas import AgentInput, AgentReport, AgentValidationError


class CompositionAgent(BaseAgent):
    """Interpreta os ingredientes e as declarações disponíveis no rótulo."""

    def __init__(
        self,
        *,
        llm_callable: LLMCallable | None = None,
        max_retries: int | None = None,
    ) -> None:
        super().__init__(
            name="composition",
            role="Especialista em composição de alimentos",
            description="Interpreta ingredientes e declarações de alergênicos e contato cruzado.",
            max_retries=max_retries,
        )
        self._llm_callable = default_gemini_llm if llm_callable is None else llm_callable

    def _execute(self, agent_input: AgentInput) -> AgentReport:
        response = self._llm_callable(
            build_composition_prompt(agent_input), COMPOSITION_SYSTEM_INSTRUCTION
        )
        try:
            payload = json.loads(response)
        except json.JSONDecodeError as error:
            raise AgentValidationError(f"Resposta de composição contém JSON inválido: {error}") from error

        if not isinstance(payload, dict):
            raise AgentValidationError("Resposta de composição deve ser um objeto JSON.")

        report = AgentReport.model_validate(
            {
                **payload,
                "agent_name": self.name,
                "role": self.role,
                "raw_data": {},
                "attempts_used": agent_input.attempt,
            }
        )
        if not report.summary.strip():
            raise AgentValidationError("Resposta de composição deve incluir um resumo.")

        report.raw_data["composition"] = build_composition_payload(agent_input.context.product)
        return report
