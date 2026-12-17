"""Final deterministic checks for product-analysis safety claims."""

import re
from dataclasses import dataclass

from app.models.nutrition import (
    AnalysisContext,
    AnalysisResult,
    AnalysisStatus,
    Conflict,
)
from app.utils.helpers import normalize_text
from app.utils.ingredient_aliases import IngredientAliasMatch, find_ingredient_alias


GUARDRAILS_VERSION = "food-safety-v2"
SAFETY_DISCLAIMER = (
    "Esta análise é informativa. A ausência de conflitos identificados não garante "
    "segurança alimentar nem ausência de contaminação cruzada."
)

_PROFILE_FIELDS = {
    "allergy": "allergies",
    "restriction": "restrictions",
}


@dataclass(frozen=True)
class _VerifiedMatch:
    conflict: Conflict
    relation: str
    source_kind: str

    @property
    def blocks_recommendation(self) -> bool:
        return self.conflict.category == "allergy" or self.relation != "related"


def apply_deterministic_guardrails(
    result: AnalysisResult,
    context: AnalysisContext,
) -> AnalysisResult:
    """Apply lightweight, additive safety guardrails without overriding AI decisions."""
    ingredient_sources = _ingredient_sources(context)
    declared_sources = _declared_sources(context)
    verified_matches = _find_verified_matches(context, ingredient_sources, declared_sources)

    verified_ai_safety_conflicts: list[Conflict] = []
    unsupported_safety_conflict = False
    for conflict in result.conflicts:
        if conflict.category not in {"allergy", "restriction", "preference", "health_condition"}:
            unsupported_safety_conflict = True
        elif conflict.category in {"allergy", "restriction"}:
            if _provider_conflict_is_verified(conflict, context):
                verified_ai_safety_conflicts.append(conflict)
            else:
                unsupported_safety_conflict = True

    verified_safety_conflicts = [match.conflict for match in verified_matches]
    evidence_sources = _evidence_sources(context)
    verified_health_conditions = _verified_health_condition_conflicts(
        result,
        context,
        ingredient_sources,
        declared_sources,
        evidence_sources[1],
    )
    verified_preferences = _verified_preference_conflicts(result, context, ingredient_sources)
    conflicts = _deduplicate_conflicts([
        *verified_ai_safety_conflicts,
        *verified_safety_conflicts,
        *verified_health_conditions,
        *verified_preferences,
    ])
    evidence = list(dict.fromkeys(
        item for item in result.evidence
        if item and _evidence_is_grounded(item, evidence_sources)
    ))
    evidence.extend(
        item.source_excerpt for item in conflicts
        if item.source_excerpt and item.source_excerpt not in evidence
    )

    hard_matches = [match for match in verified_matches if match.blocks_recommendation]
    related_restrictions = [
        match for match in verified_matches
        if match.conflict.category == "restriction" and match.relation == "related"
    ]
    incomplete_reason = _incomplete_source_reason(context)

    if hard_matches:
        uncovered_matches = [
            match for match in hard_matches
            if not any(
                _conflicts_overlap(ai_conflict, match.conflict)
                for ai_conflict in verified_ai_safety_conflicts
            )
        ]
        extra_reasons = [
            match.conflict.evidence
            for match in (uncovered_matches or ([] if result.reasons else hard_matches))
        ]
        if incomplete_reason:
            extra_reasons.append(incomplete_reason)
        cross_contact_only = all(
            match.source_kind == "cross_contact_statement" for match in hard_matches
        )
        fallback_summary = (
            "Produto não recomendado para a alergia declarada devido a aviso de possível "
            "contato cruzado."
            if cross_contact_only
            else "Produto não recomendado frente a conflito identificado nos dados disponíveis."
        )
        override_summary = (
            result.status == AnalysisStatus.RECOMMENDED or not result.summary.strip()
        )
        return result.model_copy(update={
            "status": AnalysisStatus.NOT_RECOMMENDED,
            "summary": fallback_summary if override_summary else result.summary,
            "reasons": _merge_reasons(result.reasons, extra_reasons),
            "conflicts": conflicts,
            "evidence": evidence,
            "disclaimer": SAFETY_DISCLAIMER,
        })

    if incomplete_reason and result.status == AnalysisStatus.RECOMMENDED:
        return result.model_copy(update={
            "status": AnalysisStatus.INSUFFICIENT_INFORMATION,
            "summary": "Informações insuficientes para validar a segurança alimentar do produto.",
            "reasons": _merge_reasons(result.reasons, [incomplete_reason]),
            "conflicts": conflicts,
            "evidence": evidence,
            "disclaimer": SAFETY_DISCLAIMER,
        })

    if unsupported_safety_conflict:
        unverified_note = (
            "A compatibilidade não pode ser confirmada porque um conflito de alergia ou restrição "
            "não tem correspondência verificável nas fontes do produto."
        )
        if not conflicts:
            override_summary = (
                result.status == AnalysisStatus.RECOMMENDED or not result.summary.strip()
            )
            return result.model_copy(update={
                "status": AnalysisStatus.INSUFFICIENT_INFORMATION,
                "summary": (
                    "Um conflito apontado pela análise não pôde ser confirmado nos dados do produto."
                    if override_summary
                    else result.summary
                ),
                "reasons": _merge_reasons(result.reasons, [unverified_note]),
                "conflicts": conflicts,
                "evidence": evidence,
                "disclaimer": SAFETY_DISCLAIMER,
            })
        return result.model_copy(update={
            "reasons": _merge_reasons(result.reasons, [unverified_note]),
            "conflicts": conflicts,
            "evidence": evidence,
            "disclaimer": SAFETY_DISCLAIMER,
        })

    if related_restrictions and result.status == AnalysisStatus.RECOMMENDED:
        extra_reasons = [match.conflict.evidence for match in related_restrictions]
        return result.model_copy(update={
            "status": AnalysisStatus.ATTENTION,
            "summary": (
                result.summary
                if result.summary.strip()
                else "Foi encontrada uma relação indireta com um ingrediente que o usuário evita."
            ),
            "reasons": _merge_reasons(result.reasons, extra_reasons),
            "conflicts": conflicts,
            "evidence": evidence,
            "disclaimer": SAFETY_DISCLAIMER,
        })

    return result.model_copy(update={
        "conflicts": conflicts,
        "evidence": evidence,
        "disclaimer": SAFETY_DISCLAIMER,
    })


