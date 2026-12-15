# Decisão — v0019 Integração da equipe Gemini

Montar o registro por instância de serviço. Ativar a árvore somente na
construção padrão com Gemini. Usar o mecanismo existente de execução,
retry e propagação de erros, com análise direta para o mock e para raízes
explicitamente configuradas sem filhos.

A topologia separa o cache direto do multiagente mesmo para instalações
com versão de prompt sobrescrita. Atualizar a versão padrão do prompt de
análise para v0019 para refletir a síntese revisada. O fluxo de persistência
e a camada futura de guardrails permanecem separados.

## Validação

A suíte passou de 171 para 179 testes aprovados, com 1 ignorado em ambas
as execuções. O caminho padrão foi exercitado pela API com Gemini simulado
e sessão de banco em memória, incluindo cache, mapeamento de persistência,
falhas dos cinco nós e isolamento de análises simultâneas.
