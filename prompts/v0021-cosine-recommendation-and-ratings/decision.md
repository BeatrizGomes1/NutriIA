# Decisão — v0021 Recomendação Híbrida por Similaridade por Cossenos e Avaliações

## Decisão

Adotar o motor híbrido em 3 estágios (`recommendation_engine.py` + `recommendation_service.py`):
1. **Hard Filter de segurança**: exclui produtos com dados incompletos, `nutrition.basis == unknown`, conflitos com `allergies`/`restrictions` ou histórico `avoid` do usuário.
2. **Similaridade por cossenos**: vetor de 11 dimensões em `[0, 1]` comparando o vetor-alvo do perfil (`goal` + `preferences`/`restrictions`/`allergies`) com o vetor do produto normalizado para 100 g / 100 ml.
3. **Sinal comunitário bayesiano**: combina `0.70 * cosine_similarity + 0.30 * community_score` (com prior bayesiano `m=5, p0=0.70`) a partir de `product_ratings`, expondo `compatibility_percentage`, `recommendation_percentage`, `evaluations_count`, `category`, `tags` e `match_reasons`.

## Impacto

- **Banco de dados**: migração aditiva `20261215000000_add_product_category_and_ratings` (`products.category` + tabela `product_ratings`), atualizações em `prisma/schema.prisma`, `app/db/models.py`, `app/models/nutrition.py`, `app/services/database_service.py` e `app/services/open_food_facts.py`.
- **Serviços e API**: criados `recommendation_engine.py`, `recommendation_service.py` e `scripts/seed_recommendations.py`; adicionadas rotas `/profiles/{user_id}/recommendations` e `/profiles/{user_id}/products/{product_id}/ratings` em `routes.py` e `schemas.py`.
- **Testes**: adicionados `test_recommendation_engine.py` e `test_recommendation_service.py`.

## Status

Implementado e validado com `pytest`.
