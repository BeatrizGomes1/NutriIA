"""Motor híbrido de recomendação baseado em pré-filtro de segurança, cosseno e avaliações."""

from __future__ import annotations

import math
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from app.models.nutrition import NutritionBasis, Product
from app.models.user import DietaryGoal, UserProfile
from app.utils.health_conditions import (
    HIGH_CHOLESTEROL_INGREDIENT_TERMS,
    KIDNEY_ADDITIVE_TERMS,
    HealthConditionSlug,
    extract_known_conditions,
    find_matching_ingredient_term,
    high_sodium_threshold,
    high_sugar_threshold,
    strip_negated_gluten_phrases,
)
from app.utils.helpers import contains_term, normalize_text
from app.utils.ingredient_aliases import find_ingredient_alias

RECOMMENDATION_DISCLAIMER = (
    "Baseado na compatibilidade com o seu perfil e avaliações de outros usuários. "
    "Sempre confira o rótulo."
)

CANONICAL_CATEGORIES: tuple[tuple[str, str], ...] = (
    ("todos", "Todos"),
    ("laticinios", "Laticínios"),
    ("snacks", "Snacks"),
    ("bebidas", "Bebidas"),
    ("paes_e_massas", "Pães e massas"),
)

CATEGORY_LABELS: dict[str, str] = {
    **dict(CANONICAL_CATEGORIES),
    "outros": "Outros",
}

FEATURE_NAMES: tuple[str, ...] = (
    "low_calorie",
    "low_sugar",
    "high_protein",
    "high_fiber",
    "low_sodium",
    "moderate_carbs",
    "sugar_free",
    "lactose_free",
    "gluten_free",
    "plant_based",
    "clean_ingredients",
)

COSINE_WEIGHT = 0.70
COMMUNITY_WEIGHT = 0.30
BAYESIAN_PRIOR_WEIGHT = 5.0
BAYESIAN_PRIOR_MEAN = 0.70

_PREFIX_RE = re.compile(
    r"^(?:sem|zero|evitar|restricao a|intolerancia a|intolerante a|alergia a|alergico a)\s+"
)
_LACTOSE_FREE_TERMS: tuple[str, ...] = (
    "zero lactose",
    "sem lactose",
    "0 lactose",
    "0% lactose",
    "livre de lactose",
    "lactose free",
    "enzima lactase",
    "lactase",
)
_GLUTEN_FREE_TERMS: tuple[str, ...] = (
    "sem gluten",
    "zero gluten",
    "livre de gluten",
    "gluten free",
    "nao contem gluten",
)
_ANIMAL_INGREDIENT_TERMS: tuple[str, ...] = (
    "leite",
    "milk",
    "caseina",
    "casein",
    "whey",
    "soro de leite",
    "lactose",
    "queijo",
    "manteiga",
    "creme de leite",
    "iogurte",
    "ovo",
    "ovos",
    "egg",
    "albumina",
    "mel",
    "honey",
    "gelatina",
    "carne",
    "frango",
    "peixe",
    "atum",
    "salmao",
    "presunto",
    "bacon",
    "banha",
    "colageno",
)


@dataclass(frozen=True)
class ProductRatingStats:
    evaluations_count: int = 0
    average_rating: float | None = None
    positive_recommends: int = 0
    total_recommends: int = 0

    @property
    def recommendation_percentage(self) -> int | None:
        if self.total_recommends > 0:
            return round((self.positive_recommends / self.total_recommends) * 100)
        if self.evaluations_count > 0 and self.average_rating is not None:
            return round((self.average_rating / 5.0) * 100)
        return None

    def bayesian_community_score(
        self,
        *,
        prior_weight: float = BAYESIAN_PRIOR_WEIGHT,
        prior_mean: float = BAYESIAN_PRIOR_MEAN,
    ) -> float | None:
        if self.total_recommends > 0:
            return (self.positive_recommends + prior_weight * prior_mean) / (
                self.total_recommends + prior_weight
            )
        if self.evaluations_count > 0 and self.average_rating is not None:
            weighted_positive = (self.average_rating / 5.0) * self.evaluations_count
            return (weighted_positive + prior_weight * prior_mean) / (
                self.evaluations_count + prior_weight
            )
        return None


