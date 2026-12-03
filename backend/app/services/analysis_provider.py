import json
from collections.abc import Mapping
from typing import Any, Protocol

from pydantic import BaseModel, Field

from app.models.nutrition import (
    AnalysisContext,
    AnalysisResult,
    AnalysisStatus,
)
from app.utils.helpers import normalize_text


class AnalysisProvider(Protocol):
    """Contrato compartilhado pelos provedores Gemini e simulado."""

    name: str

    def __call__(
        self, context: AnalysisContext
    ) -> "ProviderAnalysisResult | Mapping[str, Any] | str":
        ...


class ProviderConflict(BaseModel):
    """Conflito do provedor com um trecho da fonte usado para validar a análise."""

    term: str
    category: str
    profile_item: str
    evidence: str = Field(
        description="Explicação legível de como o ingrediente se relaciona ao perfil."
    )
    source_excerpt: str = Field(
        default="",
        description="Trecho literal dos ingredientes que sustenta o conflito.",
    )


class ProviderAnalysisResult(BaseModel):
    """Resposta interna do provedor antes da validação estrutural."""

    status: AnalysisStatus
    product_name: str | None = None
    summary: str
    reasons: list[str] = Field(default_factory=list)
    conflicts: list[ProviderConflict] = Field(default_factory=list)
    evidence: list[str] = Field(default_factory=list)


class GeminiAnalysisProvider:
    """Adaptador que delega a análise ao provedor Gemini."""

    name = "gemini"

    def __call__(self, context: AnalysisContext) -> str:
        from app.gemini.nutrition_ai import generate_product_analysis

        payload = context.to_provider_payload()
        return generate_product_analysis(payload)


SUMMARY_BY_STATUS = {
    AnalysisStatus.RECOMMENDED: "Recomendado para o seu perfil.",
    AnalysisStatus.ATTENTION: "Consuma com atenção.",
    AnalysisStatus.NOT_RECOMMENDED: "Não recomendamos este produto para o seu perfil.",
    AnalysisStatus.INSUFFICIENT_INFORMATION: "Informações insuficientes.",
}


class MockAnalysisProvider:
    """Substituto simples do Gemini para desenvolvimento local e testes."""

    name = "mock"

    def __call__(self, context: AnalysisContext) -> ProviderAnalysisResult:
        if context.blocking_reasons:
            status = AnalysisStatus.INSUFFICIENT_INFORMATION
            return ProviderAnalysisResult(
                status=status,
                product_name=context.product.name or context.product.ean,
                summary=SUMMARY_BY_STATUS[status],
                reasons=list(context.blocking_reasons),
            )

        conflicts = self._find_literal_conflicts(context)
        blocking_conflicts = [
            conflict
            for conflict in conflicts
            if conflict.category in {"allergy", "restriction"}
        ]
        reasons: list[str] = []

        if blocking_conflicts:
            status = AnalysisStatus.NOT_RECOMMENDED
            reasons.extend(
                f"Foi identificado '{conflict.term}', relacionado à declaração "
                f"'{conflict.profile_item}'."
                for conflict in blocking_conflicts
            )
        elif conflicts:
            status = AnalysisStatus.ATTENTION
            reasons.extend(
                f"Foi identificado '{conflict.term}', relacionado à preferência "
                f"'{conflict.profile_item}'."
                for conflict in conflicts
            )
        else:
            status = AnalysisStatus.RECOMMENDED
            reasons.append("Nenhum conflito declarado foi encontrado nos dados disponíveis.")

        return ProviderAnalysisResult(
            status=status,
            product_name=context.product.name or context.product.ean,
            summary=SUMMARY_BY_STATUS[status],
            reasons=list(dict.fromkeys(reasons)),
            conflicts=conflicts,
            evidence=list(dict.fromkeys(c.source_excerpt for c in conflicts if c.source_excerpt)),
        )

    @staticmethod
    def _find_literal_conflicts(context: AnalysisContext) -> list[ProviderConflict]:
        ingredient_text = context.product.ingredient_text()
        conflicts: list[ProviderConflict] = []

        for category, profile_item in _declared_items(context.profile):
            if not _contains_normalized_text(ingredient_text, profile_item):
                continue
            conflicts.append(
                ProviderConflict(
                    term=profile_item,
                    category=category,
                    profile_item=profile_item,
                    evidence=f"Foi identificado o ingrediente declarado: '{profile_item}'.",
                    source_excerpt=profile_item,
                )
            )
        return conflicts


def parse_provider_result(
    response: ProviderAnalysisResult | Mapping[str, Any] | str,
    provider_name: str,
    context: AnalysisContext,
) -> AnalysisResult:
    """Converte a resposta do provedor em AnalysisResult sem pós-validação determinística."""
    if isinstance(response, ProviderAnalysisResult):
        payload: dict[str, Any] = response.model_dump(mode="json")
    elif isinstance(response, Mapping):
        payload = dict(response)
    elif isinstance(response, str):
        payload = json.loads(response)
    else:
        raise TypeError("Analysis provider returned an unsupported response")

    payload.setdefault("product_name", context.product.name or context.product.ean)
    payload["provider"] = provider_name
    return AnalysisResult.model_validate(payload)


def _declared_items(profile: Mapping[str, Any]) -> list[tuple[str, str]]:
    categories = ("allergy", "restriction", "preference")
    declared: list[tuple[str, str]] = []
    for category, key in zip(categories, ("allergies", "restrictions", "preferences")):
        items = profile.get(key, [])
        if isinstance(items, list):
            declared.extend(
                (category, item)
                for item in items
                if isinstance(item, str) and item.strip()
            )
    return declared


def _contains_normalized_text(source: str, quoted_text: str) -> bool:
    normalized_source = normalize_text(source)
    normalized_quote = normalize_text(quoted_text)
    if not normalized_source or not normalized_quote:
        return False
    return f" {normalized_quote} " in f" {normalized_source} "
