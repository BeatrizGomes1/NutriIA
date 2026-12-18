import pytest

from app.models.nutrition import FoodSafetyData, NutritionBasis, NutritionFacts, Product
from app.models.user import DietaryGoal, UserProfile
from app.services.recommendation_engine import (
    ProductRatingStats,
    build_product_vector,
    build_user_vector,
    cosine_similarity,
    extract_product_tags,
    is_product_eligible_for_profile,
    normalize_nutrition_per_100,
    rank_recommendations,
)


def _product(
    *,
    pid: str = "prod-1",
    name: str = "Produto",
    brand: str = "Marca",
    category: str = "snacks",
    ingredients_text: str = "aveia, água",
    nutrition: dict | None = None,
    food_safety: dict | None = None,
) -> Product:
    return Product(
        id=pid,
        name=name,
        brand=brand,
        category=category,
        ingredients_text=ingredients_text,
        nutrition=NutritionFacts.model_validate(
            nutrition
            or {
                "basis": "per_100g",
                "calories_kcal": 120.0,
                "sugars_g": 0.0,
                "carbohydrates_g": 15.0,
                "protein_g": 12.0,
                "fiber_g": 6.0,
                "sodium_mg": 40.0,
            }
        ),
        food_safety=FoodSafetyData.model_validate(food_safety or {"ingredients_status": "complete"}),
    )


def test_cosine_similarity_handles_identical_orthogonal_and_zero_vectors():
    assert cosine_similarity([1.0, 0.5, 0.2], [1.0, 0.5, 0.2]) == pytest.approx(1.0)
    assert cosine_similarity([1.0, 0.0], [0.0, 1.0]) == pytest.approx(0.0)
    assert cosine_similarity([0.0, 0.0], [1.0, 1.0]) == 0.0

    with pytest.raises(ValueError):
        cosine_similarity([1.0], [1.0, 2.0])


def test_normalize_nutrition_per_100_scales_per_serving_values():
    product = _product(
        nutrition={
            "basis": "per_serving",
            "serving_quantity": 25.0,
            "serving_unit": "g",
            "calories_kcal": 50.0,
            "protein_g": 5.0,
            "sodium_mg": 30.0,
        }
    )

    per_100 = normalize_nutrition_per_100(product)
    assert per_100["calories_kcal"] == pytest.approx(200.0)
    assert per_100["protein_g"] == pytest.approx(20.0)
    assert per_100["sodium_mg"] == pytest.approx(120.0)


def test_hard_filter_excludes_allergies_cross_contact_restrictions_and_incomplete_data():
    milk_product = _product(
        pid="p-milk",
        name="Iogurte Tradicional",
        ingredients_text="Leite integral, fermento lácteo",
        food_safety={"ingredients_status": "complete", "allergen_statement": "Contém leite."},
    )
    cross_contact_product = _product(
        pid="p-cross",
        name="Biscoito de Arroz",
        ingredients_text="Arroz integral",
        food_safety={
            "ingredients_status": "complete",
            "cross_contact_statement": "Pode conter leite.",
        },
    )
    incomplete_product = _product(
        pid="p-inc",
        name="Snack Incompleto",
        ingredients_text="aveia",
        food_safety={"ingredients_status": "incomplete"},
    )
    unknown_basis_product = _product(
        pid="p-unk",
        name="Snack Sem Base",
        ingredients_text="aveia",
        nutrition={"basis": NutritionBasis.UNKNOWN, "calories_kcal": 100.0},
    )
    sugar_product = _product(
        pid="p-sugar",
        name="Refrigerante",
        ingredients_text="Água gaseificada, açúcar",
    )

    milk_allergy_profile = UserProfile(goal=DietaryGoal.WEIGHT_LOSS, allergies=["leite"])
    assert not is_product_eligible_for_profile(milk_product, milk_allergy_profile)
    assert not is_product_eligible_for_profile(cross_contact_product, milk_allergy_profile)
    assert not is_product_eligible_for_profile(incomplete_product, milk_allergy_profile)
    assert not is_product_eligible_for_profile(unknown_basis_product, milk_allergy_profile)
    assert not is_product_eligible_for_profile(
        sugar_product,
        milk_allergy_profile,
        avoided_product_ids={"p-sugar"},
    )

    sugar_restriction_profile = UserProfile(
        goal=DietaryGoal.WEIGHT_LOSS,
        restrictions=["sem açúcar"],
    )
    assert not is_product_eligible_for_profile(sugar_product, sugar_restriction_profile)