@dataclass(frozen=True)
class RankedRecommendation:
    product: Product
    category: str
    category_label: str
    similarity_score: float
    compatibility_percentage: int
    recommendation_percentage: int | None
    average_rating: float | None
    evaluations_count: int
    final_score: float
    tags: list[str] = field(default_factory=list)
    match_reasons: list[str] = field(default_factory=list)
    disclaimer: str = RECOMMENDATION_DISCLAIMER


def normalize_category_slug(category: str | None) -> str:
    if not category or not category.strip():
        return "outros"
    normalized = normalize_text(category).replace(" ", "_")
    aliases = {
        "todos": "todos",
        "all": "todos",
        "laticinios": "laticinios",
        "laticinio": "laticinios",
        "snacks": "snacks",
        "snack": "snacks",
        "bebidas": "bebidas",
        "bebida": "bebidas",
        "paes_e_massas": "paes_e_massas",
        "paes": "paes_e_massas",
        "massas": "paes_e_massas",
        "outros": "outros",
    }
    return aliases.get(normalized, "outros")


def category_label_for(slug: str | None) -> str:
    return CATEGORY_LABELS.get(normalize_category_slug(slug), "Outros")


def _clean_profile_term(term: str) -> str:
    normalized = normalize_text(term)
    cleaned = _PREFIX_RE.sub("", normalized).strip()
    return cleaned or normalized


def _has_lactose_free_declaration(product: Product) -> bool:
    combined = normalize_text(
        f"{product.name or ''} {product.ingredient_text()} "
        f"{product.food_safety.allergen_statement or ''}"
    )
    return any(term in combined for term in _LACTOSE_FREE_TERMS)


def _has_gluten_free_declaration(product: Product) -> bool:
    combined = normalize_text(
        f"{product.name or ''} {product.ingredient_text()} "
        f"{product.food_safety.allergen_statement or ''}"
    )
    return any(term in combined for term in _GLUTEN_FREE_TERMS)


def _product_has_safety_conflict(product: Product, profile: UserProfile) -> bool:
    ingredient_text = product.ingredient_text()
    allergen_statement = product.food_safety.allergen_statement or ""
    cross_contact_statement = product.food_safety.cross_contact_statement or ""

    base_sources = [text for text in (ingredient_text, allergen_statement) if text.strip()]
    allergy_sources = [
        *base_sources,
        *(text for text in (cross_contact_statement,) if text.strip()),
    ]
    lactose_free = _has_lactose_free_declaration(product)

    for category, raw_item in (
        *[("allergy", item) for item in profile.allergies if item and item.strip()],
        *[("restriction", item) for item in profile.restrictions if item and item.strip()],
    ):
        cleaned = _clean_profile_term(raw_item)
        if not cleaned:
            continue
        sources = allergy_sources if category == "allergy" else base_sources

        if cleaned == "lactose":
            if lactose_free:
                continue
            for source in sources:
                if (
                    find_ingredient_alias("lactose", source) is not None
                    or find_ingredient_alias("leite", source) is not None
                    or contains_term(source, "lactose")
                ):
                    return True
            continue

        for source in sources:
            alias_match = find_ingredient_alias(cleaned, source)
            if alias_match is not None:
                if category == "allergy" and alias_match.relation == "related":
                    continue
                if (
                    category == "allergy"
                    and alias_match.concept == "milk"
                    and normalize_text(alias_match.matched_term) == "lactose"
                    and cleaned != "lactose"
                    and alias_match.relation != "exact"
                ):
                    continue
                return True
            if contains_term(source, cleaned):
                return True

    return False


