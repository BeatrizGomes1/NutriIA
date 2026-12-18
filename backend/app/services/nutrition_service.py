from typing import Any

from app.agents.orchestrator import OrchestratorAgent, build_default_orchestrator
from app.agents.specialists import build_specialist_registry
from app.config.settings import get_settings
from app.models.nutrition import (
    AnalysisContext,
    AnalysisResult,
    Product,
)
from app.models.user import UserProfile

from .analysis_provider import (
    AnalysisProvider,
    GeminiAnalysisProvider,
    MockAnalysisProvider,
    parse_provider_result,
)
from .deterministic_guardrails import apply_deterministic_guardrails


def build_analysis_provider(provider_name: str | None = None) -> AnalysisProvider:
    selected_provider = provider_name or get_settings().nutrition_provider
    if selected_provider == "mock":
        return MockAnalysisProvider()
    if selected_provider == "gemini":
        return GeminiAnalysisProvider()
    raise ValueError(f"Unsupported nutrition provider: {selected_provider}")


class NutritionService:
    """Prepara o contexto nutricional e delega a análise ao OrchestratorAgent ou provedor."""

    def __init__(
        self,
        provider: AnalysisProvider | None = None,
        orchestrator: OrchestratorAgent | None = None,
    ) -> None:
        self.provider = provider
        if orchestrator is not None:
            self.orchestrator: OrchestratorAgent | None = orchestrator
            self.provider_name = orchestrator.provider_name
        elif provider is not None:
            self.orchestrator = None
            self.provider_name = getattr(provider, "name", "custom")
        else:
            provider_name = get_settings().nutrition_provider.strip().lower()
            registry = build_specialist_registry() if provider_name == "gemini" else None
            self.orchestrator = build_default_orchestrator(
                provider_name=provider_name, registry=registry
            )
            self.provider_name = self.orchestrator.provider_name

    def prepare(self, product: Product, profile: UserProfile) -> AnalysisContext:
        ingredient_text = product.ingredient_text()
        blocking_reasons: list[str] = []

        if not product.has_identity():
            blocking_reasons.append("Não foi possível identificar o produto por nome ou EAN.")

        if not ingredient_text.strip():
            blocking_reasons.append("A lista de ingredientes é necessária para uma análise confiável.")

        return AnalysisContext(
            product=product,
            profile={
                "goal": profile.goal,
                "allergies": profile.allergies,
                "restrictions": profile.restrictions,
                "preferences": profile.preferences,
                "health_conditions": profile.health_conditions,
            },
            blocking_reasons=blocking_reasons,
        )

    def get_agent_topology(self) -> dict[str, Any]:
        """Retorna a topologia da árvore de agentes para composição da chave de cache."""
        if self.orchestrator is not None:
            return self.orchestrator.get_tree_topology()
        return {"provider": self.provider_name}

    def analyze(self, product: Product, profile: UserProfile) -> AnalysisResult:
        context = self.prepare(product, profile)
        if self.orchestrator is not None:
            result = self.orchestrator.analyze(context)
        else:
            assert self.provider is not None
            raw_response = self.provider(context)
            result = parse_provider_result(raw_response, self.provider_name, context)
        return apply_deterministic_guardrails(result, context)


def analyze_product(
    product: Product,
    profile: UserProfile,
    provider: AnalysisProvider | None = None,
    orchestrator: OrchestratorAgent | None = None,
) -> AnalysisResult:
    """Ponto de entrada prático para um adaptador de API ou serviço da aplicação."""
    return NutritionService(provider=provider, orchestrator=orchestrator).analyze(
        product, profile
    )
