package com.uece.nutriia.data.repository

import com.google.gson.Gson
import com.uece.nutriia.data.model.AvaliacaoProdutoRequest
import com.uece.nutriia.data.model.AvaliacaoProdutoResponse
import com.uece.nutriia.data.model.PerfilResponse
import com.uece.nutriia.data.remote.ApiResult
import com.uece.nutriia.data.remote.NutriIaApi
import kotlinx.coroutines.runBlocking
import okhttp3.ResponseBody.Companion.toResponseBody
import org.junit.Assert.*
import org.junit.Test
import retrofit2.Response
import java.lang.reflect.Proxy

class IntegracaoAvaliacaoCondicoesTest {
    private fun api(handler: (String, Array<out Any?>) -> Any?): NutriIaApi =
        Proxy.newProxyInstance(NutriIaApi::class.java.classLoader, arrayOf(NutriIaApi::class.java)) {
            _, method, args -> handler(method.name, args ?: emptyArray())
        } as NutriIaApi

    @Test fun avaliacaoVaiParaOProdutoDoUsuarioLogado() = runBlocking {
        var enviado: AvaliacaoProdutoRequest? = null
        val service = api { name, args ->
            assertEquals("avaliarProduto", name)
            assertEquals("user-1", args[0])
            assertEquals("product-9", args[1])
            enviado = args[2] as AvaliacaoProdutoRequest
            Response.success(AvaliacaoProdutoResponse("product-9", "user-1", 4, true, 4.0, 100.0, 1))
        }
        val resultado = AnaliseRepository(service) { "user-1" }.avaliarProduto("product-9", 4, true)
        assertTrue(resultado is ApiResult.Sucesso)
        assertEquals(AvaliacaoProdutoRequest(4, true), enviado)
    }

    @Test fun recomendaSemRespostaNaoEEnviado() {
        assertEquals("""{"rating":3}""", Gson().toJson(AvaliacaoProdutoRequest(3, null)))
    }

    @Test fun produtoInexistenteMostraMensagemClara() = runBlocking {
        val service = api { _, _ -> Response.error<Any>(404, "{}".toResponseBody()) }
        val resultado = AnaliseRepository(service) { "user-1" }.avaliarProduto("x", 5, null)
        assertEquals("Não encontramos este produto para avaliar.", (resultado as ApiResult.Erro).mensagem)
    }

    @Test fun semSessaoNaoChamaAApi() = runBlocking {
        val service = api { _, _ -> error("não deveria chamar a API") }
        val resultado = AnaliseRepository(service) { null }.avaliarProduto("x", 5, null)
        assertTrue((resultado as ApiResult.Erro).sessaoExpirada)
    }

    @Test fun condicoesDeSaudeVaoEVoltamNoPerfil() {
        val json = """{"id":"1","name_or_nickname":"Ana","email":"a@b.com","age_range":null,
            "objective":"weight_loss","declared_allergies":[],"avoided_ingredients":[],
            "food_preferences":[],"health_conditions":["Diabetes","gastrite"],"onboarding_completed":true}"""
        val perfil = Gson().fromJson(json, PerfilResponse::class.java)
        assertEquals(listOf("Diabetes", "gastrite"), perfil.condicoes)
        val corpo = Gson().toJson(perfil.paraRequest())
        assertTrue(corpo.contains(""""health_conditions":["Diabetes","gastrite"]"""))
    }

    @Test fun perfilSemCampoDeCondicoesNaoQuebra() {
        val json = """{"id":"1","name_or_nickname":"Ana","email":"a@b.com","age_range":null,
            "objective":"weight_loss","declared_allergies":[],"avoided_ingredients":[],
            "food_preferences":[],"onboarding_completed":true}"""
        val perfil = Gson().fromJson(json, PerfilResponse::class.java)
        assertEquals(emptyList<String>(), perfil.paraRequest().condicoes)
    }
}
