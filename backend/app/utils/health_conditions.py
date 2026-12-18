"""Canonização e referências auxiliares de condições de saúde declaradas no perfil."""

from __future__ import annotations

from collections.abc import Sequence
from enum import StrEnum

from app.models.nutrition import NutritionBasis, NutritionFacts
from app.utils.helpers import contains_term, normalize_text


class HealthConditionSlug(StrEnum):
    DIABETES = "diabetes"
    HYPERTENSION = "hypertension"
    HIGH_CHOLESTEROL = "high_cholesterol"
    KIDNEY_DISEASE = "kidney_disease"
    CELIAC_DISEASE = "celiac_disease"


# Referência de rotulagem nutricional frontal (ANVISA RDC 429/2020) por 100 g / 100 ml.
HIGH_SUGAR_PER_100G = 15.0
HIGH_SUGAR_PER_100ML = 7.5
HIGH_SODIUM_PER_100G = 600.0
HIGH_SODIUM_PER_100ML = 300.0

_CONDITION_TOKENS: tuple[tuple[HealthConditionSlug, tuple[str, ...]], ...] = (
    (
        HealthConditionSlug.DIABETES,
        (
            "diabetes",
            "diabetico",
            "diabetica",
            "pre diabetes",
            "resistencia a insulina",
        ),
    ),
    (
        HealthConditionSlug.HYPERTENSION,
        (
            "hipertensao",
            "pressao alta",
            "hipertenso",
            "hipertensa",
            "hypertension",
        ),
    ),
    (
        HealthConditionSlug.HIGH_CHOLESTEROL,
        (
            "colesterol alto",
            "colesterol",
            "hipercolesterolemia",
            "dislipidemia",
            "high cholesterol",
        ),
    ),
    (
        HealthConditionSlug.KIDNEY_DISEASE,
        (
            "doenca renal",
            "insuficiencia renal",
            "problema renal",
            "renal",
            "kidney disease",
        ),
    ),
    (
        HealthConditionSlug.CELIAC_DISEASE,
        (
            "doenca celiaca",
            "celiaco",
            "celiaca",
            "celiac",
        ),
    ),
)

HIGH_CHOLESTEROL_INGREDIENT_TERMS: tuple[str, ...] = (
    "gordura vegetal hidrogenada",
    "gordura parcialmente hidrogenada",
    "gordura hidrogenada",
    "gordura trans",
    "acidos graxos trans",
    "hydrogenated vegetable fat",
    "partially hydrogenated",
    "trans fat",
    "banha",
)

KIDNEY_ADDITIVE_TERMS: tuple[str, ...] = (
    "acido fosforico",
    "phosphoric acid",
    "cloreto de potassio",
    "potassium chloride",
    "polifosfato",
    "pirofosfato",
    "trifosfato",
    "fosfato",
    "phosphate",
)

NEGATED_GLUTEN_PHRASES: tuple[str, ...] = (
    "nao contem gluten",
    "sem gluten",
    "zero gluten",
    "livre de gluten",
    "gluten free",
    "isento de gluten",
)


def strip_negated_gluten_phrases(text: str) -> str:
    """Remove declarações explícitas de ausência de glúten antes de buscar fontes de glúten."""
    normalized = normalize_text(text)
    for phrase in NEGATED_GLUTEN_PHRASES:
        normalized = normalized.replace(phrase, " ")
    return " ".join(normalized.split())


def canonicalize_health_condition(term: str) -> HealthConditionSlug | None:
    """Mapeia uma condição declarada para seu slug canônico, ou None se for livre/customizada."""
    normalized = normalize_text(term)
    if not normalized:
        return None
    for slug, tokens in _CONDITION_TOKENS:
        if any(contains_term(normalized, token) for token in tokens):
            return slug
    return None


def extract_known_conditions(health_conditions: Sequence[str]) -> set[HealthConditionSlug]:
    """Extrai o conjunto de condições canônicas reconhecidas a partir das strings declaradas."""
    known: set[HealthConditionSlug] = set()
    for item in health_conditions:
        if not isinstance(item, str) or not item.strip():
            continue
        slug = canonicalize_health_condition(item)
        if slug is not None:
            known.add(slug)
    return known


def is_liquid_nutrition(nutrition: NutritionFacts) -> bool:
    return nutrition.basis == NutritionBasis.PER_100ML or (
        nutrition.basis == NutritionBasis.PER_SERVING and nutrition.serving_unit == "ml"
    )


def high_sugar_threshold(nutrition: NutritionFacts) -> float:
    return HIGH_SUGAR_PER_100ML if is_liquid_nutrition(nutrition) else HIGH_SUGAR_PER_100G


def high_sodium_threshold(nutrition: NutritionFacts) -> float:
    return HIGH_SODIUM_PER_100ML if is_liquid_nutrition(nutrition) else HIGH_SODIUM_PER_100G


def normalize_nutrition_values_per_100(nutrition: NutritionFacts) -> dict[str, float | None]:
    """Normaliza nutrientes para 100 g / 100 ml quando a base permite comparação."""
    empty = {
        "calories_kcal": None,
        "sugars_g": None,
        "carbohydrates_g": None,
        "protein_g": None,
        "fiber_g": None,
        "sodium_mg": None,
    }
    if nutrition.basis == NutritionBasis.UNKNOWN:
        return empty
    scale = 1.0
    if nutrition.basis == NutritionBasis.PER_SERVING:
        if not nutrition.serving_quantity or nutrition.serving_quantity <= 0:
            return empty
        scale = 100.0 / nutrition.serving_quantity

    def _scaled(value: float | None) -> float | None:
        return None if value is None else max(0.0, value * scale)

    return {
        "calories_kcal": _scaled(nutrition.calories_kcal),
        "sugars_g": _scaled(nutrition.sugars_g),
        "carbohydrates_g": _scaled(nutrition.carbohydrates_g),
        "protein_g": _scaled(nutrition.protein_g),
        "fiber_g": _scaled(nutrition.fiber_g),
        "sodium_mg": _scaled(nutrition.sodium_mg),
    }


def find_matching_ingredient_term(
    ingredients_text: str,
    terms: Sequence[str],
) -> tuple[str, str] | None:
    """Encontra o primeiro termo presente em uma parte da lista de ingredientes."""
    if not ingredients_text or not ingredients_text.strip():
        return None
    parts = [
        part.strip(" \t\r\n.:")
        for chunk in ingredients_text.replace("(", ",").replace(")", ",").split(",")
        for part in chunk.split(";")
        if part.strip(" \t\r\n.:")
    ]
    ordered_terms = sorted(terms, key=len, reverse=True)
    for part in parts:
        for term in ordered_terms:
            if contains_term(part, term):
                return term, part.strip()
    return None