def _ingredient_sources(context: AnalysisContext) -> list[tuple[str, str]]:
    product = context.product
    sources: list[tuple[str, str]] = []
    ingredient_text = product.ingredient_text().strip()
    if ingredient_text:
        sources.append(("ingredients", ingredient_text))

    original_text = (product.food_safety.ingredient_source_text or "").strip()
    if original_text and original_text != ingredient_text:
        sources.append(("original_ingredients", original_text))
    return sources


def _declared_sources(context: AnalysisContext) -> list[tuple[str, str]]:
    safety = context.product.food_safety
    sources: list[tuple[str, str]] = []
    if safety.allergen_statement:
        sources.append(("allergen_statement", safety.allergen_statement))
    if safety.cross_contact_statement:
        sources.append(("cross_contact_statement", safety.cross_contact_statement))
    return sources


def _merge_reasons(existing: list[str], extra: list[str]) -> list[str]:
    return list(dict.fromkeys(
        reason for reason in [*existing, *extra]
        if isinstance(reason, str) and reason.strip()
    ))


def _evidence_sources(context: AnalysisContext) -> tuple[list[str], list[str]]:
    text_sources = [value for _, value in _ingredient_sources(context)]
    text_sources.extend(value for _, value in _declared_sources(context))

    goal = context.profile.get("goal")
    if goal is not None:
        text_sources.append(str(goal))
    for key in ("allergies", "restrictions", "preferences", "health_conditions"):
        items = context.profile.get(key, [])
        if isinstance(items, list):
            text_sources.extend(item for item in items if isinstance(item, str) and item)

    nutrition_tokens: list[str] = []
    nutrition_data = context.product.nutrition.model_dump(mode="json")
    for field, value in nutrition_data.items():
        if value is None or field == "serving_unit":
            continue
        text = str(value)
        nutrition_tokens.append(text)
        if "." in text:
            nutrition_tokens.append(text.replace(".", ","))
        if isinstance(value, float) and value.is_integer():
            nutrition_tokens.append(str(int(value)))

    if isinstance(context.product.serving_information, dict):
        for value in context.product.serving_information.values():
            if value is not None:
                text_sources.append(str(value))

    return text_sources, nutrition_tokens


