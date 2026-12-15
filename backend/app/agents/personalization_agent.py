from __future__ import annotations

import json

from pydantic import ValidationError

from app.agents.base import BaseAgent
from app.agents.orchestrator import LLMCallable, default_gemini_llm
from app.agents.prompts import (
    PERSONALIZATION_SYSTEM_INSTRUCTION,
    build_personalization_payload,
    build_personalization_prompt,
)
from app.agents.schemas import AgentInput, AgentReport, AgentValidationError


class PersonalizationAgent(BaseAgent):
    """Relaciona os dados disponíveis do produto aos itens declarados no perfil."""

    def __init__(
        self,
        *,
        llm_callable: LLMCallable | None = None,
        max_retries: int | None = None,
    ) -> None:
        super().__init__(
            name="personalization",
            role="Especialista em personalização alimentar",
            description="Relaciona os ingredientes e a tabela nutricional ao perfil alimentar.",
            max_retries=max_retries,
        )
        self._llm_callable = default_gemini_llm if llm_callable is None else llm_callable

    def _execute(self, agent_input: AgentInput) -> AgentReport:
        response = self._llm_callable(
            build_personalization_prompt(agent_input), PERSONALIZATION_SYSTEM_INSTRUCTION
        )
        try:
            payload = json.loads(response)
        except json.JSONDecodeError as error:
            raise AgentValidationError(f"Resposta de personalização contém JSON inválido: {error}") from error

        if not isinstance(payload, dict):
            raise AgentValidationError("Resposta de personalização deve ser um objeto JSON.")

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
            # O feedback informa os campos inválidos sem repetir seus valores.
            fields = ", ".join(
                ".".join(map(str, item["loc"])) for item in error.errors(include_input=False)
            )
            raise AgentValidationError(f"Campos inválidos no relatório de personalização: {fields}.") from error

        if not report.summary.strip():
            raise AgentValidationError("Resposta de personalização deve incluir um resumo.")

        report.raw_data["personalization"] = build_personalization_payload(agent_input.context)
        return report