def test_lactose_intolerance_allows_zero_lactose_dairy_while_milk_allergy_blocks_it():
    zero_lactose_yogurt = _product(
        pid="p-zl",
        name="Iogurte natural zero lactose",
        category="laticinios",
        ingredients_text="Leite desnatado, enzima lactase, fermento lácteo",
        food_safety={"ingredients_status": "complete", "allergen_statement": "Contém leite."},
    )

    lactose_profile = UserProfile(goal=DietaryGoal.WEIGHT_LOSS, restrictions=["lactose"])
    milk_allergy_profile = UserProfile(goal=DietaryGoal.WEIGHT_LOSS, allergies=["leite"])

    assert is_product_eligible_for_profile(zero_lactose_yogurt, lactose_profile)
    assert not is_product_eligible_for_profile(zero_lactose_yogurt, milk_allergy_profile)


def test_cosine_ranking_differentiates_muscle_gain_and_weight_loss_profiles():
    high_protein = _product(
        pid="p-protein",
        name="Barra Proteica",
        ingredients_text="Proteína de ervilha, cacau, fibra de tapioca",
        nutrition={
            "basis": "per_100g",
            "calories_kcal": 340.0,
            "sugars_g": 0.5,
            "carbohydrates_g": 24.0,
            "protein_g": 32.0,
            "fiber_g": 8.0,
            "sodium_mg": 110.0,
        },
    )
    low_cal_drink = _product(
        pid="p-tea",
        name="Chá Verde Zero",
        category="bebidas",
        ingredients_text="Água, extrato de chá verde, limão",
        nutrition={
            "basis": "per_100ml",
            "calories_kcal": 0.0,
            "sugars_g": 0.0,
            "carbohydrates_g": 0.0,
            "protein_g": 0.0,
            "fiber_g": 0.0,
            "sodium_mg": 10.0,
        },
    )

    muscle_profile = UserProfile(
        goal=DietaryGoal.MUSCLE_GAIN,
        preferences=["rico em proteínas"],
    )
    muscle_ranked = rank_recommendations(muscle_profile, [low_cal_drink, high_protein])
    assert [item.product.id for item in muscle_ranked] == ["p-protein", "p-tea"]
    assert muscle_ranked[0].similarity_score > muscle_ranked[1].similarity_score

    weight_loss_profile = UserProfile(
        goal=DietaryGoal.WEIGHT_LOSS,
        preferences=["sem açúcar", "baixo sódio"],
    )
    assert len(build_user_vector(weight_loss_profile)) == len(build_product_vector(high_protein))
    weight_loss_ranked = rank_recommendations(weight_loss_profile, [high_protein, low_cal_drink])
    assert len(weight_loss_ranked) == 2


def test_hybrid_score_combines_cosine_and_bayesian_community_ratings_and_category_filter():
    prod_a = _product(pid="p-a", name="Iogurte Zero", category="laticinios")
    prod_b = _product(pid="p-b", name="Iogurte Natural", category="laticinios")
    prod_c = _product(pid="p-c", name="Snack Aveia", category="snacks")

    profile = UserProfile(goal=DietaryGoal.WEIGHT_LOSS, preferences=["sem açúcar"])
    ratings = {
        "p-a": ProductRatingStats(
            evaluations_count=40,
            average_rating=4.8,
            positive_recommends=38,
            total_recommends=40,
        ),
        "p-b": ProductRatingStats(
            evaluations_count=40,
            average_rating=2.1,
            positive_recommends=10,
            total_recommends=40,
        ),
    }

    ranked = rank_recommendations(
        profile,
        [prod_b, prod_c, prod_a],
        ratings_by_product_id=ratings,
        category="laticinios",
    )
    assert [item.product.id for item in ranked] == ["p-a", "p-b"]
    assert ranked[0].recommendation_percentage == 95
    assert ranked[0].evaluations_count == 40
    assert ranked[0].final_score > ranked[1].final_score


def test_extract_product_tags_prioritizes_profile_matches_and_limits_to_three():
    product = _product(
        name="Bebida vegetal de aveia",
        category="bebidas",
        ingredients_text="Água, aveia sem glúten, cálcio",
        food_safety={"ingredients_status": "complete", "allergen_statement": "Não contém glúten."},
        nutrition={
            "basis": "per_100ml",
            "calories_kcal": 38.0,
            "sugars_g": 0.0,
            "carbohydrates_g": 6.0,
            "protein_g": 12.0,
            "fiber_g": 6.0,
            "sodium_mg": 40.0,
        },
    )
    profile = UserProfile(
        goal=DietaryGoal.WEIGHT_LOSS,
        preferences=["sem lactose", "sem açúcar", "baixo sódio"],
    )

    tags = extract_product_tags(product, profile, max_tags=3)
    assert len(tags) == 3
    assert set(tags) == {"Sem lactose", "Sem açúcar", "Baixo sódio"}