def _text_present_in_source(excerpt: str, source: str) -> bool:
    if excerpt in source:
        return True
    norm_excerpt = normalize_text(excerpt)
    norm_source = normalize_text(source)
    return bool(norm_excerpt and norm_excerpt in norm_source)


def _evidence_is_grounded(item: str, sources: tuple[list[str], list[str]]) -> bool:
    text_sources, nutrition_tokens = sources
    if any(
        _text_present_in_source(item, source)
        for source in text_sources
        if source and source.strip()
    ):
        return True
    return any(
        re.search(rf"(?<!\d){re.escape(token)}(?!\d)", item) is not None
        for token in nutrition_tokens
        if token
    )


def _find_verified_matches(
    context: AnalysisContext,
    ingredient_sources: list[tuple[str, str]],
    declared_sources: list[tuple[str, str]],
) -> list[_VerifiedMatch]:
    matches: list[_VerifiedMatch] = []
    for category, profile_field in _PROFILE_FIELDS.items():
        profile_items = context.profile.get(profile_field, [])
        if not isinstance(profile_items, list):
            continue
        for profile_item in profile_items:
            if not isinstance(profile_item, str) or not profile_item.strip():
                continue
            sources = list(ingredient_sources)
            sources.extend(
                (kind, text) for kind, text in declared_sources
                if kind == "allergen_statement"
                or (category == "allergy" and kind == "cross_contact_statement")
            )
            for source_kind, source_text in sources:
                match = _find_match(profile_item, source_text, category)
                if match is None:
                    continue
                conflict = _build_conflict(category, profile_item, match, source_kind)
                matches.append(_VerifiedMatch(conflict, match.relation, source_kind))
    return _deduplicate_matches(matches)


def _find_match(
    profile_item: str,
    source_text: str,
    category: str,
) -> IngredientAliasMatch | None:
    match = find_ingredient_alias(profile_item, source_text)
    if match is None:
        return None

    if category == "allergy" and match.relation == "related":
        return None
    if (
        category == "allergy"
        and match.concept == "milk"
        and normalize_text(match.matched_term) == "lactose"
        and normalize_text(profile_item) != "lactose"
        and match.relation != "exact"
    ):
        return None
    return match


def _build_conflict(
    category: str,
    profile_item: str,
    match: IngredientAliasMatch,
    source_kind: str,
) -> Conflict:
    if source_kind == "cross_contact_statement":
        evidence = (
            f"O rótulo declara possível contato cruzado com '{match.matched_term}'. "
            "Isso não confirma presença, mas não permite garantir segurança para a alergia declarada."
        )
    elif match.relation == "related":
        evidence = (
            f"'{match.source_excerpt}' tem relação indireta com '{profile_item}', "
            "mas isso não comprova equivalência nem presença do item evitado."
        )
    elif source_kind == "allergen_statement":
        evidence = (
            f"A declaração de alergênicos cita '{match.source_excerpt}', "
            f"compatível com a declaração de {category} '{profile_item}'."
        )
    else:
        evidence = (
            f"O ingrediente '{match.source_excerpt}' corresponde à declaração de "
            f"{category} '{profile_item}'."
        )

    return Conflict(
        term=match.matched_term,
        category=category,
        profile_item=profile_item,
        evidence=evidence,
        source_excerpt=match.source_excerpt,
    )


def _provider_conflict_is_verified(
    conflict: Conflict,
    context: AnalysisContext,
) -> bool:
    profile_field = _PROFILE_FIELDS.get(conflict.category)
    if profile_field is None or not conflict.source_excerpt.strip():
        return False
    items = context.profile.get(profile_field, [])
    if not isinstance(items, list) or not any(
        isinstance(item, str)
        and normalize_text(item) == normalize_text(conflict.profile_item)
        for item in items
    ):
        return False

    candidate_sources = _ingredient_sources(context)
    candidate_sources.extend(
        (kind, text) for kind, text in _declared_sources(context)
        if kind == "allergen_statement"
        or (conflict.category == "allergy" and kind == "cross_contact_statement")
    )
    return any(
        _text_present_in_source(conflict.source_excerpt, text)
        for _, text in candidate_sources
    )