def _product_has_health_condition_conflict(product: Product, profile: UserProfile) -> bool:
    """Hard Filter determinístico de recomendações para condições de saúde declaradas."""
    conditions = extract_known_conditions(profile.health_conditions)
    if not conditions:
        return False

    ingredient_text = product.ingredient_text()
    allergen_statement = product.food_safety.allergen_statement or ""
    cross_contact_statement = product.food_safety.cross_contact_statement or ""
    per_100 = normalize_nutrition_per_100(product)

    if HealthConditionSlug.CELIAC_DISEASE in conditions:
        for text in (
            strip_negated_gluten_phrases(ingredient_text),
            strip_negated_gluten_phrases(allergen_statement),
            cross_contact_statement,
        ):
            if text.strip() and find_ingredient_alias("glúten", text) is not None:
                return True

    if HealthConditionSlug.DIABETES in conditions:
        sugars = per_100["sugars_g"]
        if sugars is not None and sugars >= high_sugar_threshold(product.nutrition):
            return True
        sugar_match = find_ingredient_alias("açúcar", ingredient_text)
        if sugar_match is not None and sugar_match.relation != "related":
            return True

    if HealthConditionSlug.HYPERTENSION in conditions:
        sodium = per_100["sodium_mg"]
        if sodium is not None and sodium >= high_sodium_threshold(product.nutrition):
            return True

    if HealthConditionSlug.KIDNEY_DISEASE in conditions:
        sodium = per_100["sodium_mg"]
        if sodium is not None and sodium >= high_sodium_threshold(product.nutrition):
            return True
        if find_matching_ingredient_term(ingredient_text, KIDNEY_ADDITIVE_TERMS) is not None:
            return True

    if HealthConditionSlug.HIGH_CHOLESTEROL in conditions:
        if (
            find_matching_ingredient_term(ingredient_text, HIGH_CHOLESTEROL_INGREDIENT_TERMS)
            is not None
        ):
            return True

    return False


def is_product_eligible_for_profile(
    product: Product,
    profile: UserProfile,
    *,
    avoided_product_ids: set[str] | None = None,
    excluded_product_ids: set[str] | None = None,
) -> bool:
    """Hard Filter determinístico de elegibilidade e segurança alimentar."""
    if not product.name or not product.name.strip():
        return False
    if not product.ingredient_text().strip():
        return False
    if product.food_safety.ingredients_status in {"incomplete", "unreadable"}:
        return False
    if product.nutrition.basis == NutritionBasis.UNKNOWN or not product.nutrition.has_any_value():
        return False
    if (
        product.nutrition.basis == NutritionBasis.PER_SERVING
        and not product.nutrition.serving_quantity
    ):
        return False
    if product.id and avoided_product_ids and product.id in avoided_product_ids:
        return False
    if product.id and excluded_product_ids and product.id in excluded_product_ids:
        return False
    if _product_has_safety_conflict(product, profile):
        return False
    if _product_has_health_condition_conflict(product, profile):
        return False
    return True


def normalize_nutrition_per_100(product: Product) -> dict[str, float | None]:
    """Normaliza nutrientes disponíveis para base equivalente a 100 g ou 100 ml."""
    nutrition = product.nutrition
    scale = 1.0
    if nutrition.basis == NutritionBasis.PER_SERVING:
        if not nutrition.serving_quantity or nutrition.serving_quantity <= 0:
            return {
                "calories_kcal": None,
                "sugars_g": None,
                "carbohydrates_g": None,
                "protein_g": None,
                "fiber_g": None,
                "sodium_mg": None,
            }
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


def _clamp01(value: float) -> float:
    return max(0.0, min(1.0, value))


