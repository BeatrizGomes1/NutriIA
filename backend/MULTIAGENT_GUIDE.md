# Guia de Extensão Multiagente (NutriIA Backend)

Este guia explica como funciona a arquitetura hierárquica de agentes do backend do NutriIA e como criar, registrar e testar novos agentes especialistas sem alterar o fluxo principal de captura e persistência.

---

## 1. Arquitetura em Árvore

A análise nutricional é executada por uma árvore de agentes onde cada nó herda de `BaseAgent` (`app/agents/base.py`):

- **`BaseAgent`**: classe abstrata que implementa a execução recursiva da árvore:
  1. Executa todos os `children` diretos em paralelo usando `ThreadPoolExecutor` (até 8 workers simultâneos).
  2. Coleta os `AgentReport` retornados pelos filhos.
  3. Executa o método `_execute(agent_input: AgentInput) -> AgentReport` do próprio agente, com suporte a *retry* iterativo e histórico de erros (`feedback_history`).
  4. Valida estruturalmente o `AgentReport` retornado via `_validate_report` (exige `agent_name` não vazio e ao menos um campo preenchido entre `summary`, `findings`, `conflicts` ou `raw_data`).
  5. Impede ciclos e nomes duplicados entre irmãos (`add_child`), além de expor `get_tree_topology()` para serialização determinística da árvore.

- **`OrchestratorAgent`**: nó raiz da árvore de agentes.
  - Recebe o `AnalysisContext` e os `child_reports` produzidos pelos agentes filhos (caso existam).
  - Sintetiza a decisão final (`AnalysisResult`) usando o provedor configurado (`gemini` ou `mock`) e passa pela validação estrutural não invasiva em `app/agents/validator.py` (`validate_analysis_output`).
  - Quando não há agentes filhos registrados, o `OrchestratorAgent` analisa diretamente o `AnalysisContext`.

- **`AgentRegistry`** (`app/agents/registry.py`): catálogo central para registrar instâncias ou *factories* (`Callable[[], BaseAgent]`) de agentes especialistas por nome e acoplá-los ao orquestrador via `registry.attach_to(orchestrator)`.

- **`AgentInput`** (`app/agents/schemas.py`): objeto imutável/estruturado passado a cada tentativa de `_execute`:
  - `context: AnalysisContext` — contém `product` (`Product`, incluindo `product.food_safety`), `profile` (`goal`, `allergies`, `restrictions`, `preferences`) e `blocking_reasons`.
  - `attempt: int` — número da tentativa atual (começa em `1`).
  - `feedback_history: list[str]` — lista com as mensagens de erro das tentativas anteriores (`"Tentativa 1 falhou: ..."`).
  - `child_reports: list[AgentReport]` — relatórios retornados pelos filhos diretos deste agente.
  - `metadata: dict[str, Any]` — metadados extras propagados na execução.

- **`AgentReport`** (`app/agents/schemas.py`): saída estruturada de qualquer agente:
  - `agent_name: str`
  - `role: str`
  - `status: AnalysisStatus | None = None`
  - `summary: str = ""`
  - `findings: list[str] = []`
  - `conflicts: list[Conflict] = []`
  - `evidence: list[str] = []`
  - `raw_data: dict[str, Any] = {}`
  - `attempts_used: int = 1` (preenchido automaticamente por `BaseAgent.run`)

---

## 2. Passo a Passo: Criando um Novo Agente Especialista

Abaixo está um exemplo completo de um agente especialista em alergênicos (`AllergenAgent`) que inspeciona os ingredientes e `product.food_safety`, trata `feedback_history` para retries iterativos e pode ser acoplado ao `OrchestratorAgent`.

### Passo 1: Implementar a subclasse de `BaseAgent`

Crie um arquivo em `backend/app/agents/` (por exemplo, `backend/app/agents/allergen_agent.py`):

