"""Final deterministic checks for product-analysis safety claims."""

from dataclasses import dataclass

from app.models.nutrition import (
    AnalysisContext,
    AnalysisResult,
    AnalysisStatus,
    Conflict,
)
from app.utils.helpers import contains_term, normalize_text
from app.utils.ingredient_aliases import IngredientAliasMatch, find_ingredient_alias


GUARDRAILS_VERSION = "food-safety-v1"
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
    """Reconcile the provider result with literal product and profile evidence."""
    product = context.product
    ingredient_sources = _ingredient_sources(context)
    declared_sources = _declared_sources(context)
    verified_matches = _find_verified_matches(context, ingredient_sources, declared_sources)

    unsupported_safety_conflict = any(
        conflict.category not in {"allergy", "restriction", "preference"}
        or (
            conflict.category in {"allergy", "restriction"}
            and not _provider_conflict_is_verified(conflict, verified_matches, context)
        )
        for conflict in result.conflicts
    )

    verified_safety_conflicts = [match.conflict for match in verified_matches]
    verified_preferences = _verified_preference_conflicts(result, context, ingredient_sources)
    conflicts = _deduplicate_conflicts([*verified_safety_conflicts, *verified_preferences])
    evidence_sources = _evidence_sources(context)
    evidence = list(dict.fromkeys(
        item for item in result.evidence
        if item and any(item in source for source in evidence_sources)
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
        reasons = [match.conflict.evidence for match in hard_matches]
        if incomplete_reason:
            reasons.append(incomplete_reason)
        cross_contact_only = all(
            match.source_kind == "cross_contact_statement" for match in hard_matches
        )
        return result.model_copy(update={
            "status": AnalysisStatus.NOT_RECOMMENDED,
            "summary": (
                "Produto não recomendado para a alergia declarada devido a aviso de possível "
                "contato cruzado."
                if cross_contact_only
                else "Produto não recomendado frente a conflito identificado nos dados disponíveis."
            ),
            "reasons": list(dict.fromkeys(reasons)),
            "conflicts": conflicts,
            "evidence": evidence,
            "disclaimer": SAFETY_DISCLAIMER,
        })

    if incomplete_reason:
        return result.model_copy(update={
            "status": AnalysisStatus.INSUFFICIENT_INFORMATION,
            "summary": "Informações insuficientes para validar a segurança alimentar do produto.",
            "reasons": [incomplete_reason],
            "conflicts": conflicts,
            "evidence": evidence,
            "disclaimer": SAFETY_DISCLAIMER,
        })

    if unsupported_safety_conflict:
        return result.model_copy(update={
            "status": AnalysisStatus.INSUFFICIENT_INFORMATION,
            "summary": "Um conflito apontado pela análise não pôde ser confirmado nos dados do produto.",
            "reasons": [
                "A compatibilidade não pode ser confirmada porque um conflito de alergia ou restrição "
                "não tem correspondência verificável nas fontes do produto."
            ],
            "conflicts": conflicts,
            "evidence": evidence,
            "disclaimer": SAFETY_DISCLAIMER,
        })

    if related_restrictions and result.status == AnalysisStatus.RECOMMENDED:
        return result.model_copy(update={
            "status": AnalysisStatus.ATTENTION,
            "summary": "Foi encontrada uma relação indireta com um ingrediente que o usuário evita.",
            "reasons": [match.conflict.evidence for match in related_restrictions],
            "conflicts": conflicts,
            "evidence": evidence,
            "disclaimer": SAFETY_DISCLAIMER,
        })

    if context.profile.get("allergies") and result.status == AnalysisStatus.RECOMMENDED:
        return result.model_copy(update={
            "status": AnalysisStatus.ATTENTION,
            "summary": (
                "Nenhuma correspondência determinística foi encontrada, mas isso não garante "
                "ausência de alergênicos ou de contaminação cruzada."
            ),
            "reasons": [
                "A análise não pode garantir segurança para alergias apenas pela ausência de "
                "correspondências nos dados disponíveis."
            ],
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


def _evidence_sources(context: AnalysisContext) -> list[str]:
    sources = [value for _, value in _ingredient_sources(context)]
    sources.extend(value for _, value in _declared_sources(context))
    for key in ("allergies", "restrictions", "preferences"):
        items = context.profile.get(key, [])
        if isinstance(items, list):
            sources.extend(item for item in items if isinstance(item, str) and item)
    return sources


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
    matches: list[_VerifiedMatch],
    context: AnalysisContext,
) -> bool:
    profile_field = _PROFILE_FIELDS.get(conflict.category)
    if profile_field is None or not conflict.source_excerpt:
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
    if not any(conflict.source_excerpt in text for _, text in candidate_sources):
        return False

    return any(
        match.conflict.category == conflict.category
        and normalize_text(match.conflict.profile_item) == normalize_text(conflict.profile_item)
        and _find_match(conflict.profile_item, conflict.source_excerpt, conflict.category) is not None
        for match in matches
    )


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
        if conflict.category != "preference" or not conflict.source_excerpt:
            continue
        if not any(
            isinstance(item, str)
            and normalize_text(item) == normalize_text(conflict.profile_item)
            for item in preferences
        ):
            continue
        if not any(
            conflict.source_excerpt in source_text
            and contains_term(conflict.source_excerpt, conflict.profile_item)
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


def _deduplicate_conflicts(conflicts: list[Conflict]) -> list[Conflict]:
    seen: set[tuple[str, str, str, str]] = set()
    unique: list[Conflict] = []
    for conflict in conflicts:
        key = (
            conflict.category,
            normalize_text(conflict.profile_item),
            normalize_text(conflict.term),
            normalize_text(conflict.source_excerpt),
        )
        if key not in seen:
            seen.add(key)
            unique.append(conflict)
    return unique
