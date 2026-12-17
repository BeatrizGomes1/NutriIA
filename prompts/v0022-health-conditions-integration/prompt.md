# v0022 — Integração de Condições de Saúde na Regra de Negócio (Backend)

## Contexto

O frontend Android já apresenta no onboarding a seção **Condições de saúde** (`Diabetes`, `Hipertensão`, `Colesterol alto`, `Doença renal`, `Doença celíaca` e entrada livre em *Outros*, ex.: `Gastrite`), porém o backend ainda não recebia, persistia nem integrava `health_conditions` na análise personalizada e nas recomendações.

## Objetivo

Integrar `health_conditions` exclusivamente no backend, mantendo total retrocompatibilidade com a versão atual do aplicativo:

- Adicionar coluna aditiva `user_profiles.health_conditions TEXT[]` e o valor `health_condition` ao enum `ingredient_match_type` via migração Prisma versionada.
- Expor `health_conditions` em `ProfilePayload` (default `[]`) e `ProfileResponse`, no domínio (`UserProfile`), no contexto autorizado dos agentes (`AnalysisContext.to_provider_payload()`) e na chave de cache (`build_analysis_cache_key()`).
- Evoluir os prompts da árvore multiagente (`PersonalizationAgent`, `CriticalAgent`, `OrchestratorAgent`) para `v0022` e atualizar o `MockAnalysisProvider`, mantendo a decisão de personalização sob responsabilidade da arquitetura multiagente com IA (sem diagnóstico ou prescrição clínica e explicitando nutrientes ausentes na tabela).
- Manter os guardrails determinísticos (`food-safety-v2`) estritamente como pós-processamento aditivo e não invasivo (validando ancoragem de conflitos e evidências de `health_condition`, sem interferir nem sobrescrever a decisão da IA).
- Integrar `health_conditions` ao motor híbrido de recomendações por cossenos (Hard Filter, vetor de 11 dimensões, badges e justificativas).
