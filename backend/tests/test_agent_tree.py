from __future__ import annotations

import threading

import pytest

from app.agents.base import BaseAgent
from app.agents.registry import AgentRegistry
from app.agents.schemas import AgentExecutionError, AgentInput, AgentReport
from app.models.nutrition import AnalysisContext, AnalysisStatus, Product


def _make_context() -> AnalysisContext:
    return AnalysisContext(
        product=Product(
            name="Biscoito Integral",
            ean="7890000000001",
            ingredients=["farinha de trigo integral", "aveia", "açúcar mascavo"],
            ingredients_text="farinha de trigo integral, aveia, açúcar mascavo",
        ),
        profile={
            "goal": "manutencao",
            "allergies": ["amendoim"],
            "restrictions": ["glúten"],
            "preferences": ["integral"],
        },
    )


class _LeafSpecialist(BaseAgent):
    def __init__(
        self,
        name: str,
        role: str = "Especialista Folha",
        *,
        max_retries: int = 2,
        barrier: threading.Barrier | None = None,
    ) -> None:
        super().__init__(name=name, role=role, max_retries=max_retries)
        self._barrier = barrier

    def _execute(self, agent_input: AgentInput) -> AgentReport:
        if self._barrier is not None:
            self._barrier.wait(timeout=2.0)
        return AgentReport(
            agent_name=self.name,
            role=self.role,
            status=AnalysisStatus.RECOMMENDED,
            summary=f"Relatório do especialista {self.name}",
            findings=[f"Achado de {self.name}"],
            evidence=[f"Evidência de {self.name}"],
        )


class _CoordinatorAgent(BaseAgent):
    def __init__(
        self,
        name: str = "coordinator",
        role: str = "Coordenador",
        *,
        max_retries: int = 2,
        children: list[BaseAgent] | None = None,
    ) -> None:
        super().__init__(name=name, role=role, max_retries=max_retries, children=children)
        self.received_inputs: list[AgentInput] = []

    def _execute(self, agent_input: AgentInput) -> AgentReport:
        self.received_inputs.append(agent_input)
        child_names = [report.agent_name for report in agent_input.child_reports]
        return AgentReport(
            agent_name=self.name,
            role=self.role,
            status=AnalysisStatus.ATTENTION,
            summary=f"Síntese de {len(child_names)} relatório(s): {', '.join(child_names)}",
            findings=[finding for r in agent_input.child_reports for finding in r.findings],
            evidence=[ev for r in agent_input.child_reports for ev in r.evidence],
        )


class _FlakyChildAgent(BaseAgent):
    def __init__(self, name: str = "flaky_child", *, max_retries: int = 2) -> None:
        super().__init__(name=name, role="Especialista Instável", max_retries=max_retries)
        self.recorded_inputs: list[AgentInput] = []

    def _execute(self, agent_input: AgentInput) -> AgentReport:
        self.recorded_inputs.append(agent_input)
        if agent_input.attempt == 1:
            raise ValueError("falha simulada na tentativa 1")
        if agent_input.attempt == 2:
            return AgentReport(agent_name=self.name, role=self.role, summary="   ")
        return AgentReport(
            agent_name=self.name,
            role=self.role,
            status=AnalysisStatus.RECOMMENDED,
            summary="Sucesso após correções",
            findings=["Validação concluída na terceira tentativa"],
        )


class _AlwaysFailingAgent(BaseAgent):
    def __init__(self, name: str = "failing_child", *, max_retries: int = 2) -> None:
        super().__init__(name=name, role="Especialista com Falha Contínua", max_retries=max_retries)
        self.attempt_count = 0

    def _execute(self, agent_input: AgentInput) -> AgentReport:
        self.attempt_count += 1
        raise RuntimeError(f"erro persistente #{agent_input.attempt}")


def test_multi_level_tree_operations_and_topology() -> None:
    leaf = _LeafSpecialist("ingredient_leaf", "Especialista em Ingredientes")
    coordinator = _CoordinatorAgent("safety_coordinator", "Coordenador de Segurança")
    orchestrator = _CoordinatorAgent("root_orchestrator", "Orquestrador Raiz")

    returned = orchestrator.add_child(coordinator)
    assert returned is orchestrator
    coordinator.add_child(leaf)

    assert orchestrator.get_child("safety_coordinator") is coordinator
    assert orchestrator.get_child("ingredient_leaf") is None
    assert coordinator.get_child("ingredient_leaf") is leaf

    assert orchestrator.get_tree_topology() == {
        "name": "root_orchestrator",
        "role": "Orquestrador Raiz",
        "children": [
            {
                "name": "safety_coordinator",
                "role": "Coordenador de Segurança",
                "children": [
                    {
                        "name": "ingredient_leaf",
                        "role": "Especialista em Ingredientes",
                        "children": [],
                    }
                ],
            }
        ],
    }

    assert coordinator.remove_child("ingredient_leaf") is True
    assert coordinator.remove_child("ingredient_leaf") is False
    assert coordinator.get_child("ingredient_leaf") is None
    assert orchestrator.get_tree_topology()["children"][0]["children"] == []


