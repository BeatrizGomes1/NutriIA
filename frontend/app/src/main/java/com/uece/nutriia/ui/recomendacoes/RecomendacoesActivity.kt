package com.uece.nutriia.ui.recomendacoes

import android.content.Context
import android.content.Intent
import android.os.Bundle
import android.view.View
import android.widget.Toast
import androidx.activity.enableEdgeToEdge
import androidx.appcompat.app.AppCompatActivity
import androidx.core.content.ContextCompat
import androidx.lifecycle.lifecycleScope
import com.google.android.material.chip.Chip
import com.uece.nutriia.R
import com.uece.nutriia.data.local.SessionManager
import com.uece.nutriia.data.model.CategoriaRecomendacaoDto
import com.uece.nutriia.data.model.ProdutoRecomendadoDto
import com.uece.nutriia.data.remote.ApiResult
import com.uece.nutriia.data.remote.RetrofitClient
import com.uece.nutriia.data.remote.chamarApi
import com.uece.nutriia.databinding.ActivityRecomendacoesBinding
import com.uece.nutriia.databinding.ItemRecomendacaoBinding
import com.uece.nutriia.ui.common.BottomNavigationBinder
import com.uece.nutriia.ui.common.BottomTab
import com.uece.nutriia.ui.common.ScreenInsets
import com.uece.nutriia.ui.common.adicionarChip
import com.uece.nutriia.ui.common.exigirSessao
import com.uece.nutriia.ui.login.LoginActivity
import kotlinx.coroutines.launch
import kotlin.math.roundToInt

class RecomendacoesActivity : AppCompatActivity() {

    private lateinit var binding: ActivityRecomendacoesBinding
    private var filtrosMontados = false
    private var categoriaAtual: String? = null

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        if (!exigirSessao()) return
        enableEdgeToEdge()
        binding = ActivityRecomendacoesBinding.inflate(layoutInflater)
        setContentView(binding.root)

        ScreenInsets.apply(binding.root, binding.bottomNav.root)
        BottomNavigationBinder.bind(this, binding.bottomNav, BottomTab.PARA_VOCE)
    }

    override fun onResume() {
        super.onResume()
        carregarRecomendacoes(categoriaSlug = categoriaAtual)
    }

    private fun carregarRecomendacoes(categoriaSlug: String?) {
        val userId = SessionManager.userId ?: return

        lifecycleScope.launch {
            val resultado = chamarApi {
                RetrofitClient.api.recomendacoes(
                    userId = userId,
                    categoria = categoriaSlug
                )
            }

            when (resultado) {
                is ApiResult.Sucesso -> {
                    val dados = resultado.dados
                    if (!filtrosMontados) {
                        montarFiltros(dados.categorias)
                        filtrosMontados = true
                    }
                    mostrarLista(dados.itens)
                }

                is ApiResult.Erro -> {
                    if (resultado.sessaoExpirada) {
                        SessionManager.encerrar()
                        startActivity(Intent(this@RecomendacoesActivity, LoginActivity::class.java))
                        finishAffinity()
                        return@launch
                    }
                    binding.listaRecomendacoes.removeAllViews()
                    binding.txtVazio.visibility = View.VISIBLE
                    Toast.makeText(this@RecomendacoesActivity, resultado.mensagem, Toast.LENGTH_SHORT).show()
                }
            }
        }
    }

    private fun montarFiltros(categorias: List<CategoriaRecomendacaoDto>) {
        val grupo = binding.grupoFiltros
        grupo.removeAllViews()

        val categoriasSemTodos = categorias.filterNot {
            it.slug.equals("all", ignoreCase = true) ||
                    it.label.equals(getString(R.string.reco_filter_all), ignoreCase = true)
        }

        val filtros: List<CategoriaRecomendacaoDto?> = listOf(null) + categoriasSemTodos
        filtros.forEach { cat ->
            val chip = layoutInflater.inflate(R.layout.view_chip, grupo, false) as Chip
            chip.id = View.generateViewId()
            chip.text = cat?.label ?: getString(R.string.reco_filter_all)
            chip.tag = cat?.slug
            chip.isCheckable = true
            chip.isCheckedIconVisible = false
            chip.isChipIconVisible = false
            chip.setEnsureMinTouchTargetSize(false)
            grupo.addView(chip)
        }

        (grupo.getChildAt(0) as? Chip)?.isChecked = true

        grupo.setOnCheckedStateChangeListener { group, ids ->
            val escolhido = ids.firstOrNull()?.let { group.findViewById<Chip>(it) }
            val slug = escolhido?.tag as? String
            categoriaAtual = slug
            carregarRecomendacoes(categoriaSlug = slug)
        }
    }

    private fun mostrarLista(produtos: List<ProdutoRecomendadoDto>) {
        binding.listaRecomendacoes.removeAllViews()
        binding.txtVazio.visibility = if (produtos.isEmpty()) View.VISIBLE else View.GONE
        produtos.forEach { adicionarCard(it) }
    }

    private fun adicionarCard(produto: ProdutoRecomendadoDto) {
        val item = ItemRecomendacaoBinding.inflate(layoutInflater, binding.listaRecomendacoes, true)
        item.nome.text = produto.nome
        item.marca.text = produto.marca?.takeIf { it.isNotBlank() }
            ?: produto.categoriaLabel.orEmpty()

        val percentualExibido = if (produto.evaluationsCount > 0) {
            produto.recommendationPercentage.roundToInt()
        } else {
            produto.compatibilityPercentage.roundToInt()
        }.coerceIn(0, 100)

        item.percentual.text = getString(R.string.reco_percent, percentualExibido)
        item.barra.setProgressCompat(percentualExibido, false)
        item.metricas.text = getString(R.string.reco_metrics, percentualExibido, produto.evaluationsCount)

        val selos = produto.tags.ifEmpty { produto.matchReasons }
        selos.forEach { selo ->
            item.selos.adicionarChip(selo, marcavel = false) {
                isClickable = false
                textSize = 11f
                chipMinHeight = 26f * resources.displayMetrics.density
                setChipBackgroundColorResource(R.color.green_soft)
                setChipStrokeColorResource(R.color.green_soft)
                setTextColor(ContextCompat.getColor(context, R.color.green_primary))
            }
        }
    }

    companion object {
        fun abrir(context: Context) {
            context.startActivity(Intent(context, RecomendacoesActivity::class.java))
        }
    }
}