# Decisão — Refinamento semântico v0020

A validação semântica da v0019 ficou incompleta. Os cenários 1 a 3 foram
concluídos com ressalvas. O cenário 4 concluiu apenas a personalização,
e os cenários 5 a 7 ficaram pendentes após falhas de infraestrutura.

| Prompt | Observação na v0019 | Refinamento |
| --- | --- | --- |
| Nutrição | Base por 100 g chamada de porção e nulos com unidades. | Separar referência de porção, representar ausências em texto e exigir referência para classificações. |
| Composição | Associação pouco fundamentada de aveia com glúten. | Exigir suporte específico do produto e separar conhecimento geral, inferência, declaração e possível contato cruzado. |
| Personalização | Certeza excessiva com texto corrompido e proteína descrita como significativa sem referência. | Calibrar certeza e explicitar limitações dos trechos, preservando categorias e conflitos. |
| Crítico | Extrapolações sem contestação, uso de “oficial” sem fonte e certeza pouco delimitada. | Atribuir e contestar erros, revisar terminologia e separar tipos de certeza e lacunas. |
| Orquestrador | Perda de ressalvas e repetição de “oficial” sem fonte. | Levar limitações relevantes à síntese, manter evidências literais e evitar promover inferências a confirmações. |

A versão padrão `v0020` usa a chave existente, que já inclui
`ANALYSIS_PROMPT_VERSION`. Configurações que sobrescrevem a versão precisam
ser alinhadas antes de usar o fluxo com cache. A avaliação offline verifica
contratos, texto e propagação. A eficácia semântica depende de novos testes
com Gemini real.

## Verificação offline

A suíte completa passou de 179 para 185 testes aprovados, com 1 ignorado
nas duas execuções. Os novos casos verificam as instruções e a separação
do cache. O teste de árvore foi ampliado para verificar a propagação
simulada de ressalvas, conflitos e trechos literais até `AnalysisResult`.
