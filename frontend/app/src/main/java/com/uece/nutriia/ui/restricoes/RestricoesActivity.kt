package com.uece.nutriia.ui.restricoes

import android.os.Bundle
import android.text.Editable
import android.text.TextWatcher
import android.view.View
import android.view.inputmethod.EditorInfo
import android.widget.ImageView
import androidx.activity.enableEdgeToEdge
import androidx.appcompat.app.AppCompatActivity
import androidx.lifecycle.lifecycleScope
import com.google.android.material.chip.ChipGroup
import com.uece.nutriia.R
import com.uece.nutriia.data.model.PerfilResponse
import com.uece.nutriia.data.remote.ApiResult
import com.uece.nutriia.data.repository.PerfilRepository
import com.uece.nutriia.databinding.ActivityRestricoesBinding
import com.uece.nutriia.ui.common.BottomNavigationBinder
import com.uece.nutriia.ui.common.BottomTab
import com.uece.nutriia.ui.common.ScreenInsets
import com.uece.nutriia.ui.common.adicionarChip
import com.uece.nutriia.ui.common.exigirSessao
import com.uece.nutriia.ui.common.mostrarErro
import java.util.Locale
import kotlinx.coroutines.launch

/** "Ingredientes que evito": sincroniza avoided_ingredients, declared_allergies, food_preferences e health_conditions via PUT /profiles/{id}. */
class RestricoesActivity : AppCompatActivity() {

    private lateinit var binding: ActivityRestricoesBinding
    private val repository = PerfilRepository()
    private var perfil: PerfilResponse? = null
    private var selecionados: List<String> = emptyList()

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        if (!exigirSessao()) return
        enableEdgeToEdge()
        binding = ActivityRestricoesBinding.inflate(layoutInflater)
        setContentView(binding.root)

        ScreenInsets.apply(binding.root, binding.bottomNav.root)
        BottomNavigationBinder.bind(this, binding.bottomNav, BottomTab.PERFIL)

        configurarSanfona(binding.headerAlergias, binding.grupoAlergias, binding.iconSetaAlergias)
        configurarSanfona(binding.headerIntolerancias, binding.grupoIntolerancias, binding.iconSetaIntolerancias)
        configurarSanfona(binding.headerAditivos, binding.grupoAditivos, binding.iconSetaAditivos)
        configurarSanfona(binding.headerEstimulantesDoces, binding.grupoEstimulantesDoces, binding.iconSetaEstimulantesDoces)
        configurarSanfona(binding.headerCondicoes, binding.grupoCondicoes, binding.iconSetaCondicoes)