```python
from __future__ import annotations

from app.agents.base import BaseAgent
from app.agents.schemas import AgentInput, AgentReport, AgentValidationError
from app.models.nutrition import AnalysisStatus, Conflict


class AllergenAgent(BaseAgent):
    """Agente especialista na identificação de alergênicos e contaminação cruzada."""

    def __init__(self, max_retries: int | None = None) -> None:
        super().__init__(
            name="allergen_specialist",
            role="Especialista em alergênicos e contaminação cruzada",
            description="Analisa ingredientes e declarações de alergênicos em relação ao perfil.",
            max_retries=max_retries,
        )

    def _execute(self, agent_input: AgentInput) -> AgentReport:
        product = agent_input.context.product
        allergies: list[str] = agent_input.context.profile.get("allergies", [])

        # Em tentativas subsequentes (attempt > 1), use feedback_history para ajustar
        # o comportamento (por exemplo, incluir instruções extras no prompt de LLM
        # ou aplicar fallback estrutural).
        if agent_input.feedback_history:
            last_error = agent_input.feedback_history[-1]
            # Exemplo: se você chama um LLM, anexe `last_error` ao prompt para
            # corrigir formatação JSON ou campos ausentes na nova tentativa.
            _ = last_error

        ingredients_text = product.ingredient_text().lower()
        allergen_stmt = (product.food_safety.allergen_statement or "").lower()
        cross_stmt = (product.food_safety.cross_contact_statement or "").lower()

        if not allergies:
            return AgentReport(
                agent_name=self.name,
                role=self.role,
                summary="Usuário não possui alergias cadastradas.",
                findings=["Nenhuma restrição de alergênicos configurada no perfil."],
            )

        conflicts: list[Conflict] = []
        findings: list[str] = []
        evidence: list[str] = []

        for allergy in allergies:
            term = allergy.strip().lower()
            if not term:
                continue
            if term in ingredients_text or term in allergen_stmt:
                excerpt = product.food_safety.allergen_statement or product.ingredient_text()
                conflicts.append(
                    Conflict(
                        term=allergy,
                        category="allergy",
                        profile_item=allergy,
                        evidence=f"Presença direta ou declarada de '{allergy}'.",
                        source_excerpt=excerpt[:200],
                    )
                )
                evidence.append(f"Alergênico encontrado: {allergy}")
            elif term in cross_stmt:
                findings.append(f"Possível contaminação cruzada para '{allergy}'.")
                evidence.append(cross_stmt)

        if not conflicts and not findings:
            findings.append("Nenhum conflito direto encontrado nos dados coletados.")

        status = (
            AnalysisStatus.NOT_RECOMMENDED
            if conflicts
            else AnalysisStatus.ATTENTION if findings else AnalysisStatus.RECOMMENDED
        )

        # Se algum invariante interno não for atendido, levantar AgentValidationError
        # dispara o mecanismo de retry com feedback_history automaticamente.
        if not findings and not conflicts:
            raise AgentValidationError("Relatório sem achados ou conflitos.")

        return AgentReport(
            agent_name=self.name,
            role=self.role,
            status=status,
            summary=f"Verificação de alergênicos concluída ({len(conflicts)} conflito(s)).",
            findings=findings,
            conflicts=conflicts,
            evidence=evidence,
            raw_data={"allergies_checked": allergies},
        )
```

### Passo 2: Registrar como filho do `OrchestratorAgent` (ou em subárvore)

Você pode registrar agentes via `AgentRegistry` ou anexá-los diretamente com `add_child`:

```python
from app.agents.registry import AgentRegistry

registry = AgentRegistry()
registry.register("allergen_specialist", AllergenAgent)

# Ao montar o OrchestratorAgent:
registry.attach_to(orchestrator)
```

#### Subárvores aninhadas

Qualquer agente filho também pode ter seus próprios filhos. Por exemplo, um `NutritionEvaluatorAgent` pode agregar `MacroAgent` e `SodiumAgent`:

```python
nutrition_evaluator.add_child(MacroAgent()).add_child(SodiumAgent())
orchestrator.add_child(nutrition_evaluator)
```

Quando `orchestrator.run(context)` é chamado:
1. `AllergenAgent` e `NutritionEvaluatorAgent` rodam em paralelo.
2. Dentro de `NutritionEvaluatorAgent`, `MacroAgent` e `SodiumAgent` rodam em paralelo e entregam seus `AgentReport`s no `agent_input.child_reports` de `NutritionEvaluatorAgent`.
3. `OrchestratorAgent` recebe os relatórios de seus filhos diretos em `agent_input.child_reports` e consolida o resultado final.

> **Nota:** `BaseAgent.add_child` rejeita auto-referência, ciclos na árvore e dois filhos diretos com o mesmo `name`.

---

## 3. Retries, `max_retries` e `AgentExecutionError`

O controle de falhas e reexecuções é feito diretamente em `BaseAgent.run`:

- **Configuração de tentativas**:
  - Por padrão, `max_retries` vem de `get_settings().multiagent_max_retries` (variável de ambiente `MULTIAGENT_MAX_RETRIES`, padrão `2`, intervalo permitido `0..10`).
  - Você pode sobrescrever por agente passando `max_retries=...` no `__init__`.
  - O total de execuções possíveis é `1 + self.max_retries`.
- **Fluxo de retry com feedback**:
  - A cada exceção levantada em `_execute(...)` ou `_validate_report(...)`, `BaseAgent.run` captura a exceção e adiciona `"Tentativa {attempt} falhou: {exc}"` em `feedback_history`.
  - Na tentativa seguinte, `agent_input.attempt` é incrementado e `agent_input.feedback_history` contém todo o histórico acumulado, permitindo que agentes baseados em LLM corrijam JSON malformado, campos obrigatórios ausentes ou violações de schema.
- **`AgentExecutionError`**:
  - Se todas as `1 + max_retries` tentativas falharem, `BaseAgent.run` levanta `AgentExecutionError(agent_name, attempts, errors)`.
  - Se um agente filho falhar definitivamente, o `ThreadPoolExecutor` propaga a `AgentExecutionError` para o agente pai.

---

## 4. Invalidação Automática de Cache

O `NutritionWorkflowService` utiliza `build_analysis_cache_key` para gerar o hash SHA-256 da chave de cache no PostgreSQL.

A topologia completa da árvore de agentes — obtida por `orchestrator.get_tree_topology()` — faz parte do payload da chave de cache, junto com `analysis_flow_version` (`multiagent-v1`), `provider`, `model`, `prompt_version`, `product` e `profile`:

```python
{
    "name": "orchestrator",
    "role": "...",
    "children": [
        {"name": "allergen_specialist", "role": "...", "children": []}
    ]
}
```

**Na prática:** sempre que você adicionar, remover, renomear ou reorganizar agentes na árvore, `get_tree_topology()` muda automaticamente, garantindo que análises antigas em cache não sejam reutilizadas para uma nova composição de agentes.