def _is_sugar_free(product: Product, per_100: Mapping[str, float | None]) -> bool:
    sugars = per_100["sugars_g"]
    ingredients = product.ingredient_text()
    sugar_match = find_ingredient_alias("açúcar", ingredients)
    has_direct_sugar = sugar_match is not None and sugar_match.relation != "related"
    if sugars is not None:
        return sugars <= 0.5 and not has_direct_sugar
    return not has_direct_sugar and "sem acucar" in normalize_text(product.name or "")


def _is_lactose_free(product: Product) -> bool:
    if _has_lactose_free_declaration(product):
        return True
    combined = f"{product.ingredient_text()} {product.food_safety.allergen_statement or ''}"
    return (
        find_ingredient_alias("leite", combined) is None
        and find_ingredient_alias("lactose", combined) is None
    )


def _is_gluten_free(product: Product) -> bool:
    if _has_gluten_free_declaration(product):
        return True
    combined = f"{product.ingredient_text()} {product.food_safety.allergen_statement or ''}"
    return (
        find_ingredient_alias("glúten", combined) is None
        and find_ingredient_alias("trigo", combined) is None
    )


def _is_plant_based(product: Product) -> bool:
    combined = normalize_text(
        f"{product.ingredient_text()} {product.food_safety.allergen_statement or ''}"
    )
    return not any(contains_term(combined, term) for term in _ANIMAL_INGREDIENT_TERMS)


def build_product_vector(product: Product) -> list[float]:
    """Constrói vetor normalizado em [0, 1]^11 representando o perfil do produto."""
    per_100 = normalize_nutrition_per_100(product)

    kcal = per_100["calories_kcal"]
    sugars = per_100["sugars_g"]
    protein = per_100["protein_g"]
    fiber = per_100["fiber_g"]
    sodium = per_100["sodium_mg"]
    carbs = per_100["carbohydrates_g"]

    low_calorie = _clamp01(1.0 - (kcal / 450.0)) if kcal is not None else 0.5
    low_sugar = _clamp01(1.0 - (sugars / 25.0)) if sugars is not None else 0.5
    high_protein = _clamp01(protein / 20.0) if protein is not None else 0.0
    high_fiber = _clamp01(fiber / 8.0) if fiber is not None else 0.0
    low_sodium = _clamp01(1.0 - (sodium / 600.0)) if sodium is not None else 0.5
    moderate_carbs = _clamp01(1.0 - (carbs / 60.0)) if carbs is not None else 0.5

    sugar_free = 1.0 if _is_sugar_free(product, per_100) else 0.0
    lactose_free = 1.0 if _is_lactose_free(product) else 0.0
    gluten_free = 1.0 if _is_gluten_free(product) else 0.0
    plant_based = 1.0 if _is_plant_based(product) else 0.0

    raw_ingredients = product.ingredients_text or ", ".join(product.ingredients)
    ingredient_count = len([p for p in re.split(r"[,;]", raw_ingredients) if p.strip()])
    clean_ingredients = _clamp01(1.0 - max(0, ingredient_count - 5) / 20.0)

    return [
        low_calorie,
        low_sugar,
        high_protein,
        high_fiber,
        low_sodium,
        moderate_carbs,
        sugar_free,
        lactose_free,
        gluten_free,
        plant_based,
        clean_ingredients,
    ]


