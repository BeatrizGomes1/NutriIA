# Decisão — v0016 Agente de composição

Usar `BaseAgent`, `AgentInput`, `AgentReport` e o adaptador Gemini injetável.
Enviar somente `ingredients`, `ingredients_text` e `food_safety`. Usar a mesma
projeção dos dados para o prompt e `raw_data.composition`, preenchido pela
aplicação para preservar os dados de origem para futura revisão. As evidências
textuais do relatório são achados do modelo a serem confrontados com essa fonte.

O agente é independente do perfil e pode ser acoplado explicitamente à árvore.
A configuração padrão continua em análise direta.

## Validação

A suíte passou de 134 para 146 testes aprovados, com 1 ignorado em ambas as
execuções. Os 12 novos casos cobrem a projeção e a preservação dos dados,
o adaptador simulado, as novas tentativas e a execução em árvore.
A avaliação semântica de respostas reais do modelo fica pendente.
