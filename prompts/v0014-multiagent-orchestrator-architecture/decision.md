# Decisão — v0014 Arquitetura Multiagente Hierárquica

## Decisão

Adotar uma arquitetura de multiagentes em árvore hierárquica sob `backend/app/agents/`, com o `OrchestratorAgent` como nó raiz e remoção do pipeline determinístico legado do fluxo principal.

## Justificativa

- Dá protagonismo real ao Gemini na interpretação de ingredientes, tabela nutricional e conflitos com o perfil do usuário, mantendo `NUTRITION_PROVIDER=mock` como adaptador offline para desenvolvimento e testes.
- Permite que outros desenvolvedores adicionem agentes especialistas (filhos de `BaseAgent`, inclusive sub-árvores e um agente fixo de validação) sem alterar o fluxo principal.
- Introduz retry iterativo com `feedback_history` (até `MULTIAGENT_MAX_RETRIES`), falhando explicitamente com `AgentExecutionError` ao esgotar as tentativas.
- Substitui a `Interactions API` experimental (`client.interactions.create`, rejeitada com HTTP 400 pelo schema legado no `google-genai < 2.0`) pela API estável `client.models.generate_content`.
- Remove o pós-processamento determinístico temporário (`validator.py`) para que outro desenvolvedor implemente a validação determinística dedicada após os multiagentes.

## Impacto

- **Criados**: `backend/app/agents/` (`base.py`, `schemas.py`, `registry.py`, `prompts.py`, `orchestrator.py`, `__init__.py`), `backend/MULTIAGENT_GUIDE.md`, `backend/tests/test_agent_tree.py`, `backend/tests/test_orchestrator.py`, `backend/tests/test_multiagent_pipeline.py`.
- **Atualizados**: `backend/app/gemini/client.py`, `backend/app/config/settings.py`, `backend/app/services/nutrition_service.py`, `backend/app/services/analysis_provider.py`, `backend/app/services/nutrition_workflow_service.py`, `backend/ANALYSIS_FLOW.md`, `backend/README.md`, `backend/.env.example` e suíte de testes.
- **Removidos**: `backend/app/services/food_safety.py`, `goal_assessment.py`, `nutrition_observations.py`, `optional_enrichment.py` e seus testes exclusivos (`test_food_safety.py`, `test_goal_assessment.py`, `test_nutrition_personalization.py`, `test_deterministic_flow.py`).

## Status

Implementado e validado (`95 passed, 1 skipped` nos testes do backend sem dependência de `Pillow`).
