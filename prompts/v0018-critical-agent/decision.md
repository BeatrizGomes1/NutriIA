# Decisão — v0018 Agente crítico

O crítico reutiliza a projeção de produto e perfil de personalização.
Recebe os relatórios diretos e suas fontes em `AgentInput.child_reports`.
Mantém uma cópia independente em `raw_data.critical.original_reports`.
Os campos públicos de `AgentReport` carregam os achados revisados.

O prompt de síntese do orquestrador recebe os campos revisados do relatório
crítico. A cópia dos relatórios originais fica disponível na estrutura
interna para revisão e evita-se reenviá-la na síntese. Os schemas e o modo
direto do orquestrador são preservados.

## Validação

A suíte passou de 161 para 171 testes aprovados, com 1 ignorado em ambas
as execuções. Os casos novos cobrem a preservação dos dados e relatórios,
a síntese da árvore completa com LLMs simulados e a propagação de falhas.
A qualidade semântica das revisões do Gemini real fica pendente.
