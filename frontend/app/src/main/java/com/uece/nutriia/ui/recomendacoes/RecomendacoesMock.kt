package com.uece.nutriia.ui.recomendacoes

data class ProdutoRecomendado(
    val nome: String,
    val marca: String,
    val categoria: String,
    val percentual: Int,
    val avaliacoes: Int,
    val combinaCom: List<String>
)

/** Dados de exemplo*/
object RecomendacoesMock {

    val categorias = listOf("Laticínios", "Snacks", "Bebidas", "Pães e massas")

    val produtos = listOf(
        ProdutoRecomendado(
            "Iogurte natural zero lactose", "Marca exemplo", "Laticínios",
            92, 48, listOf("Sem lactose", "Pouco açúcar", "Baixo sódio")
        ),
        ProdutoRecomendado(
            "Barra de cereal sem açúcar", "Marca exemplo", "Snacks",
            88, 31, listOf("Sem açúcar", "Sem glúten")
        ),
        ProdutoRecomendado(
            "Bebida vegetal de aveia", "Marca exemplo", "Bebidas",
            85, 27, listOf("Sem lactose", "Sem açúcar")
        ),
        ProdutoRecomendado(
            "Queijo minas sem lactose", "Marca exemplo", "Laticínios",
            84, 22, listOf("Sem lactose")
        ),
        ProdutoRecomendado(
            "Castanhas assadas sem sal", "Marca exemplo", "Snacks",
            82, 19, listOf("Baixo sódio", "Sem açúcar")
        )
    )
}