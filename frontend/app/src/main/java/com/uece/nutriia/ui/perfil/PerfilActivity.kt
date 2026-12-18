package com.uece.nutriia.ui.perfil

import android.content.Intent
import android.graphics.Color
import android.os.Bundle
import android.view.View
import androidx.activity.enableEdgeToEdge
import androidx.appcompat.app.AppCompatActivity
import androidx.lifecycle.lifecycleScope
import com.google.android.material.bottomsheet.BottomSheetDialog
import com.uece.nutriia.R
import com.uece.nutriia.data.model.Objetivo
import com.uece.nutriia.data.model.PerfilResponse
import com.uece.nutriia.data.remote.ApiResult
import com.uece.nutriia.data.repository.AuthRepository
import com.uece.nutriia.data.repository.PerfilRepository
import com.uece.nutriia.databinding.ActivityPerfilBinding
import com.uece.nutriia.databinding.BottomSheetComoFuncionaBinding
import com.uece.nutriia.databinding.ItemPerfilOpcaoBinding
import com.uece.nutriia.ui.cadastro.OnboardingActivity
import com.uece.nutriia.ui.common.BottomNavigationBinder
import com.uece.nutriia.ui.common.BottomTab
import com.uece.nutriia.ui.common.ScreenInsets
import com.uece.nutriia.ui.common.exigirSessao
import com.uece.nutriia.ui.common.irParaLogin
import com.uece.nutriia.ui.common.mostrarErro
import com.uece.nutriia.ui.restricoes.RestricoesActivity
import java.util.Locale
import kotlinx.coroutines.launch

class PerfilActivity : AppCompatActivity() {

    private lateinit var binding: ActivityPerfilBinding
    private val repository = PerfilRepository()

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        if (!exigirSessao()) return
        enableEdgeToEdge()
        binding = ActivityPerfilBinding.inflate(layoutInflater)
        setContentView(binding.root)

        ScreenInsets.apply(binding.root, binding.bottomNav.root)
        BottomNavigationBinder.bind(this, binding.bottomNav, BottomTab.PERFIL)

        configurarOpcao(binding.opcaoDadosPessoais, R.drawable.ic_user_outline, R.string.personal_data, getString(R.string.personal_data_desc)) {
            OnboardingActivity.abrirEdicao(this)
        }
        configurarOpcao(binding.opcaoIngredientes, R.drawable.ic_block, R.string.avoided_ingredients, "") {
            startActivity(Intent(this, RestricoesActivity::class.java).apply {
                addFlags(Intent.FLAG_ACTIVITY_REORDER_TO_FRONT)
            })
        }
        configurarOpcao(binding.opcaoComoFunciona, R.drawable.ic_shield_ai, R.string.how_analysis_works, getString(R.string.how_analysis_works_desc)) {
            mostrarComoFunciona()
        }

        binding.btnEditar.setOnClickListener { OnboardingActivity.abrirEdicao(this) }
        binding.btnSair.setOnClickListener {
            AuthRepository().sair()
            irParaLogin()
        }
    }

    private fun mostrarComoFunciona() {
        val dialog = BottomSheetDialog(this)
        val sheetBinding = BottomSheetComoFuncionaBinding.inflate(layoutInflater)
        dialog.setContentView(sheetBinding.root)

        dialog.setOnShowListener {
            val bottomSheet = dialog.findViewById<View>(com.google.android.material.R.id.design_bottom_sheet)
            bottomSheet?.setBackgroundColor(Color.TRANSPARENT)
        }

        sheetBinding.btnEntendi.setOnClickListener { dialog.dismiss() }
        dialog.show()
    }

    override fun onResume() {
        super.onResume()
        if (!::binding.isInitialized) return
        lifecycleScope.launch {
            when (val resultado = repository.buscar()) {
                is ApiResult.Sucesso -> mostrar(resultado.dados)
                is ApiResult.Erro -> mostrarErro(resultado)
            }
        }
    }

    private fun mostrar(perfil: PerfilResponse) {
        binding.txtInicial.text = perfil.nome.firstOrNull()?.uppercase().orEmpty()
        binding.txtNome.text = perfil.nome
        val objetivo = getString(
            if (perfil.objective == Objetivo.GANHO_DE_MASSA) R.string.goal_muscle_gain else R.string.goal_weight_loss
        )
        val localePtBr = Locale.forLanguageTag("pt-BR")
        val vindosDePreferencias = perfil.preferencias.mapNotNull { pref ->
            when (pref.trim().lowercase(localePtBr)) {
                "sem açúcar" -> "Açúcar"
                "sem lactose" -> "Lactose"
                else -> null
            }
        }
        val unicos = (
                perfil.alergias +
                        vindosDePreferencias +
                        perfil.condicoes.orEmpty() +
                        perfil.ingredientesEvitados
                )
            .map { it.trim() }
            .filter { it.isNotEmpty() }
            .distinctBy { it.lowercase(localePtBr) }
        val total = unicos.size
        binding.txtResumo.text = resources.getQuantityString(R.plurals.profile_summary, total, objetivo, total)
        binding.opcaoIngredientes.descricao.text =
            resources.getQuantityString(R.plurals.avoided_count, total, total)
    }

    private fun configurarOpcao(
        opcao: ItemPerfilOpcaoBinding,
        icone: Int,
        titulo: Int,
        descricao: String,
        aoClicar: () -> Unit
    ) {
        opcao.icone.setImageResource(icone)
        opcao.titulo.setText(titulo)
        opcao.descricao.text = descricao
        opcao.root.setOnClickListener { aoClicar() }
    }
}