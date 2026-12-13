package com.uece.nutriia.ui.escanear

import android.Manifest
import android.content.pm.PackageManager
import android.os.Bundle
import android.view.HapticFeedbackConstants
import android.view.View
import android.view.WindowManager
import android.view.inputmethod.EditorInfo
import android.widget.EditText
import android.widget.TextView
import android.widget.Toast
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.PickVisualMediaRequest
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AppCompatActivity
import androidx.appcompat.widget.AppCompatButton
import androidx.core.content.ContextCompat
import androidx.lifecycle.lifecycleScope
import com.google.android.material.bottomsheet.BottomSheetDialog
import com.uece.nutriia.R
import com.uece.nutriia.databinding.ActivityEscanearBinding
import com.uece.nutriia.ui.analise.AnaliseAndamentoActivity
import com.uece.nutriia.ui.common.BottomNavigationBinder
import com.uece.nutriia.ui.common.BottomTab
import com.uece.nutriia.ui.common.ScreenInsets
import com.uece.nutriia.ui.common.exigirSessao
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.File

class EscanearActivity : AppCompatActivity() {

    private lateinit var binding: ActivityEscanearBinding
    private var leitor: LeitorCodigoBarras? = null

    // Galeria do sistema: não precisa de permissão de armazenamento.
    private val escolherFoto =
        registerForActivityResult(ActivityResultContracts.PickVisualMedia()) { uri ->
            if (uri != null) prepararFoto { PreparadorFoto.deUri(this, uri) }
        }

    private val pedirPermissaoCamera =
        registerForActivityResult(ActivityResultContracts.RequestPermission()) { concedida ->
            if (concedida) {
                iniciarCamera()
            } else {
                Toast.makeText(this, R.string.camera_permission_denied, Toast.LENGTH_LONG).show()
            }
        }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        if (!exigirSessao()) return
        enableEdgeToEdge()
        binding = ActivityEscanearBinding.inflate(layoutInflater)
        setContentView(binding.root)

        ScreenInsets.apply(binding.root, binding.bottomNav.root)
        BottomNavigationBinder.bind(this, binding.bottomNav, BottomTab.ESCANEAR)

        // Recorta a prévia da câmera nos cantos arredondados do scanner.
        binding.frameScanner.clipToOutline = true

        binding.btnFlash.setOnClickListener { alternarFlash() }
        binding.btnUsarCamera.setOnClickListener { usarCamera() }
        binding.txtSemCamera.setOnClickListener { mostrarOpcoesSemCamera() }