def _verified_health_condition_conflicts(
    result: AnalysisResult,
    context: AnalysisContext,
    ingredient_sources: list[tuple[str, str]],
    declared_sources: list[tuple[str, str]],
    nutrition_tokens: list[str],
) -> list[Conflict]:
    """Valida conflitos de health_condition emitidos pela IA sem alterar sua decisão."""
    health_conditions = context.profile.get("health_conditions", [])
    if not isinstance(health_conditions, list):
        return []

    candidate_sources = [*ingredient_sources, *declared_sources]
    verified: list[Conflict] = []
    for conflict in result.conflicts:
        if conflict.category != "health_condition" or not conflict.source_excerpt.strip():
            continue
        if not any(
            isinstance(item, str)
            and normalize_text(item) == normalize_text(conflict.profile_item)
            for item in health_conditions
        ):
            continue
        grounded_in_text = any(
            _text_present_in_source(conflict.source_excerpt, source_text)
            for _, source_text in candidate_sources
        )
        grounded_in_nutrition = _evidence_is_grounded(
            conflict.source_excerpt, ([], nutrition_tokens)
        )
        if not (grounded_in_text or grounded_in_nutrition):
            continue
        verified.append(conflict)
    return verified


def _verified_preference_conflicts(
    result: AnalysisResult,
    context: AnalysisContext,
    ingredient_sources: list[tuple[str, str]],
) -> list[Conflict]:
    preferences = context.profile.get("preferences", [])
    if not isinstance(preferences, list):
        return []

    verified: list[Conflict] = []
    for conflict in result.conflicts:
        if conflict.category != "preference" or not conflict.source_excerpt.strip():
            continue
        if not any(
            isinstance(item, str)
            and normalize_text(item) == normalize_text(conflict.profile_item)
            for item in preferences
        ):
            continue
        if not any(
            _text_present_in_source(conflict.source_excerpt, source_text)
            for _, source_text in ingredient_sources
        ):
            continue
        verified.append(conflict)
    return verified


def _incomplete_source_reason(context: AnalysisContext) -> str | None:
    product = context.product
    if not product.has_identity():
        return "O produto não pôde ser identificado com os dados disponíveis."
    if not product.ingredient_text().strip():
        return "A lista de ingredientes não está disponível para validar compatibilidade."
    if product.food_safety.ingredients_status in {"incomplete", "unreadable"}:
        return "A lista de ingredientes está incompleta ou ilegível; não é possível confirmar segurança alimentar."
    return None


def _deduplicate_matches(matches: list[_VerifiedMatch]) -> list[_VerifiedMatch]:
    seen: set[tuple[str, str, str, str]] = set()
    unique: list[_VerifiedMatch] = []
    for match in matches:
        conflict = match.conflict
        key = (
            conflict.category,
            normalize_text(conflict.profile_item),
            match.source_kind,
            normalize_text(conflict.source_excerpt),
        )
        if key not in seen:
            seen.add(key)
            unique.append(match)
    return unique


def _conflicts_overlap(first: Conflict, second: Conflict) -> bool:
    if (
        first.category != second.category
        or normalize_text(first.profile_item) != normalize_text(second.profile_item)
    ):
        return False
    first_term = normalize_text(first.term)
    second_term = normalize_text(second.term)
    first_excerpt = normalize_text(first.source_excerpt)
    second_excerpt = normalize_text(second.source_excerpt)
    return (
        first_term == second_term
        or first_excerpt == second_excerpt
        or (bool(first_excerpt) and first_excerpt in second_excerpt)
        or (bool(second_excerpt) and second_excerpt in first_excerpt)
    )


def _deduplicate_conflicts(conflicts: list[Conflict]) -> list[Conflict]:
    unique: list[Conflict] = []
    for conflict in conflicts:
        if not any(_conflicts_overlap(existing, conflict) for existing in unique):
            unique.append(conflict)
    return unique
