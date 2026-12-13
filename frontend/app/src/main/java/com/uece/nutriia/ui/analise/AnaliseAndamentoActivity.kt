package com.uece.nutriia.ui.analise

import android.animation.ObjectAnimator
import android.content.Context
import android.content.Intent
import android.graphics.Color
import android.os.Bundle
import android.view.View
import android.view.animation.DecelerateInterpolator
import androidx.activity.enableEdgeToEdge
import androidx.appcompat.app.AppCompatActivity
import androidx.core.content.ContextCompat
import androidx.lifecycle.lifecycleScope
import com.uece.nutriia.R
import com.uece.nutriia.data.model.Analise
import com.uece.nutriia.data.remote.ApiResult
import com.uece.nutriia.data.repository.AnaliseRepository
import com.uece.nutriia.databinding.ActivityAnaliseAndamentoBinding
import com.uece.nutriia.databinding.ItemEtapaAnaliseBinding
import com.uece.nutriia.ui.common.BottomNavigationBinder
import com.uece.nutriia.ui.common.BottomTab
import com.uece.nutriia.ui.common.HistoricoOcultoStore
import com.uece.nutriia.ui.common.ScreenInsets
import com.uece.nutriia.ui.common.exigirSessao
import com.uece.nutriia.ui.common.mostrarErro
import com.uece.nutriia.ui.resultado.ResultadoActivity
import kotlinx.coroutines.async
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import java.io.File
import java.util.UUID

class AnaliseAndamentoActivity : AppCompatActivity() {

    private lateinit var binding: ActivityAnaliseAndamentoBinding
    private val repository = AnaliseRepository()
    private var resultado: Analise? = null
    private var resultadoAberto = false

    private enum class EstadoEtapa { PENDENTE, EM_ANDAMENTO, CONCLUIDA }

    private data class InfoEtapa(
        val tituloRes: Int,
        val subtitulo: String,
        val progressoAlvo: Int
    )

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        if (!exigirSessao()) return
        enableEdgeToEdge()
        binding = ActivityAnaliseAndamentoBinding.inflate(layoutInflater)
        setContentView(binding.root)

        ScreenInsets.apply(binding.root, binding.bottomNav.root)
        BottomNavigationBinder.bind(this, binding.bottomNav, BottomTab.ESCANEAR)

        val etapas = listOf(binding.etapa1, binding.etapa2, binding.etapa3, binding.etapa4)
        val infos = listOf(
            InfoEtapa(
                R.string.analysis_step_extract,
                "Texto e código de barras decodificados",
                25
            ),
            InfoEtapa(
                R.string.analysis_step_hidden,
                "Aditivos e componentes analisados",
                50
            ),
            InfoEtapa(
                R.string.analysis_step_compare,
                "Verificando restrições cadastradas",
                75
            ),
            InfoEtapa(
                R.string.analysis_step_goal,
                "Perfil nutricional personalizado",
                92
            )
        )

        etapas.forEachIndexed { idx, etapa ->
            val ultima = idx == etapas.lastIndex
            val estadoInicial = if (idx == 0) EstadoEtapa.EM_ANDAMENTO else EstadoEtapa.PENDENTE
            atualizarEtapa(etapa, infos[idx], estadoInicial, ultima)
        }
        animarProgresso(infos[0].progressoAlvo)

        binding.txtAnaliseConcluida.setOnClickListener { abrirResultado() }

        val ean = intent.getStringExtra(EXTRA_EAN)
        val foto = intent.getStringExtra(EXTRA_FOTO)?.let(::File)
        val tentativaId = savedInstanceState?.getString("tentativa_id")
            ?: intent.getStringExtra("tentativa_id") ?: UUID.randomUUID().toString()
        intent.putExtra("tentativa_id", tentativaId)

