from typing import Any

from pydantic import BaseModel, Field

from app.models.nutrition import AnalysisContext, AnalysisStatus, Conflict


class AgentExecutionError(RuntimeError):
    """Raised when an agent fails after exhausting all configured retries."""

    def __init__(
        self,
        agent_name: str,
        attempts: int,
        errors: list[str],
        message: str | None = None,
    ) -> None:
        self.agent_name = agent_name
        self.attempts = attempts
        self.errors = list(errors)
        detail = "; ".join(self.errors) if self.errors else "unknown error"
        resolved_message = message or (
            f"Agent '{agent_name}' failed after {attempts} attempt(s): {detail}"
        )
        super().__init__(resolved_message)


class AgentValidationError(ValueError):
    """Raised when an agent output fails structural validation."""


class AgentReport(BaseModel):
    """Structured output produced by an agent execution."""

    agent_name: str
    role: str
    status: AnalysisStatus | None = None
    summary: str = ""
    findings: list[str] = Field(default_factory=list)
    conflicts: list[Conflict] = Field(default_factory=list)
    evidence: list[str] = Field(default_factory=list)
    raw_data: dict[str, Any] = Field(default_factory=dict)
    attempts_used: int = Field(default=1, ge=1)


class AgentInput(BaseModel):
    """Structured input passed to an agent on each execution attempt."""

    context: AnalysisContext
    attempt: int = Field(default=1, ge=1)
    feedback_history: list[str] = Field(default_factory=list)
    child_reports: list[AgentReport] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)


class OrchestratorConflict(BaseModel):
    """Conflict entry emitted by the root orchestrator LLM output."""

    term: str
    category: str
    profile_item: str
    evidence: str
    source_excerpt: str = ""


class OrchestratorRawOutput(BaseModel):
    """Raw structured output expected from the root orchestrator."""

    status: AnalysisStatus
    product_name: str | None = None
    summary: str
    reasons: list[str] = Field(default_factory=list)
    conflicts: list[OrchestratorConflict] = Field(default_factory=list)
    evidence: list[str] = Field(default_factory=list)
    disclaimer: str | None = None