def build_user_vector(profile: UserProfile) -> list[float]:
    """Constrói vetor-alvo em [0, 1]^11 a partir de objetivo, preferências e restrições."""
    goal = normalize_text(str(profile.goal or ""))
    if goal in {DietaryGoal.MUSCLE_GAIN.value, "ganho de massa", "ganho de massa muscular", "hipertrofia"}:
        weights = {
            "low_calorie": 0.30,
            "low_sugar": 0.65,
            "high_protein": 1.00,
            "high_fiber": 0.55,
            "low_sodium": 0.45,
            "moderate_carbs": 0.35,
            "sugar_free": 0.25,
            "lactose_free": 0.0,
            "gluten_free": 0.0,
            "plant_based": 0.0,
            "clean_ingredients": 0.45,
        }
    else:
        # weight_loss ou objetivo não especificado: prioriza menor densidade calórica e açúcares.
        weights = {
            "low_calorie": 0.95,
            "low_sugar": 0.90,
            "high_protein": 0.75,
            "high_fiber": 0.85,
            "low_sodium": 0.50,
            "moderate_carbs": 0.65,
            "sugar_free": 0.50,
            "lactose_free": 0.0,
            "gluten_free": 0.0,
            "plant_based": 0.0,
            "clean_ingredients": 0.45,
        }

    declared_signals = [
        normalize_text(item)
        for item in (
            *profile.preferences,
            *profile.restrictions,
            *profile.allergies,
            *profile.health_conditions,
        )
        if item and item.strip()
    ]
    for signal in declared_signals:
        if any(token in signal for token in ("acucar", "sugar", "zero acucar", "sem acucar")):
            weights["sugar_free"] = 1.0
            weights["low_sugar"] = 1.0
        if any(token in signal for token in ("sodio", "sal", "sodium")):
            weights["low_sodium"] = 1.0
        if any(token in signal for token in ("lactose", "leite", "aplv", "milk")):
            weights["lactose_free"] = 1.0
        if any(token in signal for token in ("gluten", "trigo", "celiac")):
            weights["gluten_free"] = 1.0
        if any(token in signal for token in ("proteina", "proteico", "protein", "whey")):
            weights["high_protein"] = 1.0
        if any(token in signal for token in ("fibra", "integral", "fiber")):
            weights["high_fiber"] = 1.0
        if any(token in signal for token in ("vegano", "vegetariano", "plant", "vegetal")):
            weights["plant_based"] = 1.0
        if any(token in signal for token in ("low carb", "pouco carboidrato", "carboidrato")):
            weights["moderate_carbs"] = 1.0

    known_conditions = extract_known_conditions(profile.health_conditions)
    if HealthConditionSlug.DIABETES in known_conditions:
        weights["sugar_free"] = 1.0
        weights["low_sugar"] = 1.0
        weights["moderate_carbs"] = 1.0
        weights["high_fiber"] = max(weights["high_fiber"], 0.90)
    if HealthConditionSlug.HYPERTENSION in known_conditions:
        weights["low_sodium"] = 1.0
        weights["clean_ingredients"] = max(weights["clean_ingredients"], 0.80)
    if HealthConditionSlug.HIGH_CHOLESTEROL in known_conditions:
        weights["high_fiber"] = 1.0
        weights["clean_ingredients"] = max(weights["clean_ingredients"], 0.85)
        weights["low_calorie"] = max(weights["low_calorie"], 0.80)
    if HealthConditionSlug.KIDNEY_DISEASE in known_conditions:
        weights["low_sodium"] = 1.0
        weights["clean_ingredients"] = max(weights["clean_ingredients"], 0.85)
        weights["high_protein"] = min(weights["high_protein"], 0.35)
    if HealthConditionSlug.CELIAC_DISEASE in known_conditions:
        weights["gluten_free"] = 1.0

    return [weights[name] for name in FEATURE_NAMES]


def cosine_similarity(vec_a: Sequence[float], vec_b: Sequence[float]) -> float:
    """Calcula similaridade por cossenos em [0.0, 1.0] entre dois vetores."""
    if len(vec_a) != len(vec_b) or not vec_a:
        raise ValueError("Vectors must be non-empty and have the same dimension")
    dot = sum(a * b for a, b in zip(vec_a, vec_b))
    norm_a = math.sqrt(sum(a * a for a in vec_a))
    norm_b = math.sqrt(sum(b * b for b in vec_b))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return _clamp01(dot / (norm_a * norm_b))


