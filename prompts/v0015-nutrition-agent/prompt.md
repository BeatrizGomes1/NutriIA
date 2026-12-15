# v0015 — Agente nutricional

Primeira etapa da equipe aprovada após a v0014. Implementar apenas o
`NutritionAgent` sobre `BaseAgent`, com Gemini e LLM injetável. O agente
interpreta exclusivamente os dados de `NutritionFacts`, preservando valores
ausentes e zero, unidades, base e porção. O prompt em português deve pedir
JSON compatível com `AgentReport`, fundamentar achados na tabela e incorporar
o feedback das tentativas anteriores.

Validar o contrato e a integração em árvore com LLMs simulados. Manter a
ativação da equipe completa e os guardrails determinísticos para etapas
posteriores.