        lifecycleScope.launch {
            val chamada = async {
                if (foto != null) {
                    repository.analisarFotoRotulo(foto, tentativaId).also { foto.delete() }
                } else {
                    repository.analisarEan(ean.orEmpty(), tentativaId)
                }
            }

            // Avança as três primeiras etapas enquanto aguarda o backend.
            for (i in 0 until etapas.lastIndex) {
                delay(TEMPO_ETAPA_MS)
                if (chamada.isCompleted && chamada.await() is ApiResult.Erro) break

                atualizarEtapa(etapas[i], infos[i], EstadoEtapa.CONCLUIDA, ultima = false)
                val proximo = i + 1
                atualizarEtapa(etapas[proximo], infos[proximo], EstadoEtapa.EM_ANDAMENTO, proximo == etapas.lastIndex)
                animarProgresso(infos[proximo].progressoAlvo)
            }

            when (val resposta = chamada.await()) {
                is ApiResult.Sucesso -> {
                    etapas.forEachIndexed { idx, etapa ->
                        atualizarEtapa(etapa, infos[idx], EstadoEtapa.CONCLUIDA, idx == etapas.lastIndex)
                    }
                    animarProgresso(100)
                    marcarCardConcluido()
                    val analiseGerada = ResultadoActivity.paraAnalise(this@AnaliseAndamentoActivity, resposta.dados, ean)
                    HistoricoOcultoStore.restaurar(this@AnaliseAndamentoActivity, analiseGerada)
                    resultado = analiseGerada
                    if (resposta.dados.processamento == "pending") return@launch
                    binding.txtAnaliseConcluida.visibility = View.VISIBLE
                    delay(TEMPO_ETAPA_MS)
                    abrirResultado()
                }
                is ApiResult.Erro -> {
                    mostrarErro(resposta)
                    finish()
                }
            }
        }
    }

    private fun marcarCardConcluido() {
        binding.spinnerCard.visibility = View.GONE
        binding.iconeCardConcluido.visibility = View.VISIBLE
        binding.badgeStatusIa.text = "Concluído"
    }

    private fun atualizarEtapa(
        etapa: ItemEtapaAnaliseBinding,
        info: InfoEtapa,
        estado: EstadoEtapa,
        ultima: Boolean
    ) {
        etapa.texto.setText(info.tituloRes)
        etapa.subtexto.text = info.subtitulo
        etapa.linhaConectora.visibility = if (ultima) View.INVISIBLE else View.VISIBLE

        when (estado) {
            EstadoEtapa.CONCLUIDA -> {
                etapa.icone.setImageResource(R.drawable.ic_check_circle)
                etapa.texto.setTextColor(ContextCompat.getColor(this, R.color.text_primary))
                etapa.texto.paint.isFakeBoldText = true
                etapa.subtexto.alpha = 1.0f
                etapa.linhaConectora.setBackgroundColor(ContextCompat.getColor(this, R.color.green_primary))
            }
            EstadoEtapa.EM_ANDAMENTO -> {
                etapa.icone.setImageResource(R.drawable.ic_circle_active)
                etapa.texto.setTextColor(ContextCompat.getColor(this, R.color.green_primary))
                etapa.texto.paint.isFakeBoldText = true
                etapa.subtexto.alpha = 1.0f
                etapa.linhaConectora.setBackgroundColor(Color.parseColor("#D2DFD9"))
            }
            EstadoEtapa.PENDENTE -> {
                etapa.icone.setImageResource(R.drawable.ic_circle_outline)
                etapa.texto.setTextColor(ContextCompat.getColor(this, R.color.text_secondary))
                etapa.texto.paint.isFakeBoldText = false
                etapa.subtexto.alpha = 0.65f
                etapa.linhaConectora.setBackgroundColor(Color.parseColor("#D2DFD9"))
            }
        }
        etapa.texto.invalidate()
    }

    private fun animarProgresso(alvo: Int) {
        ObjectAnimator.ofInt(binding.progressAnalise, "progress", binding.progressAnalise.progress, alvo).apply {
            duration = 450L
            interpolator = DecelerateInterpolator()
            start()
        }
    }

    private fun abrirResultado() {
        val analise = resultado ?: return
        if (isFinishing || resultadoAberto) return
        resultadoAberto = true
        ResultadoActivity.abrir(this, analise)
        finish()
    }

    override fun onSaveInstanceState(outState: Bundle) {
        outState.putString("tentativa_id", intent.getStringExtra("tentativa_id"))
        super.onSaveInstanceState(outState)
    }

    companion object {
        private const val EXTRA_EAN = "ean"
        private const val EXTRA_FOTO = "foto"
        private const val TEMPO_ETAPA_MS = 700L

        fun abrir(context: Context, ean: String) {
            context.startActivity(Intent(context, AnaliseAndamentoActivity::class.java).apply {
                putExtra(EXTRA_EAN, ean)
            })
        }

        fun abrirComFoto(context: Context, foto: File) {
            context.startActivity(Intent(context, AnaliseAndamentoActivity::class.java).apply {
                putExtra(EXTRA_FOTO, foto.absolutePath)
            })
        }
    }
}