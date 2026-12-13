package com.uece.nutriia.ui.common

import android.graphics.Color
import android.graphics.drawable.ColorDrawable
import android.view.LayoutInflater
import android.view.WindowManager
import android.view.inputmethod.EditorInfo
import android.widget.EditText
import android.widget.TextView
import androidx.appcompat.app.AlertDialog
import androidx.appcompat.app.AppCompatActivity
import androidx.core.view.children
import com.google.android.material.button.MaterialButton
import com.google.android.material.chip.Chip
import com.google.android.material.chip.ChipGroup
import com.uece.nutriia.R

/** Cria um chip no estilo do app (branco, verde quando marcado). */
fun ChipGroup.adicionarChip(
    texto: String,
    marcavel: Boolean = true,
    marcado: Boolean = false,
    configurar: Chip.() -> Unit = {}
): Chip {
    val chip = (LayoutInflater.from(context).inflate(R.layout.view_chip, this, false) as Chip).apply {
        text = texto
        isCheckable = marcavel
        isChecked = marcado
        isCheckedIconVisible = marcavel
        // "+" quando desmarcado, check quando marcado (como no Figma).
        if (marcavel) {
            setChipIconResource(R.drawable.ic_add)
            isChipIconVisible = !marcado
            setOnCheckedChangeListener { _, checked -> isChipIconVisible = !checked }
        }
        setEnsureMinTouchTargetSize(false)
        configurar()
    }
    // Mantém um eventual chip "Outros" sempre no final.
    val outros = children.indexOfFirst { it.tag == TAG_OUTROS }
    if (outros >= 0) addView(chip, outros) else addView(chip)
    return chip
}

/** Textos dos chips marcados, ignorando o "Outros". */
fun ChipGroup.textosMarcados(): List<String> =
    children.filterIsInstance<Chip>()
        .filter { it.isChecked && it.tag != TAG_OUTROS }
        .map { it.text.toString() }
        .toList()

/** Chip "+ Outros" que abre um campo para o usuário digitar um item livre. */
fun ChipGroup.adicionarChipOutros(
    activity: AppCompatActivity,
    titulo: Int = R.string.other_title,
    exemplo: Int = R.string.other_hint
) {
    adicionarChip(activity.getString(R.string.other), marcavel = false) {
        tag = TAG_OUTROS
        setChipIconResource(R.drawable.ic_add)
        isChipIconVisible = true
        setOnClickListener {
            activity.pedirTexto(titulo, exemplo) { termo ->
                val existente = children.filterIsInstance<Chip>()
                    .firstOrNull { it.text.toString().equals(termo, ignoreCase = true) }
                if (existente != null) existente.isChecked = true
                else adicionarChip(termo, marcado = true)
            }
        }
    }
}

/** Diálogo estilizado no padrão visual do NutriIA com um campo de texto. */
fun AppCompatActivity.pedirTexto(
    titulo: Int,
    exemplo: Int = R.string.other_hint,
    aoConfirmar: (String) -> Unit
) {
    val view = LayoutInflater.from(this).inflate(R.layout.dialog_pedir_texto, null)
    val tvTitulo = view.findViewById<TextView>(R.id.tvTituloDialog)
    val campo = view.findViewById<EditText>(R.id.etTextoDialog)
    val btnCancelar = view.findViewById<MaterialButton>(R.id.btnCancelarDialog)
    val btnConfirmar = view.findViewById<MaterialButton>(R.id.btnConfirmarDialog)

    tvTitulo.setText(titulo)
    campo.setHint(exemplo)

    val dialog = AlertDialog.Builder(this)
        .setView(view)
        .create()

    dialog.window?.apply {
        setBackgroundDrawable(ColorDrawable(Color.TRANSPARENT))
        setSoftInputMode(WindowManager.LayoutParams.SOFT_INPUT_STATE_VISIBLE)
    }

    fun confirmar() {
        val termo = campo.text.toString().trim()
        if (termo.isNotEmpty()) {
            dialog.dismiss()
            aoConfirmar(termo)
        }
    }

    btnCancelar.setOnClickListener { dialog.dismiss() }
    btnConfirmar.setOnClickListener { confirmar() }
    campo.setOnEditorActionListener { _, actionId, _ ->
        if (actionId == EditorInfo.IME_ACTION_DONE) {
            confirmar()
            true
        } else {
            false
        }
    }

    dialog.show()

    // Garante margem lateral confortável na janela do diálogo
    val margem = (24 * resources.displayMetrics.density).toInt()
    val largura = resources.displayMetrics.widthPixels - (margem * 2)
    dialog.window?.setLayout(largura, WindowManager.LayoutParams.WRAP_CONTENT)

    campo.requestFocus()
}

private const val TAG_OUTROS = "outros"