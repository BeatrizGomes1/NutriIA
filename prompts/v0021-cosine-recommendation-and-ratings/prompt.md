# v0021 — Recomendação Híbrida (Similaridade por Cossenos + Avaliações) e Categorias

## Contexto

Com a tela "Para Você — Recomendados" (`Recomendation.mp4`) e o componente de avaliação de produtos (`AvaliacaoBottomSheet.kt`) no frontend Android, o backend precisava de um motor de recomendação personalizado rápido, seguro e alinhado às categorias e métricas exibidas nos cards.

## Objetivo

Implementar exclusivamente no backend:
- Pré-filtro determinístico de segurança (Hard Filter) + similaridade por cossenos em 11 dimensões normalizadas (nutrientes por 100 g/100 ml + atributos de composição) + combinação híbrida bayesiana com avaliações da comunidade (`product_ratings`).
- Coluna aditiva `category` em `products` e tabela `product_ratings` via migração Prisma.
- Endpoints autenticados `GET /api/v1/profiles/{user_id}/recommendations` e `POST /api/v1/profiles/{user_id}/products/{product_id}/ratings`.
- Script idempotente de seed (`backend/scripts/seed_recommendations.py`) para demonstração.
