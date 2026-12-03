# v0014 — Arquitetura Multiagente Hierárquica (Orquestrador Raiz)

## Contexto

Na versão `v0013`, o pipeline principal do backend tornou-se fortemente determinístico (`food_safety.py`, `goal_assessment.py`, `nutrition_observations.py` e `optional_enrichment.py`), deixando o papel do Gemini restrito a reordenação opcional de explicações pré-calculadas.

## Objetivo

Substituir a análise determinística rígida do fluxo principal do backend por uma arquitetura de **multiagentes em árvore hierárquica**, implementando inicialmente apenas o **Agente Orquestrador** (nó raiz) com extensibilidade para que outros desenvolvedores acoplem agentes especializados (incluindo um futuro agente fixo de validação) e uma camada determinística de pós-validação dedicada.

## Prompt / Diretrizes

- Focar exclusivamente no backend, preservando contratos HTTP e persistência PostgreSQL.
- Fluxo: consulta ao Open Food Facts (ou extração por foto) + perfil do usuário + dados do produto -> injeção na equipe de multiagentes -> retorno em JSON estruturado (a camada de pós-validação determinística será implementada separadamente por outro desenvolvedor).
- Implementar a árvore hierárquica (`BaseAgent`, `AgentRegistry`, `OrchestratorAgent`) com retry iterativo e feedback de erro (`feedback_history`) até `max_retries` antes de falhar explicitamente.
- Permitir que o `OrchestratorAgent` conduza toda a análise quando não houver agentes filhos registrados, e sintetize os relatórios (`AgentReport`) quando filhos forem acoplados.
- Remover os módulos determinísticos legados (`food_safety.py`, `goal_assessment.py`, `nutrition_observations.py`, `optional_enrichment.py`) e seus testes exclusivos.
- Migrar o cliente Gemini para `client.models.generate_content` (estável no `google-genai`) e instruir o Orquestrador a não inferir conflitos a partir de `name` ou `brand`, priorizando tabela nutricional, ingredientes e declarações de segurança alimentar.
