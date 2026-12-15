# Decisão — v0017 Agente de personalização

Reutilizar `BaseAgent`, `AgentReport`, `Conflict` e o adaptador Gemini.
Usar a projeção de perfil de `AnalysisContext.to_provider_payload()` e
limitar o produto a ingredientes, declarações e tabela nutricional.
Guardar a projeção em `raw_data.personalization`, preenchida pela aplicação.
Excluir identificadores, metadados e relatórios de outros agentes.

O perfil atual disponibiliza `goal`, `allergies`, `restrictions` e
`preferences`. Condições de saúde poderão ser consideradas quando fizerem
parte do contrato autorizado do contexto. A revisão crítica, a classificação
final e os guardrails ficam em suas respectivas etapas. O agente pode ser
acoplado explicitamente em testes e o fluxo padrão continua em análise direta.

## Validação

A suíte passou de 146 para 161 testes aprovados, com 1 ignorado em ambas
as execuções. Os casos novos verificam a projeção do perfil, a preservação
dos dados, o transporte simulado, os retries e a execução dos três
especialistas como irmãos. A avaliação semântica do Gemini fica pendente.
