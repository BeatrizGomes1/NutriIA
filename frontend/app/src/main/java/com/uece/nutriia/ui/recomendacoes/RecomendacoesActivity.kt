package com.uece.nutriia.ui.recomendacoes

import android.content.Context
import android.content.Intent
import android.os.Bundle
import android.view.View
import androidx.activity.enableEdgeToEdge
import androidx.appcompat.app.AppCompatActivity
import androidx.core.content.ContextCompat
import com.google.android.material.chip.Chip
import com.uece.nutriia.R
import com.uece.nutriia.databinding.ActivityRecomendacoesBinding
import com.uece.nutriia.databinding.ItemRecomendacaoBinding
import com.uece.nutriia.ui.common.BottomNavigationBinder
import com.uece.nutriia.ui.common.BottomTab
import com.uece.nutriia.ui.common.ScreenInsets
import com.uece.nutriia.ui.common.adicionarChip
import com.uece.nutriia.ui.common.exigirSessao

/** Produtos que muitos usuários recomendam (por enquanto com dados de exemplo). */
class RecomendacoesActivity : AppCompatActivity() {

    private lateinit var binding: ActivityRecomendacoesBinding

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        if (!exigirSessao()) return
        enableEdgeToEdge()
        binding = ActivityRecomendacoesBinding.inflate(layoutInflater)
        setContentView(binding.root)

        ScreenInsets.apply(binding.root, binding.bottomNav.root)
        BottomNavigationBinder.bind(this, binding.bottomNav, BottomTab.PARA_VOCE)

        montarFiltros()
    }

    private fun montarFiltros() {
        val grupo = binding.grupoFiltros
        // null representa "Todos".
        val filtros: List<String?> = listOf(null) + RecomendacoesMock.categorias
        filtros.forEach { categoria ->
            val chip = layoutInflater.inflate(R.layout.view_chip, grupo, false) as Chip
            chip.id = View.generateViewId()
            chip.text = categoria ?: getString(R.string.reco_filter_all)
            chip.tag = categoria
            chip.isCheckable = true
            chip.isCheckedIconVisible = false
            chip.isChipIconVisible = false
            chip.setEnsureMinTouchTargetSize(false)
            grupo.addView(chip)
        }
        grupo.setOnCheckedStateChangeListener { group, ids ->
            val escolhido = ids.firstOrNull()?.let { group.findViewById<Chip>(it) }
            mostrarLista(escolhido?.tag as? String)
        }
        (grupo.getChildAt(0) as Chip).isChecked = true
    }

    private fun mostrarLista(categoria: String?) {
        binding.listaRecomendacoes.removeAllViews()
        val produtos = RecomendacoesMock.produtos.filter { categoria == null || it.categoria == categoria }
        binding.txtVazio.visibility = if (produtos.isEmpty()) View.VISIBLE else View.GONE
        produtos.forEach { adicionarCard(it) }
    }

    private fun adicionarCard(produto: ProdutoRecomendado) {
        val item = ItemRecomendacaoBinding.inflate(layoutInflater, binding.listaRecomendacoes, true)
        item.nome.text = produto.nome
        item.marca.text = produto.marca
        item.percentual.text = getString(R.string.reco_percent, produto.percentual)
        item.barra.setProgressCompat(produto.percentual, false)
        item.metricas.text = getString(R.string.reco_metrics, produto.percentual, produto.avaliacoes)
        produto.combinaCom.forEach { selo ->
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