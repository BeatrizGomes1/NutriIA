import json
from collections.abc import Mapping
from typing import Any, Protocol

from pydantic import BaseModel, Field

from app.models.nutrition import (
    AnalysisContext,
    AnalysisResult,
    AnalysisStatus,
)
from app.utils.health_conditions import (
    HIGH_CHOLESTEROL_INGREDIENT_TERMS,
    KIDNEY_ADDITIVE_TERMS,
    HealthConditionSlug,
    canonicalize_health_condition,
    find_matching_ingredient_term,
    high_sodium_threshold,
    high_sugar_threshold,
    is_liquid_nutrition,
    normalize_nutrition_values_per_100,
    strip_negated_gluten_phrases,
)
from app.utils.helpers import normalize_text
from app.utils.ingredient_aliases import find_ingredient_alias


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
        health_conflicts, health_reasons, has_critical_condition = (
            self._evaluate_health_conditions(context)
        )
        conflicts.extend(health_conflicts)
        blocking_conflicts = [
            conflict
            for conflict in conflicts
            if conflict.category in {"allergy", "restriction"}
        ]
        reasons: list[str] = []

        if blocking_conflicts or has_critical_condition:
            status = AnalysisStatus.NOT_RECOMMENDED
            reasons.extend(
                f"Foi identificado '{conflict.term}', relacionado à declaração "
                f"'{conflict.profile_item}'."
                for conflict in blocking_conflicts
            )
            reasons.extend(health_reasons)
        elif conflicts:
            status = AnalysisStatus.ATTENTION
            reasons.extend(
                f"Foi identificado '{conflict.term}', relacionado à preferência "
                f"'{conflict.profile_item}'."
                for conflict in conflicts
                if conflict.category == "preference"
            )
            reasons.extend(health_reasons)
        else:
            status = AnalysisStatus.RECOMMENDED
            reasons.extend(health_reasons)
            if not reasons:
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

    @staticmethod
    def _evaluate_health_conditions(
        context: AnalysisContext,
    ) -> tuple[list[ProviderConflict], list[str], bool]:
        raw_conditions = context.profile.get("health_conditions", [])
        if not isinstance(raw_conditions, list):
            return [], [], False

        product = context.product
        ingredient_text = product.ingredient_text()
        allergen_text = product.food_safety.allergen_statement or ""
        cross_contact_text = product.food_safety.cross_contact_statement or ""
        per_100 = normalize_nutrition_values_per_100(product.nutrition)
        unit_label = "100 ml" if is_liquid_nutrition(product.nutrition) else "100 g"

        conflicts: list[ProviderConflict] = []
        reasons: list[str] = []
        has_critical = False

        for condition in raw_conditions:
            if not isinstance(condition, str) or not condition.strip():
                continue
            slug = canonicalize_health_condition(condition)

            if slug == HealthConditionSlug.CELIAC_DISEASE:
                matched = False
                for source_kind, source_text in (
                    ("ingredients", ingredient_text),
                    ("allergen_statement", allergen_text),
                    ("cross_contact_statement", cross_contact_text),
                ):
                    if not source_text.strip():
                        continue
                    cleaned_source = (
                        strip_negated_gluten_phrases(source_text)
                        if source_kind != "cross_contact_statement"
                        else source_text
                    )
                    if not cleaned_source.strip():
                        continue
                    alias = find_ingredient_alias("glúten", cleaned_source)
                    if alias is None:
                        continue
                    original_alias = find_ingredient_alias("glúten", source_text)
                    excerpt = (
                        original_alias.source_excerpt
                        if original_alias is not None
                        else alias.source_excerpt
                    )
                    matched = True
                    has_critical = True
                    if source_kind == "cross_contact_statement":
                        evidence = (
                            f"O rótulo indica possível contato cruzado com '{alias.matched_term}', "
                            f"relevante para '{condition}'."
                        )
                    else:
                        evidence = (
                            f"Foi identificado '{excerpt}', incompatível com a condição "
                            f"declarada '{condition}'."
                        )
                    conflicts.append(
                        ProviderConflict(
                            term=alias.matched_term,
                            category="health_condition",
                            profile_item=condition,
                            evidence=evidence,
                            source_excerpt=excerpt,
                        )
                    )
                    reasons.append(evidence)
                    break
                if not matched:
                    reasons.append(
                        f"Não foi identificada fonte explícita de glúten para '{condition}' nos dados disponíveis."
                    )

            elif slug == HealthConditionSlug.DIABETES:
                sugar_match = find_ingredient_alias("açúcar", ingredient_text)
                if sugar_match is not None:
                    evidence = (
                        f"O ingrediente '{sugar_match.source_excerpt}' merece atenção para a condição "
                        f"declarada '{condition}'."
                    )
                    conflicts.append(
                        ProviderConflict(
                            term=sugar_match.matched_term,
                            category="health_condition",
                            profile_item=condition,
                            evidence=evidence,
                            source_excerpt=sugar_match.source_excerpt,
                        )
                    )
                    reasons.append(evidence)
                elif (
                    per_100["sugars_g"] is not None
                    and per_100["sugars_g"] >= high_sugar_threshold(product.nutrition)
                ):
                    raw_sugars = product.nutrition.sugars_g
                    excerpt = f"sugars_g: {raw_sugars:g} g"
                    evidence = (
                        f"O teor de açúcares equivale a {per_100['sugars_g']:.1f} g por {unit_label}, "
                        f"merecendo atenção para '{condition}'."
                    )
                    conflicts.append(
                        ProviderConflict(
                            term="açúcares",
                            category="health_condition",
                            profile_item=condition,
                            evidence=evidence,
                            source_excerpt=excerpt,
                        )
                    )
                    reasons.append(evidence)

            elif slug == HealthConditionSlug.HYPERTENSION:
                if (
                    per_100["sodium_mg"] is not None
                    and per_100["sodium_mg"] >= high_sodium_threshold(product.nutrition)
                ):
                    raw_sodium = product.nutrition.sodium_mg
                    excerpt = f"sodium_mg: {raw_sodium:g} mg"
                    evidence = (
                        f"O teor de sódio equivale a {per_100['sodium_mg']:.0f} mg por {unit_label}, "
                        f"merecendo atenção para '{condition}'."
                    )
                    conflicts.append(
                        ProviderConflict(
                            term="sódio",
                            category="health_condition",
                            profile_item=condition,
                            evidence=evidence,
                            source_excerpt=excerpt,
                        )
                    )
                    reasons.append(evidence)

            elif slug == HealthConditionSlug.HIGH_CHOLESTEROL:
                fat_match = find_matching_ingredient_term(
                    ingredient_text, HIGH_CHOLESTEROL_INGREDIENT_TERMS
                )
                if fat_match is not None:
                    term, excerpt = fat_match
                    evidence = (
                        f"O ingrediente '{excerpt}' merece atenção para a condição declarada '{condition}'."
                    )
                    conflicts.append(
                        ProviderConflict(
                            term=term,
                            category="health_condition",
                            profile_item=condition,
                            evidence=evidence,
                            source_excerpt=excerpt,
                        )
                    )
                    reasons.append(evidence)
                reasons.append(
                    f"A tabela nutricional estruturada não inclui gorduras saturadas ou trans para avaliação completa de '{condition}'."
                )

            elif slug == HealthConditionSlug.KIDNEY_DISEASE:
                additive_match = find_matching_ingredient_term(
                    ingredient_text, KIDNEY_ADDITIVE_TERMS
                )
                if additive_match is not None:
                    term, excerpt = additive_match
                    evidence = (
                        f"O ingrediente '{excerpt}' merece atenção para a condição declarada '{condition}'."
                    )
                    conflicts.append(
                        ProviderConflict(
                            term=term,
                            category="health_condition",
                            profile_item=condition,
                            evidence=evidence,
                            source_excerpt=excerpt,
                        )
                    )
                    reasons.append(evidence)
                if (
                    per_100["sodium_mg"] is not None
                    and per_100["sodium_mg"] >= high_sodium_threshold(product.nutrition)
                ):
                    raw_sodium = product.nutrition.sodium_mg
                    excerpt = f"sodium_mg: {raw_sodium:g} mg"
                    evidence = (
                        f"O teor de sódio equivale a {per_100['sodium_mg']:.0f} mg por {unit_label}, "
                        f"merecendo atenção para '{condition}'."
                    )
                    conflicts.append(
                        ProviderConflict(
                            term="sódio",
                            category="health_condition",
                            profile_item=condition,
                            evidence=evidence,
                            source_excerpt=excerpt,
                        )
                    )
                    reasons.append(evidence)
                reasons.append(
                    f"A tabela nutricional estruturada não informa potássio ou fósforo para avaliação completa de '{condition}'."
                )

            else:
                reasons.append(
                    f"A condição declarada '{condition}' deve ser considerada junto ao rótulo completo e orientação profissional."
                )

        return conflicts, reasons, has_critical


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
