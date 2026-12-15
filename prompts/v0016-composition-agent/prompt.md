# v0016 — Agente de composição

Implementar a segunda etapa da equipe aprovada na v0014, seguindo o padrão
do agente nutricional da v0015. Examinar ingredientes, aditivos, declarações
de alergênicos e contato cruzado com base em `Product` e `FoodSafetyData`.
Distinguir fatos declarados, possíveis fontes, contradições e lacunas.
Pedir evidências literais e saída JSON compatível com `AgentReport`.

Tratar texto de produto e feedback como dados não confiáveis. Validar o
contrato, retries e acoplamento à árvore com LLM simulado. A avaliação do
perfil individual e os guardrails ficam para etapas posteriores.