        // Se a permissão já foi dada antes, a câmera abre direto.
        if (temPermissaoCamera()) iniciarCamera()
    }

    override fun onResume() {
        super.onResume()
        // Ao voltar do resultado, aceita uma nova leitura.
        leitor?.retomar()
    }

    override fun onDestroy() {
        leitor?.liberar()
        super.onDestroy()
    }

    private fun temPermissaoCamera() =
        ContextCompat.checkSelfPermission(this, Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED

    private fun usarCamera() {
        if (temPermissaoCamera()) iniciarCamera()
        else pedirPermissaoCamera.launch(Manifest.permission.CAMERA)
    }

    private fun iniciarCamera() {
        if (leitor?.ativo == true) return
        val novo = leitor ?: LeitorCodigoBarras(this, binding.previewCamera) { ean ->
            binding.root.performHapticFeedback(HapticFeedbackConstants.VIRTUAL_KEY)
            analisar(ean)
        }.also { leitor = it }

        mostrarPrevia(true)
        novo.iniciar(aoFalhar = {
            mostrarPrevia(false)
            Toast.makeText(this, R.string.camera_unavailable, Toast.LENGTH_LONG).show()
        })
    }

    private fun mostrarPrevia(ativa: Boolean) {
        binding.previewCamera.visibility = if (ativa) View.VISIBLE else View.GONE
        binding.guiaLeitura.visibility = if (ativa) View.VISIBLE else View.GONE
        binding.iconeCamera.visibility = if (ativa) View.GONE else View.VISIBLE
        binding.txtDicaScanner.setText(if (ativa) R.string.scan_hint_active else R.string.scan_hint)
    }

    private fun alternarFlash() {
        val atual = leitor
        if (atual == null || !atual.ativo) {
            Toast.makeText(this, R.string.flash_needs_camera, Toast.LENGTH_SHORT).show()
            return
        }
        val mensagem = when (atual.alternarFlash()) {
            null -> R.string.flash_unavailable
            true -> R.string.flash_on
            false -> R.string.flash_off
        }
        Toast.makeText(this, mensagem, Toast.LENGTH_SHORT).show()
    }

    // Reduz e salva a foto fora da thread principal e abre a análise.
    private fun prepararFoto(preparar: () -> File) {
        lifecycleScope.launch {
            val foto = runCatching { withContext(Dispatchers.IO) { preparar() } }.getOrNull()
            if (foto == null) {
                leitor?.retomar()
                Toast.makeText(this@EscanearActivity, R.string.photo_invalid, Toast.LENGTH_SHORT).show()
            } else {
                AnaliseAndamentoActivity.abrirComFoto(this@EscanearActivity, foto)
            }
        }
    }

    private fun mostrarOpcoesSemCamera() {
        val dialog = BottomSheetDialog(this)
        val view = layoutInflater.inflate(R.layout.bottom_sheet_sem_camera, null)
        dialog.setContentView(view)

        // Garante que os cantos arredondados superiores fiquem transparentes nos lados.
        (view.parent as? View)?.setBackgroundColor(android.graphics.Color.TRANSPARENT)

        view.findViewById<View>(R.id.btnOpcaoDigitarCodigo).setOnClickListener {
            dialog.dismiss()
            pedirEanDigitado()
        }

        view.findViewById<View>(R.id.btnOpcaoGaleria).setOnClickListener {
            dialog.dismiss()
            escolherFoto.launch(
                PickVisualMediaRequest(ActivityResultContracts.PickVisualMedia.ImageOnly)
            )
        }

        view.findViewById<TextView>(R.id.btnCancelarSheet).setOnClickListener {
            dialog.dismiss()
        }

        dialog.show()
    }

    private fun pedirEanDigitado() {
        val dialog = BottomSheetDialog(this)
        val view = layoutInflater.inflate(R.layout.bottom_sheet_digitar_codigo, null)
        dialog.setContentView(view)

        (view.parent as? View)?.setBackgroundColor(android.graphics.Color.TRANSPARENT)

        // Faz o BottomSheet subir automaticamente junto com o teclado numérico.
        dialog.window?.setSoftInputMode(WindowManager.LayoutParams.SOFT_INPUT_ADJUST_RESIZE)

        val edtEan = view.findViewById<EditText>(R.id.etCodigoBarras)
        val btnCancelar = view.findViewById<AppCompatButton>(R.id.btnCancelarCodigo)
        val btnAnalisar = view.findViewById<AppCompatButton>(R.id.btnAnalisarCodigo)

        fun validarEAnalisar() {
            val ean = edtEan.text.toString().trim()
            if (!EAN_VALIDO.matches(ean)) {
                edtEan.error = getString(R.string.invalid_ean)
            } else {
                dialog.dismiss()
                analisar(ean)
            }
        }

        btnCancelar.setOnClickListener { dialog.dismiss() }
        btnAnalisar.setOnClickListener { validarEAnalisar() }

        // Permite confirmar direto pelo botão "Concluído" do teclado.
        edtEan.setOnEditorActionListener { _, actionId, _ ->
            if (actionId == EditorInfo.IME_ACTION_DONE) {
                validarEAnalisar()
                true
            } else {
                false
            }
        }

        dialog.show()
        edtEan.requestFocus()
    }

    private fun analisar(ean: String) = AnaliseAndamentoActivity.abrir(this, ean)

    private companion object {
        // Mesma regra do backend: só dígitos, de 8 a 32.
        val EAN_VALIDO = Regex("^[0-9]{8,32}$")
    }
}