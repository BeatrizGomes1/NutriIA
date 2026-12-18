from app.gemini.prompts import PRODUCT_ANALYSIS_PROMPT
from app.utils.ingredient_aliases import find_ingredient_alias


def test_alias_helper_matches_english_milk_and_sugar_terms_on_portuguese_profile():
    ingredients = "Sugar, skimmed milk powder, hazelnuts"

    milk_match = find_ingredient_alias("leite", ingredients)
    sugar_match = find_ingredient_alias("açúcar", ingredients)

    assert milk_match is not None
    assert milk_match.source_excerpt == "skimmed milk powder"
    assert sugar_match is not None
    assert sugar_match.source_excerpt == "Sugar"


def test_maltodextrin_is_flagged_as_related_not_equivalent_to_sugar():
    match = find_ingredient_alias("açúcar", "Maltodextrin, salt")

    assert match is not None
    assert match.relation == "related"
    assert match.source_excerpt == "Maltodextrin"


def test_product_prompt_requests_aliases_and_literal_evidence():
    assert "traduções, sinônimos" in PRODUCT_ANALYSIS_PROMPT
    assert "maltodextrina" in PRODUCT_ANALYSIS_PROMPT
    assert "copiar literalmente" in PRODUCT_ANALYSIS_PROMPT


def test_gluten_alias_matches_wheat_and_barley_but_not_plain_oats():
    wheat_match = find_ingredient_alias("glúten", "Água, farinha de trigo enriquecida, sal")
    barley_match = find_ingredient_alias("glúten", "Água, extrato de malte de cevada")
    oats_match = find_ingredient_alias("glúten", "Aveia em flocos, água")

    assert wheat_match is not None
    assert wheat_match.concept == "gluten"
    assert wheat_match.source_excerpt == "farinha de trigo enriquecida"
    assert barley_match is not None
    assert barley_match.concept == "gluten"
    assert oats_match is None
