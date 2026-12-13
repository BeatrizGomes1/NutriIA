from __future__ import annotations

import json

from pydantic import ValidationError

from app.agents.base import BaseAgent
from app.agents.orchestrator import LLMCallable, default_gemini_llm
from app.agents.prompts import (
    CRITICAL_AGENT_NAME,
    CRITICAL_SYSTEM_INSTRUCTION,
    build_critical_prompt,
)
from app.agents.schemas import AgentInput, AgentReport, AgentValidationError


class CriticalAgent(BaseAgent):
    """Revisa relatórios dos especialistas à luz dos dados originais."""

    def __init__(
        self,
        *,
        llm_callable: LLMCallable | None = None,
        max_retries: int | None = None,
        children: list[BaseAgent] | None = None,
    ) -> None:
        super().__init__(
            name=CRITICAL_AGENT_NAME,
            role="Revisor crítico da análise alimentar",
            description="Confronta os relatórios dos especialistas com as fontes originais.",
            max_retries=max_retries,
            children=children,
        )
        self._llm_callable = default_gemini_llm if llm_callable is None else llm_callable

    def _execute(self, agent_input: AgentInput) -> AgentReport:
        response = self._llm_callable(build_critical_prompt(agent_input), CRITICAL_SYSTEM_INSTRUCTION)
        try:
            payload = json.loads(response)
        except json.JSONDecodeError as error:
            raise AgentValidationError(f"Revisão crítica contém JSON inválido: {error}") from error

        if not isinstance(payload, dict):
            raise AgentValidationError("Revisão crítica deve ser um objeto JSON.")

        try:
            report = AgentReport.model_validate(
                {
                    **payload,
                    "agent_name": self.name,
                    "role": self.role,
                    "raw_data": {},
                    "attempts_used": agent_input.attempt,
                }
            )
        except ValidationError as error:
            fields = ", ".join(
                ".".join(map(str, item["loc"])) for item in error.errors(include_input=False)
            )
            raise AgentValidationError(f"Campos inválidos na revisão crítica: {fields}.") from error

        if not report.summary.strip():
            raise AgentValidationError("Revisão crítica deve incluir um resumo.")

        report.raw_data["critical"] = {
            "original_reports": [
                child.model_dump(mode="json") for child in agent_input.child_reports
            ]
        }
        return report
