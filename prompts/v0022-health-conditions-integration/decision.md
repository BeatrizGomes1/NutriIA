# Decisão — v0022 Integração de Condições de Saúde no Backend

## Decisão

Integrar `health_conditions` de ponta a ponta no backend seguindo a arquitetura multiagente orientada à personalização por IA:

1. **Persistência aditiva**: migração `20261217000000_add_user_health_conditions` adicionando `user_profiles.health_conditions TEXT[] NOT NULL DEFAULT ARRAY[]::TEXT[]` e o valor `health_condition` em `ingredient_match_type`, acompanhada por `prisma/schema.prisma` e `app/db/models.py`.
2. **Contrato retrocompatível e cache**: `ProfilePayload.health_conditions` assume default `[]` para clientes antigos; `ProfileResponse` passa a retornar `health_conditions`; `AnalysisContext.to_provider_payload()` autoriza `health_conditions` (preservando exclusão de `id`, `name`, `email` e `age_range`); `build_analysis_cache_key()` inclui `sorted(profile.health_conditions)`.
3. **Decisão pela árvore multiagente (`v0022`)**: `PersonalizationAgent`, `CriticalAgent` e `OrchestratorAgent` passam a avaliar `health_conditions` como categoria própria (`category = "health_condition"`), respeitando a ausência de campos como gorduras saturadas/trans, potássio e fósforo em `NutritionFacts` e mantendo caráter estritamente informativo (sem diagnóstico ou prescrição).
4. **Guardrails como pós-processamento não invasivo (`food-safety-v2`)**: `apply_deterministic_guardrails()` aceita e valida conflitos `health_condition` ancorados em ingredientes, declarações `food_safety` ou valores nutricionais declarados, filtrando apenas conflitos sem suporte/alucinados, **sem** sobrescrever a decisão da IA.
5. **Motor híbrido de recomendações**: `recommendation_engine.py` aplica Hard Filter para condições conhecidas (`Diabetes`, `Hipertensão`, `Colesterol alto`, `Doença renal`, `Doença celíaca`), ajusta os pesos do vetor de 11 dimensões e prioriza badges e `match_reasons` coerentes com as condições declaradas.

## Impacto

- **Banco de dados**: migração `backend/prisma/migrations/20261217000000_add_user_health_conditions/migration.sql`, `schema.prisma`, `app/db/models.py` e `app/services/database_service.py`.
- **Domínio, API e cache**: `app/models/user.py`, `app/models/nutrition.py`, `app/api/schemas.py`, `app/services/nutrition_service.py`, `app/services/nutrition_workflow_service.py`.
- **Regras de negócio e IA**: novo `app/utils/health_conditions.py`, conceito `"gluten"` em `app/utils/ingredient_aliases.py`, prompts `v0022` em `app/agents/prompts.py`, `app/config/settings.py`, `app/services/analysis_provider.py`, `app/services/deterministic_guardrails.py` e `app/services/recommendation_engine.py`.
- **Frontend**: nenhuma alteração nesta entrega (contrato API retrocompatível pronto para integração pela equipe de frontend).

## Status

Implementado e validado offline (`240 passed, 1 skipped` no `pytest`); migração Prisma pendente de aplicação (`npm run db:deploy`).
