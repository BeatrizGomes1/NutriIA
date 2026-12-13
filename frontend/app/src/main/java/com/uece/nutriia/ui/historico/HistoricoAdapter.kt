package com.uece.nutriia.ui.historico

import android.content.res.ColorStateList
import android.graphics.drawable.GradientDrawable
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import androidx.core.graphics.ColorUtils
import androidx.core.widget.ImageViewCompat
import androidx.recyclerview.widget.RecyclerView
import com.uece.nutriia.R
import com.uece.nutriia.data.model.Analise
import com.uece.nutriia.databinding.ItemAnaliseBinding
import com.uece.nutriia.ui.common.aplicarStatus

class HistoricoAdapter(
    private val aoClicar: (Analise) -> Unit = {},
    private val aoExcluir: ((Analise) -> Unit)? = null
) : RecyclerView.Adapter<HistoricoAdapter.AnaliseViewHolder>() {

    private val itens = mutableListOf<Analise>()

    fun atualizar(novosItens: List<Analise>) {
        itens.clear()
        itens.addAll(novosItens)
        notifyDataSetChanged()
    }

    override fun onCreateViewHolder(parent: ViewGroup, viewType: Int): AnaliseViewHolder {
        val binding = ItemAnaliseBinding.inflate(LayoutInflater.from(parent.context), parent, false)
        return AnaliseViewHolder(binding)
    }

    override fun onBindViewHolder(holder: AnaliseViewHolder, position: Int) {
        val analise = itens[position]
        holder.bind(analise, aoExcluir)
        holder.itemView.setOnClickListener { aoClicar(analise) }
    }

    override fun getItemCount(): Int = itens.size

    class AnaliseViewHolder(
        private val binding: ItemAnaliseBinding
    ) : RecyclerView.ViewHolder(binding.root) {

        fun bind(analise: Analise, aoExcluir: ((Analise) -> Unit)?) {
            val context = binding.root.context
            val density = context.resources.displayMetrics.density

            binding.txtNome.text = analise.nome
            binding.txtMarca.text = context.getString(
                R.string.marca_data_format,
                analise.marca,
                analise.dataRelativa
            )

            binding.txtStatus.aplicarStatus(analise.status)

            val corVeredito = binding.txtStatus.currentTextColor
            val corFundoSuave = ColorUtils.setAlphaComponent(corVeredito, 30)
            val corBordaSuave = ColorUtils.setAlphaComponent(corVeredito, 75)

            binding.txtStatus.background = GradientDrawable().apply {
                shape = GradientDrawable.RECTANGLE
                cornerRadius = 999f * density
                setColor(corFundoSuave)
                setStroke((1f * density).toInt().coerceAtLeast(1), corBordaSuave)
            }

            binding.itemThumb.background = GradientDrawable().apply {
                shape = GradientDrawable.RECTANGLE
                cornerRadius = 14f * density
                setColor(corFundoSuave)
            }
            ImageViewCompat.setImageTintList(binding.itemThumb, ColorStateList.valueOf(corVeredito))

            if (aoExcluir != null) {
                binding.btnExcluir.visibility = View.VISIBLE
                binding.btnExcluir.setOnClickListener { aoExcluir(analise) }
            } else {
                binding.btnExcluir.visibility = View.GONE
                binding.btnExcluir.setOnClickListener(null)
            }
        }
    }
}