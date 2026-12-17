# Análise multiagente do NutriIA

## Topologia e responsabilidades

Com `NUTRITION_PROVIDER=gemini`, o caminho padrão de `NutritionService`
configura esta árvore:

```text
OrchestratorAgent
└── CriticalAgent
    ├── NutritionAgent
    ├── CompositionAgent
    └── PersonalizationAgent
```

| Agente | Responsabilidade |
| --- | --- |
| Nutricional | Interpretar os valores declarados, preservando unidades, base, porção e lacunas. |
| Composição | Interpretar ingredientes, aditivos, alergênicos declarados ou inferidos e possíveis contatos cruzados. |
| Personalização | Relacionar o produto ao objetivo, alergias, restrições, preferências e condições de saúde declarados. |
| Crítico | Confrontar os relatórios com os dados originais, preservar achados sustentados e registrar divergências e incertezas. |
| Orquestrador | Sintetizar o relatório revisado e o contexto original no `AnalysisResult` final. |

## Registro e execução

`build_specialist_registry()` registra uma fábrica que cria uma subárvore
nova a cada montagem. `build_default_orchestrator(registry=...)` chama
`AgentRegistry.attach_to()`, que acopla o crítico com `add_child()`.
`BaseAgent.add_child()` rejeita ciclos e nomes duplicados entre irmãos.
O registro aceita `LLMCallable` por especialista e a fábrica do orquestrador
aceita outro para a raiz. O serviço também aceita um orquestrador ou um
provedor explicitamente injetado, com prioridade para o orquestrador.

`BaseAgent.run()` executa os filhos diretos em um `ThreadPoolExecutor`
com até oito workers e coleta seus relatórios em ordem de registro.
Os três especialistas executam em paralelo. O crítico executa após os
três, e o orquestrador executa após o crítico. Com `NUTRITION_PROVIDER=mock`
o serviço mantém a análise direta e offline. Qualquer raiz explicitamente
configurada sem filhos continua apta a executar em modo direto.

## Contratos, evidências e privacidade

`AgentInput` fornece `context`, `child_reports`, `attempt`,
`feedback_history` e `metadata`. Os agentes tratam o contexto como somente
leitura e trabalham com projeções dos dados pertinentes ao seu papel.
`AnalysisContext.to_provider_payload()` exclui o ID interno do produto e
limita o perfil a `goal`, `allergies`, `restrictions`, `preferences` e
`health_conditions`.
Os prompts de análise padrão deixam fora nome, e-mail, idade e ID do
usuário. Os cinco campos alimentares e de saúde podem conter dados sensíveis ou
texto livre e são enviados conforme o papel do agente.

`AgentReport` transmite resumo, achados, conflitos, evidências e dados
de origem. Os três especialistas preservam suas fontes em
`raw_data.nutrition`, `raw_data.composition` e `raw_data.personalization`.
O crítico guarda cópias independentes em `raw_data.critical.original_reports`.
O prompt da raiz recebe a revisão, as evidências e as ressalvas, sem
reenviar o arquivo de relatórios originais. O contexto original segue
disponível na síntese. O parser da raiz usa `AnalysisResult.model_validate()`
para a validação estrutural do contrato existente.

## Gemini, novas tentativas e custo

Configure `NUTRITION_PROVIDER=gemini`, `GEMINI_API_KEY` e, se necessário,
`GEMINI_MODEL` no ambiente do backend. O cliente usa
`client.models.generate_content` e pede JSON para os agentes.
`MULTIAGENT_TIMEOUT_SECONDS` é aplicado por chamada, com padrão de 30 s.
`MULTIAGENT_MAX_RETRIES` tem padrão 2, o que permite três tentativas por nó.
`BaseAgent` acumula o erro em `feedback_history`, registra
`attempts_used` e reutiliza os relatórios dos filhos nos retries dos pais.
`AgentExecutionError` interrompe a análise quando as tentativas acabam. A
API retorna 502 genérico para essa falha, e a análise não é persistida.

Uma análise sem cache e sem retries realiza cinco chamadas em três estágios.
A latência do caminho de análise é aproximadamente o maior tempo dos três
especialistas mais os tempos do crítico e da raiz. Com 30 s por chamada,
o orçamento nominal para chamadas é de 90 s sem retries e 270 s com três
tentativas por nó no caminho crítico, além de overhead. Esses valores não
são um prazo global. Com a configuração padrão há até 15 tentativas de
geração por análise, quando todos os nós chegam a executar. A extração de
foto é uma chamada adicional anterior à análise.

Cada cache miss pode disparar três chamadas simultâneas por análise.
Instruções de sistema, contexto e relatórios repetidos elevam o consumo de
tokens em relação ao fluxo direto. O tamanho dos dados e das respostas
determina o custo. A latência e o consumo reais dependem do Gemini e da
carga e não foram medidos nesta integração offline. Um cache hit evita
as cinco chamadas de análise.

## Cache, versionamento e evolução

A chave de cache inclui a topologia em ordem de registro, o provedor, o
modelo, a versão do fluxo e do prompt, o usuário e os dados relevantes do
produto e do perfil. Isso separa a árvore do fluxo direto mesmo com a
mesma versão de prompt. `ANALYSIS_PROMPT_VERSION` tem padrão `v0022`.
Em ambientes que sobrescrevem essa variável, alinhe o valor com a versão
implantada. Atualize a versão quando mudar os prompts especializados ou a
síntese. A invalidação é lógica e preserva os registros anteriores.

A revisão é probabilística e não garante segurança alimentar. O ponto
previsto para os guardrails está em `NutritionWorkflowService.analyze_product()`,
após a síntese e antes da persistência, com tratamento explícito para as
leituras do cache. O [fluxo de análise](ANALYSIS_FLOW.md) descreve os dois
caminhos de cache. Os guardrails (`food-safety-v2`) atuam como pós-processamento
aditivo e não invasivo, validando a ancoragem de conflitos e evidências sem
sobrescrever a decisão da árvore multiagente para `health_conditions`.

## Testes

No ambiente Python do projeto, a partir de `backend`:

```powershell
python -m pytest -q
```

`tests/test_multiagent_pipeline.py` exercita a montagem padrão, o cache,
a persistência, a API, o paralelismo e a falha de cada etapa com Gemini
simulado. Os testes de agentes usam LLMs injetados e verificam contratos
e infraestrutura. A avaliação semântica do modelo requer testes próprios.
