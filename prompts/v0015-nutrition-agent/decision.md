# Decisão — v0015 Agente nutricional

Adicionar um especialista instanciável com `LLMCallable` injetável e o
adaptador Gemini existente como padrão. Enviar ao modelo somente a tabela
nutricional, preservando todos os campos de `NutritionFacts`. Validar a
estrutura com `AgentReport` e manter a tabela original em `raw_data.nutrition`.
Delegar retries e feedback ao `BaseAgent`.

A integração nesta etapa ocorre por registro explícito em testes. A raiz
continua entregando `AnalysisResult` ao workflow, ponto em que uma futura
validação poderá operar antes da persistência de novas análises.

## Validação

Linha de base com 120 testes aprovados e 1 ignorado. Após a implementação,
134 testes aprovados e 1 ignorado. Os testes novos cobrem o contrato, o
transporte simulado e a execução em árvore. A qualidade semântica do modelo
fica fora dessa validação offline.