def extract_product_tags(
    product: Product,
    profile: UserProfile,
    *,
    max_tags: int = 3,
) -> list[str]:
    """Gera badges curtos coerentes com o vetor do produto, priorizando o perfil."""
    per_100 = normalize_nutrition_per_100(product)
    candidates: list[tuple[int, str]] = []
    profile_text = normalize_text(
        " ".join(
            (
                *profile.preferences,
                *profile.restrictions,
                *profile.allergies,
                *profile.health_conditions,
            )
        )
    )
    known_conditions = extract_known_conditions(profile.health_conditions)
    goal = normalize_text(str(profile.goal or ""))

    if _is_lactose_free(product):
        priority = 10 if any(t in profile_text for t in ("lactose", "leite")) else 4
        candidates.append((priority, "Sem lactose"))

    if _is_sugar_free(product, per_100):
        priority = (
            10
            if (
                HealthConditionSlug.DIABETES in known_conditions
                or "acucar" in profile_text
                or goal == "weight_loss"
            )
            else 5
        )
        candidates.append((priority, "Sem açúcar"))
    elif per_100["sugars_g"] is not None and per_100["sugars_g"] <= 5.0:
        priority = (
            9
            if HealthConditionSlug.DIABETES in known_conditions
            else (8 if "acucar" in profile_text or goal == "weight_loss" else 4)
        )
        candidates.append((priority, "Pouco açúcar"))

    if per_100["sodium_mg"] is not None and per_100["sodium_mg"] <= 120.0:
        priority = (
            10
            if (
                HealthConditionSlug.HYPERTENSION in known_conditions
                or HealthConditionSlug.KIDNEY_DISEASE in known_conditions
            )
            else (9 if any(t in profile_text for t in ("sodio", "sal")) else 3)
        )
        candidates.append((priority, "Baixo sódio"))

    if _is_gluten_free(product):
        priority = (
            10
            if (
                HealthConditionSlug.CELIAC_DISEASE in known_conditions
                or any(t in profile_text for t in ("gluten", "trigo"))
            )
            else 3
        )
        candidates.append((priority, "Sem glúten"))

    if per_100["protein_g"] is not None and per_100["protein_g"] >= 10.0:
        priority = (
            2
            if HealthConditionSlug.KIDNEY_DISEASE in known_conditions
            else (10 if goal == "muscle_gain" or "protein" in profile_text else 4)
        )
        candidates.append((priority, "Alto teor proteico"))

    if per_100["fiber_g"] is not None and per_100["fiber_g"] >= 5.0:
        priority = (
            10
            if HealthConditionSlug.HIGH_CHOLESTEROL in known_conditions
            else (
                9
                if HealthConditionSlug.DIABETES in known_conditions
                else (8 if goal == "weight_loss" or "fibra" in profile_text else 3)
            )
        )
        candidates.append((priority, "Rico em fibras"))

    candidates.sort(key=lambda item: -item[0])
    return [label for _, label in candidates[:max_tags]]


