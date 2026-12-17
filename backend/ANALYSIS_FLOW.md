# Fluxo multiagente e reconciliação de tentativas

## Fluxo principal de análise

1. **Captura**:
   - **EAN**: consulta o Open Food Facts para montar o `Product` estruturado (nome, marca, ingredientes, tabela nutricional e declarações brutas de segurança alimentar).
   - **Foto do rótulo**: valida a imagem enviada e solicita extração estruturada via Gemini Vision (`nutrition_ai.py`) antes de existir um `Product`. Não se inventa um produto quando a extração falha.
2. **Coleta de dados (`Product` + `UserProfile`)**: o `NutritionService` prepara o `AnalysisContext` com os dados coletados do produto e do perfil do usuário (`goal`, `allergies`, `restrictions`, `preferences`, `health_conditions`), além de eventuais `blocking_reasons` informativos (por exemplo, ausência de identificação ou de ingredientes).
   - As antigas regras determinísticas de `food_safety`, `goal_assessment`, `nutrition_observations` e `optional_enrichment` foram removidas do fluxo principal.
   - `Product.food_safety` (`FoodSafetyData`: `ingredients_status`, `allergen_statement`, `cross_contact_statement`, `ingredient_source_text`) permanece apenas como dado bruto coletado e repassado integralmente aos agentes.
3. **Verificação de cache**: o `NutritionWorkflowService` calcula a chave SHA-256 (`build_analysis_cache_key`) incluindo `analysis_flow_version` (`multiagent-v1`), `user_id`, `product` (incluindo `food_safety`), `profile`, `provider`, `model`, `prompt_version` e a topologia da árvore de agentes (`get_tree_topology()`).
   - Um lock em memória por chave evita processamento simultâneo duplicado no mesmo processo.
   - A chave única no PostgreSQL impede linhas de análise duplicadas entre processos; o lock em memória não é uma garantia distribuída contra chamadas externas duplicadas.
   - A árvore completa gera uma chave diferente da raiz sem filhos. A versão padrão do prompt é `v0022`; alterações dos prompts com a mesma árvore exigem atualizar `ANALYSIS_PROMPT_VERSION`. As linhas antigas continuam disponíveis para histórico.
4. **Árvore hierárquica de agentes (`OrchestratorAgent`)**:
   - Em caso de *cache miss*, o fluxo aciona o `OrchestratorAgent` (nó raiz da árvore de agentes).
   - No serviço padrão com Gemini, nutrição, composição e personalização executam em paralelo via `ThreadPoolExecutor`. O crítico recebe os três relatórios e revisa seus achados à luz do contexto. A raiz recebe a revisão do crítico para a síntese.
   - Com `mock` ou com uma raiz explicitamente montada sem filhos, o orquestrador executa a análise diretamente.
5. **Retry iterativo com feedback de erro**:
   - Cada agente na árvore executa até `1 + max_retries` tentativas (`MULTIAGENT_MAX_RETRIES`, padrão `2`). O timeout de cada chamada Gemini vem de `MULTIAGENT_TIMEOUT_SECONDS` (padrão 30 s).
   - Quando uma tentativa falha (erro de execução, resposta inválida ou falha na validação estrutural), a descrição do erro é adicionada a `feedback_history` e enviada na tentativa seguinte para correção iterativa.
   - Retries do pai reutilizam os relatórios dos filhos. Esgotadas as tentativas, `AgentExecutionError` interrompe o fluxo, e a API devolve HTTP 502 genérico.
6. **Validação estrutural**:
   - A raiz desserializa o JSON e valida o schema com `AnalysisResult.model_validate()`. `BaseAgent._validate_report()` verifica o preenchimento estrutural do relatório. A revisão dos fatos é probabilística.
7. **Persistência e resposta HTTP**:
   - O `AnalysisResult` validado é persistido no PostgreSQL (`database_service.py`), vinculado à captura (`product_captures`) e retornado pela API.

## Ponto de integração dos guardrails

Para análises novas, em `app/services/nutrition_workflow_service.py`,
o ponto é em `NutritionWorkflowService.analyze_product()`, logo após
`result = self.nutrition_service.analyze(product, profile)` e antes da
transação que chama `persist_analysis(...)`. O resultado sintetizado e
os objetos de domínio `product` e `profile` já estão disponíveis ali.

A futura política precisa cobrir tanto o retorno de `_find_cached()`
quanto a leitura após `IntegrityError` por escrita concorrente. Em ambos,
o resultado recuperado deve atender à geração vigente da política ou ser
revalidado antes de vincular a captura e retornar pela API. Incluir a
versão da política em `ANALYSIS_FLOW_VERSION` permite separar as entradas
antigas que não passaram pela validação. Isso preserva o histórico.
A arquitetura multiagente, por si só, não garante segurança alimentar.

## Associação e compatibilidade

A migração aditiva `20261117000000_link_capture_analysis` cria `request_id`, `analysis_id`, `analysis_origin` e `processing_status` em `product_captures`. **Ela deve ser aplicada por um responsável antes de implantar este backend. Não é executada automaticamente.** Nenhum vínculo é inferido para capturas antigas.

O POST aceita `request_id` opcional (UUID). EAN reserva a tentativa antes da consulta externa e repetições do mesmo UUID/produto retornam a mesma tentativa. `GET /profiles/{id}/captures/requests/{request_id}` consulta somente a tentativa daquele usuário. Estados: `pending`, `completed`, `failed`; capturas legadas sem associação retornam `unlinked`. Uma tentativa não encontrada ainda não comprova que a requisição original terminou.

`analysis_origin` informa `generated` ou `cache`. O histórico usa exclusivamente `analysis_id`, nunca a última análise do produto. As análises legadas continuam em `/history/analyses`; não são apagadas ou atribuídas a capturas novas. O produto no histórico ainda referencia o cadastro do produto, sem snapshot imutável por captura.

Os campos anteriores continuam presentes, e os novos são aditivos. O Android envia um UUID estável durante recriação da tela, reconcilia falhas de rede/5xx ou respostas pendentes por até 6 s, sem reenviar o POST, e mantém resultado não confirmado separado de falha definitiva. Resultados de outras tentativas nunca são usados como substitutos.

## Testes com PostgreSQL

O worker confirma `current_database() = 'nutriIA_test'` antes das gravações. Quando necessário, cria as novas colunas apenas dentro da transação de teste, com rollback de DDL e dados; não executa o arquivo de migração nem altera a tabela de versões Prisma. O teste compara as colunas antes/depois para confirmar o rollback.

`NUTRIIA_AUDIT_REAL_OFF=1` ativa medições explícitas de Ninho/Miojo com OFF real; normalmente OFF/Gemini são simulados. O benchmark não chama Gemini nem modifica produção.
