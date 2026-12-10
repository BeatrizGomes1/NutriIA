# Fluxo multiagente e reconciliação de tentativas

## Fluxo principal de análise

1. **Captura**:
   - **EAN**: consulta o Open Food Facts para montar o `Product` estruturado (nome, marca, ingredientes, tabela nutricional e declarações brutas de segurança alimentar).
   - **Foto do rótulo**: valida a imagem enviada e solicita extração estruturada via Gemini Vision (`nutrition_ai.py`) antes de existir um `Product`. Não se inventa um produto quando a extração falha.
2. **Coleta de dados (`Product` + `UserProfile`)**: o `NutritionService` prepara o `AnalysisContext` com os dados coletados do produto e do perfil do usuário (`goal`, `allergies`, `restrictions`, `preferences`), além de eventuais `blocking_reasons` informativos (por exemplo, ausência de identificação ou de ingredientes).
   - As antigas regras determinísticas de `food_safety`, `goal_assessment`, `nutrition_observations` e `optional_enrichment` foram removidas do fluxo principal.
   - `Product.food_safety` (`FoodSafetyData`: `ingredients_status`, `allergen_statement`, `cross_contact_statement`, `ingredient_source_text`) permanece apenas como dado bruto coletado e repassado integralmente aos agentes.
3. **Verificação de cache**: o `NutritionWorkflowService` calcula a chave SHA-256 (`build_analysis_cache_key`) incluindo `analysis_flow_version` (`multiagent-v1`), `user_id`, `product` (incluindo `food_safety`), `profile`, `provider`, `model`, `prompt_version` e a topologia da árvore de agentes (`get_tree_topology()`).
   - Um lock em memória por chave evita processamento simultâneo duplicado no mesmo processo.
   - A chave única no PostgreSQL impede linhas de análise duplicadas entre processos; o lock em memória não é uma garantia distribuída contra chamadas externas duplicadas.
4. **Árvore hierárquica de agentes (`OrchestratorAgent`)**:
   - Em caso de *cache miss*, o fluxo aciona o `OrchestratorAgent` (nó raiz da árvore de agentes).
   - Se houver agentes filhos especializados registrados (via `AgentRegistry` ou `add_child`), eles são executados em paralelo (`ThreadPoolExecutor`) antes do pai, produzindo `AgentReport`s agregados em `agent_input.child_reports`.
   - Se não houver agentes filhos registrados, o `OrchestratorAgent` executa a análise diretamente via provedor configurado (Gemini ou `mock` em desenvolvimento/testes).
5. **Retry iterativo com feedback de erro**:
   - Cada agente na árvore executa até `1 + max_retries` tentativas (configurado por `MULTIAGENT_MAX_RETRIES`, padrão `2`, e `MULTIAGENT_TIMEOUT_SECONDS`, padrão `30.0` s).
   - Quando uma tentativa falha (erro de execução, resposta inválida ou falha na validação estrutural), a descrição do erro é adicionada a `feedback_history` e enviada na tentativa seguinte para correção iterativa.
   - Esgotadas as tentativas, é levantada `AgentExecutionError`.
6. **Validação estrutural básica (`validator.py`)**:
   - `validate_analysis_output` verifica apenas a integridade estrutural da saída (`status` válido em `AnalysisStatus`, `summary` não vazio, `reasons` com ao menos um item, `conflicts` compatíveis com `Conflict`, `evidence` como lista de strings e `disclaimer`), removendo cercas markdown quando necessário.
   - A validação é **não invasiva**: não altera decisões semânticas, status ou justificativas produzidas pelo orquestrador.
7. **Persistência e resposta HTTP**:
   - O `AnalysisResult` validado é persistido no PostgreSQL (`database_service.py`), vinculado à captura (`product_captures`) e retornado pela API.

## Associação e compatibilidade

A migração aditiva `20261117000000_link_capture_analysis` cria `request_id`, `analysis_id`, `analysis_origin` e `processing_status` em `product_captures`. **Ela deve ser aplicada por um responsável antes de implantar este backend. Não é executada automaticamente.** Nenhum vínculo é inferido para capturas antigas.

O POST aceita `request_id` opcional (UUID). EAN reserva a tentativa antes da consulta externa e repetições do mesmo UUID/produto retornam a mesma tentativa. `GET /profiles/{id}/captures/requests/{request_id}` consulta somente a tentativa daquele usuário. Estados: `pending`, `completed`, `failed`; capturas legadas sem associação retornam `unlinked`. Uma tentativa não encontrada ainda não comprova que a requisição original terminou.

`analysis_origin` informa `generated` ou `cache`. O histórico usa exclusivamente `analysis_id`, nunca a última análise do produto. As análises legadas continuam em `/history/analyses`; não são apagadas ou atribuídas a capturas novas. O produto no histórico ainda referencia o cadastro do produto, sem snapshot imutável por captura.

Os campos anteriores continuam presentes, e os novos são aditivos. O Android envia um UUID estável durante recriação da tela, reconcilia falhas de rede/5xx ou respostas pendentes por até 6 s, sem reenviar o POST, e mantém resultado não confirmado separado de falha definitiva. Resultados de outras tentativas nunca são usados como substitutos.

## Testes com PostgreSQL

O worker confirma `current_database() = 'nutriIA_test'` antes das gravações. Quando necessário, cria as novas colunas apenas dentro da transação de teste, com rollback de DDL e dados; não executa o arquivo de migração nem altera a tabela de versões Prisma. O teste compara as colunas antes/depois para confirmar o rollback.

`NUTRIIA_AUDIT_REAL_OFF=1` ativa medições explícitas de Ninho/Miojo com OFF real; normalmente OFF/Gemini são simulados. O benchmark não chama Gemini nem modifica produção.
