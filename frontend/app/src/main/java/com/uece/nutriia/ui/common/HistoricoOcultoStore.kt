package com.uece.nutriia.ui.common

import android.content.Context
import androidx.core.content.edit
import com.uece.nutriia.data.model.Analise

object HistoricoOcultoStore {

    private const val PREFS_NAME = "nutriia_historico_ocultos"
    private const val KEY_OCULTOS = "itens_removidos"

    private fun Analise.chave(): String {
        // Usa nome + marca em minúsculo para não quebrar quando "hoje" virar "ontem"
        return "${nome.trim().lowercase()}|${marca.trim().lowercase()}"
    }

    fun ocultar(context: Context, analise: Analise) {
        val prefs = context.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
        val atuais = prefs.getStringSet(KEY_OCULTOS, emptySet()).orEmpty().toMutableSet()
        atuais.add(analise.chave())
        prefs.edit { putStringSet(KEY_OCULTOS, atuais) }
    }

    fun restaurar(context: Context, analise: Analise) {
        val prefs = context.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
        val atuais = prefs.getStringSet(KEY_OCULTOS, emptySet()).orEmpty().toMutableSet()
        atuais.remove(analise.chave())
        prefs.edit { putStringSet(KEY_OCULTOS, atuais) }
    }

    fun filtrarVisiveis(context: Context, lista: List<Analise>): List<Analise> {
        val prefs = context.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
        val ocultos = prefs.getStringSet(KEY_OCULTOS, emptySet()).orEmpty()
        if (ocultos.isEmpty()) return lista
        return lista.filterNot { it.chave() in ocultos }
    }
}