from __future__ import annotations

from abc import ABC, abstractmethod
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from app.agents.schemas import (
    AgentExecutionError,
    AgentInput,
    AgentReport,
    AgentValidationError,
)
from app.config.settings import get_settings
from app.models.nutrition import AnalysisContext


class BaseAgent(ABC):
    """Abstract base class for hierarchical agents with parallel child execution and retries."""

    def __init__(
        self,
        name: str,
        role: str,
        description: str = "",
        max_retries: int | None = None,
        children: list[BaseAgent] | None = None,
    ) -> None:
        cleaned_name = name.strip()
        cleaned_role = role.strip()
        if not cleaned_name:
            raise ValueError("Agent name cannot be empty")
        if not cleaned_role:
            raise ValueError("Agent role cannot be empty")

        resolved_retries = (
            getattr(get_settings(), "multiagent_max_retries", 2)
            if max_retries is None
            else max_retries
        )
        if resolved_retries < 0:
            raise ValueError("max_retries must be >= 0")

        self.name = cleaned_name
        self.role = cleaned_role
        self.description = description
        self.max_retries = resolved_retries
        self.children: list[BaseAgent] = []

        if children:
            for child in children:
                self.add_child(child)

    def _contains_agent(self, root: BaseAgent, target: BaseAgent) -> bool:
        if root is target:
            return True
        return any(self._contains_agent(child, target) for child in root.children)

    def add_child(self, agent: BaseAgent) -> BaseAgent:
        """Attach a child agent, rejecting duplicates and cycles. Returns self for chaining."""
        if agent is self:
            raise ValueError(f"Agent '{self.name}' cannot be added as a child of itself")
        if self._contains_agent(agent, self):
            raise ValueError(
                f"Adding '{agent.name}' under '{self.name}' would create a cycle"
            )
        if any(existing.name == agent.name for existing in self.children):
            raise ValueError(
                f"Agent '{self.name}' already has a child named '{agent.name}'"
            )
        self.children.append(agent)
        return self

    def remove_child(self, name: str) -> bool:
        """Remove a direct child agent by name. Returns True if found and removed."""
        for index, child in enumerate(self.children):
            if child.name == name:
                del self.children[index]
                return True
        return False

    def get_child(self, name: str) -> BaseAgent | None:
        """Return a direct child agent by name, or None if not present."""
        for child in self.children:
            if child.name == name:
                return child
        return None

    def get_tree_topology(self) -> dict[str, Any]:
        """Return a deterministic dictionary describing the agent subtree topology."""
        return {
            "name": self.name,
            "role": self.role,
            "children": [child.get_tree_topology() for child in self.children],
        }

    @abstractmethod
    def _execute(self, agent_input: AgentInput) -> AgentReport:
        """Execute this agent's core logic for a single attempt."""

    def _validate_report(self, report: AgentReport) -> None:
        """Validate structural completeness of an agent report."""
        if not report.agent_name or not report.agent_name.strip():
            raise AgentValidationError("Agent report must include a non-empty agent_name")
        if (
            not report.summary.strip()
            and not report.findings
            and not report.conflicts
            and not report.raw_data
        ):
            raise AgentValidationError("Agent report cannot be empty")

    def _run_children(
        self,
        context: AnalysisContext,
        metadata: dict[str, Any] | None,
    ) -> list[AgentReport]:
        if not self.children:
            return []
        max_workers = min(len(self.children), 8)
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            futures = [
                executor.submit(child.run, context, metadata=metadata)
                for child in self.children
            ]
            return [future.result() for future in futures]

    def run(
        self,
        context: AnalysisContext,
        *,
        metadata: dict[str, Any] | None = None,
    ) -> AgentReport:
        """Run child agents in parallel, then execute this agent with retry and feedback."""
        child_reports = self._run_children(context, metadata)
        feedback_history: list[str] = []
        total_attempts = 1 + self.max_retries

        for attempt in range(1, total_attempts + 1):
            agent_input = AgentInput(
                context=context,
                attempt=attempt,
                feedback_history=list(feedback_history),
                child_reports=child_reports,
                metadata=dict(metadata) if metadata else {},
            )
            try:
                report = self._execute(agent_input)
                report.attempts_used = attempt
                self._validate_report(report)
                return report
            except Exception as exc:
                feedback_history.append(f"Tentativa {attempt} falhou: {exc}")

        raise AgentExecutionError(
            agent_name=self.name,
            attempts=total_attempts,
            errors=feedback_history,
        )