def test_health_conditions_hard_filter_excludes_incompatible_products():
    wheat_bread = _product(
        pid="p-wheat",
        name="Pão Tradicional",
        category="paes_e_massas",
        ingredients_text="farinha de trigo, água, fermento",
    )
    gf_rice_cake = _product(
        pid="p-gf",
        name="Biscoito de Arroz",
        category="snacks",
        ingredients_text="arroz integral, sal",
        food_safety={"ingredients_status": "complete", "allergen_statement": "NÃO CONTÉM GLÚTEN."},
    )
    sugary_snack = _product(
        pid="p-sugar",
        name="Bolo Doce",
        ingredients_text="farinha de arroz, açúcar",
        nutrition={
            "basis": "per_100g",
            "calories_kcal": 290.0,
            "sugars_g": 22.0,
            "carbohydrates_g": 50.0,
            "protein_g": 4.0,
            "fiber_g": 1.0,
            "sodium_mg": 80.0,
        },
    )
    salty_snack = _product(
        pid="p-salty",
        name="Salgadinho",
        ingredients_text="farinha de milho, sal",
        nutrition={
            "basis": "per_100g",
            "calories_kcal": 400.0,
            "sugars_g": 1.0,
            "carbohydrates_g": 60.0,
            "protein_g": 6.0,
            "fiber_g": 2.0,
            "sodium_mg": 850.0,
        },
    )
    trans_fat_snack = _product(
        pid="p-trans",
        name="Biscoito Industrializado",
        ingredients_text="farinha de arroz, gordura vegetal hidrogenada",
    )
    phosphate_drink = _product(
        pid="p-phosph",
        name="Refrigerante Zero",
        category="bebidas",
        ingredients_text="água gaseificada, ácido fosfórico, aroma",
        nutrition={
            "basis": "per_100ml",
            "calories_kcal": 0.0,
            "sugars_g": 0.0,
            "carbohydrates_g": 0.0,
            "protein_g": 0.0,
            "fiber_g": 0.0,
            "sodium_mg": 15.0,
        },
    )

    assert not is_product_eligible_for_profile(
        wheat_bread, UserProfile(health_conditions=["Doença celíaca"])
    )
    assert is_product_eligible_for_profile(
        gf_rice_cake, UserProfile(health_conditions=["Doença celíaca"])
    )
    assert not is_product_eligible_for_profile(
        sugary_snack, UserProfile(health_conditions=["Diabetes"])
    )
    assert not is_product_eligible_for_profile(
        salty_snack, UserProfile(health_conditions=["Hipertensão"])
    )
    assert not is_product_eligible_for_profile(
        trans_fat_snack, UserProfile(health_conditions=["Colesterol alto"])
    )
    assert not is_product_eligible_for_profile(
        phosphate_drink, UserProfile(health_conditions=["Doença renal"])
    )
    assert not is_product_eligible_for_profile(
        salty_snack, UserProfile(health_conditions=["Doença renal"])
    )


def test_health_conditions_shape_user_vector_ranking_tags_and_reasons():
    low_sodium_high_fiber = _product(
        pid="p-ideal",
        name="Aveia com Chia",
        ingredients_text="aveia, chia, água",
        food_safety={"ingredients_status": "complete", "allergen_statement": "NÃO CONTÉM GLÚTEN."},
        nutrition={
            "basis": "per_100g",
            "calories_kcal": 110.0,
            "sugars_g": 0.0,
            "carbohydrates_g": 12.0,
            "protein_g": 6.0,
            "fiber_g": 8.0,
            "sodium_mg": 25.0,
        },
    )
    moderate_sodium_low_fiber = _product(
        pid="p-moderate",
        name="Biscoito Simples",
        ingredients_text="farinha de arroz, óleo de girassol, sal",
        nutrition={
            "basis": "per_100g",
            "calories_kcal": 360.0,
            "sugars_g": 4.0,
            "carbohydrates_g": 55.0,
            "protein_g": 18.0,
            "fiber_g": 0.5,
            "sodium_mg": 500.0,
        },
    )

    profile = UserProfile(
        goal=DietaryGoal.MUSCLE_GAIN,
        health_conditions=["Diabetes", "Hipertensão", "Doença renal"],
    )
    ranked = rank_recommendations(profile, [moderate_sodium_low_fiber, low_sodium_high_fiber])

    assert [item.product.id for item in ranked] == ["p-ideal", "p-moderate"]
    assert "Baixo sódio" in ranked[0].tags
    assert "Sem açúcar" in ranked[0].tags
    assert any("diabetes" in r.lower() for r in ranked[0].match_reasons)
    assert any("hipertensão" in r.lower() for r in ranked[0].match_reasons)
    assert any("doença renal" in r.lower() for r in ranked[0].match_reasons)
