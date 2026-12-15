# v0018 — Agente crítico

Implementar a revisão semântica dos relatórios de nutrição, composição e
personalização com os dados originais de `AnalysisContext`. Pedir ao modelo
uma síntese fundamentada que preserve conflitos e evidências pertinentes e
sinalize omissões, afirmações sem suporte, divergências e incertezas.

Validar a árvore completa com LLMs injetados, preservando a execução e as
novas tentativas de `BaseAgent`. A ativação padrão e os guardrails ficam
para etapas posteriores.