def test_add_child_rejects_self_duplicates_and_cycles() -> None:
    orchestrator = _CoordinatorAgent("orchestrator")
    coordinator = _CoordinatorAgent("coordinator")
    leaf = _LeafSpecialist("leaf")

    with pytest.raises(ValueError, match="itself"):
        orchestrator.add_child(orchestrator)

    orchestrator.add_child(coordinator)
    coordinator.add_child(leaf)

    with pytest.raises(ValueError, match="already has a child"):
        orchestrator.add_child(_CoordinatorAgent("coordinator"))

    with pytest.raises(ValueError, match="cycle"):
        coordinator.add_child(orchestrator)

    with pytest.raises(ValueError, match="cycle"):
        leaf.add_child(orchestrator)


def test_agent_registry_lifecycle_and_attach_to() -> None:
    registry = AgentRegistry()
    instance_agent = _LeafSpecialist("allergen_agent")

    registry.register("allergen", instance_agent)
    registry.register("nutrition", lambda: _LeafSpecialist("nutrition_agent"))

    assert registry.list_names() == ["allergen", "nutrition"]
    assert registry.get("allergen") is instance_agent
    assert isinstance(registry.get("nutrition"), _LeafSpecialist)
    assert registry.get("missing") is None

    with pytest.raises(ValueError, match="already registered"):
        registry.register("allergen", _LeafSpecialist("other"))

    replacement = _LeafSpecialist("allergen_v2")
    registry.register("allergen", replacement, replace=True)
    assert registry.get("allergen") is replacement

    registry.register("temporary", _LeafSpecialist("temp_agent"))
    assert registry.unregister("temporary") is True
    assert registry.unregister("temporary") is False
    assert registry.list_names() == ["allergen", "nutrition"]

    orchestrator = _CoordinatorAgent("orchestrator")
    attached = registry.attach_to(orchestrator)
    assert attached is orchestrator
    assert [child.name for child in orchestrator.children] == [
        "allergen_v2",
        "nutrition_agent",
    ]


def test_parallel_child_execution_and_child_reports_collection() -> None:
    barrier = threading.Barrier(3, timeout=2.0)
    child_a = _LeafSpecialist("child_a", barrier=barrier)
    child_b = _LeafSpecialist("child_b", barrier=barrier)
    child_c = _LeafSpecialist("child_c", barrier=barrier)
    parent = _CoordinatorAgent("parent", children=[child_a, child_b, child_c])

    report = parent.run(_make_context())

    assert len(parent.received_inputs) == 1
    child_reports = parent.received_inputs[0].child_reports
    assert [item.agent_name for item in child_reports] == ["child_a", "child_b", "child_c"]
    assert report.agent_name == "parent"
    assert "child_a, child_b, child_c" in report.summary
    assert len(report.findings) == 3


def test_child_iterative_retry_with_feedback() -> None:
    flaky_child = _FlakyChildAgent("flaky_child", max_retries=2)
    parent = _CoordinatorAgent("parent", children=[flaky_child])

    parent_report = parent.run(_make_context())

    assert len(flaky_child.recorded_inputs) == 3

    attempt_1, attempt_2, attempt_3 = flaky_child.recorded_inputs
    assert attempt_1.attempt == 1
    assert attempt_1.feedback_history == []

    assert attempt_2.attempt == 2
    assert len(attempt_2.feedback_history) == 1
    assert "Tentativa 1 falhou" in attempt_2.feedback_history[0]
    assert "falha simulada na tentativa 1" in attempt_2.feedback_history[0]

    assert attempt_3.attempt == 3
    assert len(attempt_3.feedback_history) == 2
    assert "falha simulada na tentativa 1" in attempt_3.feedback_history[0]
    assert "Tentativa 2 falhou" in attempt_3.feedback_history[1]
    assert "Agent report cannot be empty" in attempt_3.feedback_history[1]

    child_report = parent.received_inputs[0].child_reports[0]
    assert child_report.attempts_used == 3
    assert child_report.summary == "Sucesso após correções"
    assert parent_report.findings == ["Validação concluída na terceira tentativa"]


def test_child_retry_exhaustion_propagates_to_parent() -> None:
    failing_child = _AlwaysFailingAgent("failing_child", max_retries=2)
    parent = _CoordinatorAgent("parent", max_retries=2, children=[failing_child])

    with pytest.raises(AgentExecutionError) as exc_info:
        parent.run(_make_context())

    err = exc_info.value
    assert err.agent_name == "failing_child"
    assert err.attempts == 3
    assert len(err.errors) == 3
    assert "erro persistente #1" in err.errors[0]
    assert "erro persistente #2" in err.errors[1]
    assert "erro persistente #3" in err.errors[2]
    assert failing_child.attempt_count == 3
    assert parent.received_inputs == []