        binding.edtBuscar.addTextChangedListener(object : TextWatcher {
            override fun beforeTextChanged(s: CharSequence?, start: Int, count: Int, after: Int) = Unit
            override fun onTextChanged(s: CharSequence?, start: Int, before: Int, count: Int) = Unit
            override fun afterTextChanged(s: Editable?) = mostrarSugestoes()
        })
        binding.edtBuscar.setOnEditorActionListener { _, actionId, _ ->
            if (actionId == EditorInfo.IME_ACTION_DONE) {
                val termo = binding.edtBuscar.text.toString().trim()
                if (termo.isNotEmpty()) adicionar(termo)
                true
            } else {
                false
            }
        }
    }

    private fun configurarSanfona(header: View, grupo: ChipGroup, seta: ImageView) {
        header.setOnClickListener {
            val expandido = grupo.visibility == View.VISIBLE
            grupo.visibility = if (expandido) View.GONE else View.VISIBLE
            seta.animate().rotation(if (expandido) 0f else 180f).setDuration(180).start()
        }
    }

    private fun expandirSeBuscando(busca: String, grupo: ChipGroup, seta: ImageView) {
        if (busca.isNotEmpty() && grupo.visibility != View.VISIBLE) {
            grupo.visibility = View.VISIBLE
            seta.rotation = 180f
        }
    }

    override fun onResume() {
        super.onResume()
        if (::binding.isInitialized) carregar()
    }

    private fun carregar() {
        if (perfil == null) {
            binding.conteudoRestricoes.visibility = View.GONE
            binding.progressRestricoes.visibility = View.VISIBLE
        }
        lifecycleScope.launch {
            val resultado = repository.buscar()
            binding.progressRestricoes.visibility = View.GONE
            when (resultado) {
                is ApiResult.Sucesso -> {
                    perfil = resultado.dados
                    val vindosDePreferencias = resultado.dados.preferencias.mapNotNull { pref ->
                        when (pref.trim().lowercase(LOCALE_PT_BR)) {
                            "sem açúcar" -> "Açúcar"
                            "sem lactose" -> "Lactose"
                            else -> null
                        }
                    }
                    selecionados = unificarSemDuplicatas(
                        resultado.dados.alergias + vindosDePreferencias + resultado.dados.condicoes.orEmpty(),
                        resultado.dados.ingredientesEvitados
                    )
                    binding.conteudoRestricoes.visibility = View.VISIBLE
                    renderizar()
                }
                is ApiResult.Erro -> mostrarErro(resultado)
            }
        }
    }

    private fun unificarSemDuplicatas(listaA: List<String>, listaB: List<String>): List<String> {
        val resultado = mutableListOf<String>()
        (listaA + listaB).forEach { item ->
            val formatado = formatarTermo(item)
            if (formatado.isNotEmpty() && resultado.none { it.equals(formatado, ignoreCase = true) }) {
                resultado.add(formatado)
            }
        }
        return resultado
    }

    private fun renderizar() {
        binding.txtContagem.text = resources.getQuantityString(R.plurals.items_count, selecionados.size, selecionados.size)
        binding.txtSemSelecionados.visibility = if (selecionados.isEmpty()) View.VISIBLE else View.GONE
        binding.grupoSelecionados.removeAllViews()
        selecionados.forEach { termo ->
            binding.grupoSelecionados.adicionarChip(termo, marcavel = false) {
                setChipBackgroundColorResource(R.color.green_soft)
                setTextColor(getColor(R.color.green_dark))
                isCloseIconVisible = true
                setOnCloseIconClickListener { remover(termo) }
            }
        }
        mostrarSugestoes()
    }

    private fun mostrarSugestoes() {
        val busca = binding.edtBuscar.text.toString().trim()

        expandirSeBuscando(busca, binding.grupoAlergias, binding.iconSetaAlergias)
        expandirSeBuscando(busca, binding.grupoIntolerancias, binding.iconSetaIntolerancias)
        expandirSeBuscando(busca, binding.grupoAditivos, binding.iconSetaAditivos)
        expandirSeBuscando(busca, binding.grupoEstimulantesDoces, binding.iconSetaEstimulantesDoces)
        expandirSeBuscando(busca, binding.grupoCondicoes, binding.iconSetaCondicoes)

        preencherGrupo(binding.grupoAlergias, ALERGIAS_COMUNS, busca)
        preencherGrupo(binding.grupoIntolerancias, INTOLERANCIAS, busca)
        preencherGrupo(binding.grupoAditivos, ADITIVOS, busca)
        preencherGrupo(binding.grupoEstimulantesDoces, ESTIMULANTES_E_DOCES, busca)
        preencherGrupo(binding.grupoCondicoes, CONDICOES_SAUDE, busca)

        binding.grupoSugestoes.removeAllViews()
        val todasSugestoes = ALERGIAS_COMUNS + INTOLERANCIAS + ADITIVOS + ESTIMULANTES_E_DOCES + CONDICOES_SAUDE
        val jaExiste = (todasSugestoes + selecionados).any { it.equals(busca, ignoreCase = true) }
        if (busca.isNotEmpty() && !jaExiste) {
            val termoFormatado = formatarTermo(busca)
            binding.grupoSugestoes.adicionarChip(getString(R.string.add_term, termoFormatado), marcavel = false) {
                setChipBackgroundColorResource(R.color.green_soft)
                setTextColor(getColor(R.color.green_dark))
                setOnClickListener { adicionar(termoFormatado) }
            }
        }
    }

    private fun preencherGrupo(grupo: ChipGroup, lista: List<String>, busca: String) {
        val disponiveis = lista
            .filter { s -> selecionados.none { it.equals(s, ignoreCase = true) } }
            .filter { busca.isEmpty() || it.contains(busca, ignoreCase = true) }

        grupo.removeAllViews()
        disponiveis.forEach { sugestao ->
            grupo.adicionarChip(sugestao, marcavel = false) {
                setCloseIconResource(R.drawable.ic_add)
                isCloseIconVisible = true
                setOnClickListener { adicionar(sugestao) }
                setOnCloseIconClickListener { adicionar(sugestao) }
            }
        }
    }

    private fun formatarTermo(texto: String): String {
        val limpo = texto.trim().lowercase(LOCALE_PT_BR)
        return limpo.replaceFirstChar { it.titlecase(LOCALE_PT_BR) }
    }

    private fun adicionar(termo: String) {
        val formatado = formatarTermo(termo)
        if (formatado.isEmpty() || selecionados.any { it.equals(formatado, ignoreCase = true) }) return
        binding.edtBuscar.setText("")
        salvar(selecionados + formatado)
    }

    private fun remover(termo: String) = salvar(
        selecionados.filterNot { it.equals(termo, ignoreCase = true) }
    )

    private fun ehAlergiaClinica(termo: String): Boolean =
        ALERGIAS_CLINICAS_RECONHECIDAS.any { it.equals(termo, ignoreCase = true) }

    // Atualiza a tela na hora e sincroniza alergias, preferências, condições e ingredientes evitados no backend.
    private fun salvar(novaLista: List<String>) {
        val atual = perfil ?: return
        val anterior = selecionados
        selecionados = novaLista
        renderizar()

        val novasAlergias = buildList<String> {
            atual.alergias.forEach { alergia ->
                if (novaLista.any { it.equals(alergia, ignoreCase = true) } &&
                    none { it.equals(alergia, ignoreCase = true) }
                ) {
                    add(formatarTermo(alergia))
                }
            }
            novaLista.forEach { item ->
                if (ehAlergiaClinica(item) && none { it.equals(item, ignoreCase = true) }) {
                    add(formatarTermo(item))
                }
            }
        }

        val novasCondicoes = buildList<String> {
            atual.condicoes.orEmpty().forEach { condicao ->
                if (novaLista.any { it.equals(condicao, ignoreCase = true) } &&
                    none { it.equals(condicao, ignoreCase = true) }
                ) {
                    add(formatarTermo(condicao))
                }
            }
            novaLista.forEach { item ->
                if (CONDICOES_SAUDE.any { it.equals(item, ignoreCase = true) } &&
                    none { it.equals(item, ignoreCase = true) }
                ) {
                    add(formatarTermo(item))
                }
            }
        }

        val temAcucar = novaLista.any { it.equals("Açúcar", ignoreCase = true) }
        val temLactose = novaLista.any { it.equals("Lactose", ignoreCase = true) }

        val novasPreferencias = buildList<String> {
            atual.preferencias.forEach { pref ->
                val ignorar = pref.equals("Sem açúcar", ignoreCase = true) ||
                        pref.equals("Sem lactose", ignoreCase = true)
                if (!ignorar && none { it.equals(pref, ignoreCase = true) }) {
                    add(pref)
                }
            }
            if (temAcucar) add("Sem açúcar")
            if (temLactose) add("Sem lactose")
        }

        lifecycleScope.launch {
            val resultado = repository.atualizar(
                atual.paraRequest().copy(
                    alergias = novasAlergias,
                    ingredientesEvitados = novaLista,
                    preferencias = novasPreferencias,
                    condicoes = novasCondicoes
                )
            )
            when (resultado) {
                is ApiResult.Sucesso -> perfil = resultado.dados
                is ApiResult.Erro -> {
                    selecionados = anterior
                    renderizar()
                    mostrarErro(resultado)
                }
            }
        }
    }

    private companion object {
        val LOCALE_PT_BR: Locale = Locale.forLanguageTag("pt-BR")

        val ALERGIAS_COMUNS = listOf(
            "Amendoim", "Castanha", "Ovos", "Peixe", "Leite", "Soja"
        )
        val INTOLERANCIAS = listOf(
            "Lactose", "Frutose", "Glúten"
        )
        val ADITIVOS = listOf(
            "Sulfitos", "Tartrazina", "Aspartame", "Corantes"
        )
        val ESTIMULANTES_E_DOCES = listOf(
            "Cafeína", "Açúcar", "Adoçantes"
        )

        val ALERGIAS_CLINICAS_RECONHECIDAS = listOf(
            "Amendoim", "Castanha", "Ovos", "Peixe", "Leite", "Soja", "Crustáceos", "Glúten"
        )

        val CONDICOES_SAUDE = listOf(
            "Diabetes", "Hipertensão", "Colesterol alto", "Doença renal", "Doença celíaca"
        )
    }
}