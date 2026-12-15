from __future__ import annotations

import json

from app.agents.base import BaseAgent
from app.agents.orchestrator import LLMCallable, default_gemini_llm
from app.agents.prompts import NUTRITION_SYSTEM_INSTRUCTION, build_nutrition_prompt
from app.agents.schemas import AgentInput, AgentReport, AgentValidationError


class NutritionAgent(BaseAgent):
    """Interpreta os valores e a referência declarados na tabela nutricional."""

    def __init__(
        self,
        *,
        llm_callable: LLMCallable | None = None,
        max_retries: int | None = None,
    ) -> None:
        super().__init__(
            name="nutrition",
            role="Especialista em tabela nutricional",
            description="Interpreta os nutrientes disponíveis e a base declarada.",
            max_retries=max_retries,
        )
        self._llm_callable = default_gemini_llm if llm_callable is None else llm_callable

    def _execute(self, agent_input: AgentInput) -> AgentReport:
        response = self._llm_callable(
            build_nutrition_prompt(agent_input), NUTRITION_SYSTEM_INSTRUCTION
        )
        try:
            payload = json.loads(response)
        except json.JSONDecodeError as error:
            raise AgentValidationError(f"Resposta nutricional contém JSON inválido: {error}") from error

        if not isinstance(payload, dict):
            raise AgentValidationError("Resposta nutricional deve ser um objeto JSON.")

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
            raise AgentValidationError("Resposta nutricional deve incluir um resumo.")

        report.raw_data["nutrition"] = agent_input.context.product.nutrition.model_dump(mode="json")
        return report