def _build_match_reasons(
    product: Product,
    profile: UserProfile,
    tags: list[str],
    stats: ProductRatingStats,
) -> list[str]:
    reasons: list[str] = []
    goal = normalize_text(str(profile.goal or ""))
    per_100 = normalize_nutrition_per_100(product)
    known_conditions = extract_known_conditions(profile.health_conditions)

    if goal == "muscle_gain" and per_100["protein_g"] is not None and per_100["protein_g"] >= 8.0:
        reasons.append("Bom aporte proteico alinhado ao objetivo de ganho de massa.")
    elif goal == "weight_loss" and per_100["calories_kcal"] is not None and per_100["calories_kcal"] <= 180.0:
        reasons.append("Baixa densidade calórica compatível com o objetivo de perda de peso.")

    if HealthConditionSlug.DIABETES in known_conditions and (
        _is_sugar_free(product, per_100)
        or (per_100["sugars_g"] is not None and per_100["sugars_g"] <= 5.0)
    ):
        reasons.append(
            "Baixo teor de açúcares e sem açúcar adicionado declarado, alinhado ao cuidado para diabetes."
        )
    if (
        HealthConditionSlug.HYPERTENSION in known_conditions
        and per_100["sodium_mg"] is not None
        and per_100["sodium_mg"] <= 120.0
    ):
        reasons.append("Baixo teor de sódio, alinhado ao cuidado declarado para hipertensão.")
    if HealthConditionSlug.CELIAC_DISEASE in known_conditions and _is_gluten_free(product):
        reasons.append("Livre de glúten na composição declarada, alinhado à doença celíaca.")
    if (
        HealthConditionSlug.HIGH_CHOLESTEROL in known_conditions
        and per_100["fiber_g"] is not None
        and per_100["fiber_g"] >= 5.0
    ):
        reasons.append(
            "Bom teor de fibras e sem gorduras hidrogenadas declaradas, alinhado ao cuidado com colesterol alto."
        )
    if (
        HealthConditionSlug.KIDNEY_DISEASE in known_conditions
        and per_100["sodium_mg"] is not None
        and per_100["sodium_mg"] <= 120.0
    ):
        reasons.append(
            "Baixo teor de sódio e sem aditivos fosfatados declarados, alinhado ao cuidado para doença renal."
        )

    if tags:
        reasons.append(f"Atributos compatíveis com seu perfil: {', '.join(tags)}.")
    if stats.evaluations_count > 0 and stats.recommendation_percentage is not None:
        reasons.append(
            f"{stats.recommendation_percentage}% recomendam em {stats.evaluations_count} avaliações."
        )
    if not reasons:
        reasons.append("Compatível com o seu perfil nutricional e livre de conflitos declarados.")
    return reasons


def rank_recommendations(
    profile: UserProfile,
    candidates: Sequence[Product],
    *,
    ratings_by_product_id: Mapping[str, ProductRatingStats] | None = None,
    avoided_product_ids: set[str] | None = None,
    excluded_product_ids: set[str] | None = None,
    category: str | None = None,
) -> list[RankedRecommendation]:
    """Aplica Hard Filter, calcula cosseno + sinal comunitário e ordena os candidatos."""
    selected_category = (
        normalize_category_slug(category) if category and category.strip() else "todos"
    )
    user_vector = build_user_vector(profile)
    ratings_map = ratings_by_product_id or {}

    ranked: list[RankedRecommendation] = []
    for product in candidates:
        product_category = normalize_category_slug(product.category)
        if selected_category != "todos" and product_category != selected_category:
            continue
        if not is_product_eligible_for_profile(
            product,
            profile,
            avoided_product_ids=avoided_product_ids,
            excluded_product_ids=excluded_product_ids,
        ):
            continue

        product_vector = build_product_vector(product)
        similarity = cosine_similarity(user_vector, product_vector)
        stats = ratings_map.get(product.id or "", ProductRatingStats())
        community_score = stats.bayesian_community_score()
        if community_score is not None:
            final_score = COSINE_WEIGHT * similarity + COMMUNITY_WEIGHT * community_score
        else:
            final_score = similarity

        tags = extract_product_tags(product, profile)
        reasons = _build_match_reasons(product, profile, tags, stats)

        ranked.append(
            RankedRecommendation(
                product=product,
                category=product_category,
                category_label=category_label_for(product_category),
                similarity_score=round(similarity, 4),
                compatibility_percentage=round(similarity * 100),
                recommendation_percentage=stats.recommendation_percentage,
                average_rating=(
                    round(stats.average_rating, 2) if stats.average_rating is not None else None
                ),
                evaluations_count=stats.evaluations_count,
                final_score=round(final_score, 4),
                tags=tags,
                match_reasons=reasons,
            )
        )

    ranked.sort(
        key=lambda item: (
            -item.final_score,
            -item.similarity_score,
            -item.evaluations_count,
            normalize_text(item.product.name or ""),
        )
    )
    return ranked
