from app.agents.composition_agent import CompositionAgent
from app.agents.critical_agent import CriticalAgent
from app.agents.nutrition_agent import NutritionAgent
from app.agents.orchestrator import LLMCallable
from app.agents.personalization_agent import PersonalizationAgent
from app.agents.prompts import CRITICAL_AGENT_NAME
from app.agents.registry import AgentRegistry


def build_specialist_registry(
    *,
    nutrition_llm: LLMCallable | None = None,
    composition_llm: LLMCallable | None = None,
    personalization_llm: LLMCallable | None = None,
    critical_llm: LLMCallable | None = None,
) -> AgentRegistry:
    """Register a factory that builds a fresh specialist subtree for each attachment."""
    registry = AgentRegistry()

    def build_critical_subtree() -> CriticalAgent:
        return CriticalAgent(
            llm_callable=critical_llm,
            children=[
                NutritionAgent(llm_callable=nutrition_llm),
                CompositionAgent(llm_callable=composition_llm),
                PersonalizationAgent(llm_callable=personalization_llm),
            ],
        )

    registry.register(CRITICAL_AGENT_NAME, build_critical_subtree)
    return registry
