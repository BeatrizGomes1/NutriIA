package com.uece.nutriia.data.model

import com.google.gson.annotations.SerializedName

data class RecomendacoesResponse(
    @SerializedName("categories") val categorias: List<CategoriaRecomendacaoDto> = emptyList(),
    @SerializedName("selected_category") val categoriaSelecionada: String? = null,
    @SerializedName("items") val itens: List<ProdutoRecomendadoDto> = emptyList(),
    @SerializedName("total") val total: Int = 0
)

data class CategoriaRecomendacaoDto(
    val slug: String,
    val label: String
)

data class ProdutoRecomendadoDto(
    @SerializedName("product_id") val productId: String,
    val ean: String? = null,
    @SerializedName("name") val nome: String,
    @SerializedName("brand") val marca: String? = null,
    @SerializedName("category") val categoria: String? = null,
    @SerializedName("category_label") val categoriaLabel: String? = null,
    @SerializedName("similarity_score") val similarityScore: Double = 0.0,
    @SerializedName("compatibility_percentage") val compatibilityPercentage: Double = 0.0,
    @SerializedName("recommendation_percentage") val recommendationPercentage: Double = 0.0,
    @SerializedName("average_rating") val averageRating: Double = 0.0,
    @SerializedName("evaluations_count") val evaluationsCount: Int = 0,
    @SerializedName("final_score") val finalScore: Double = 0.0,
    val tags: List<String> = emptyList(),
    @SerializedName("match_reasons") val matchReasons: List<String> = emptyList(),
    val disclaimer: String? = null
)

/** "recommends" é opcional no pop-up; o Gson omite o campo quando é nulo. */
data class AvaliacaoProdutoRequest(
    val rating: Int,
    val recommends: Boolean? = null
)

data class AvaliacaoProdutoResponse(
    @SerializedName("product_id") val productId: String,
    @SerializedName("user_id") val userId: String,
    val rating: Int,
    val recommends: Boolean?,
    @SerializedName("average_rating") val averageRating: Double,
    @SerializedName("recommendation_percentage") val recommendationPercentage: Double?,
    @SerializedName("evaluations_count") val evaluationsCount: Int
)