from collections.abc import Callable

from app.agents.base import BaseAgent

AgentFactory = BaseAgent | Callable[[], BaseAgent]


class AgentRegistry:
    """Registry for managing child agent instances or factories by name."""

    def __init__(self) -> None:
        self._entries: dict[str, AgentFactory] = {}

    def register(
        self,
        name: str,
        agent_or_factory: AgentFactory,
        *,
        replace: bool = False,
    ) -> None:
        """Register an agent instance or factory under a unique name."""
        cleaned_name = name.strip()
        if not cleaned_name:
            raise ValueError("Registry agent name cannot be empty")
        if not replace and cleaned_name in self._entries:
            raise ValueError(f"Agent '{cleaned_name}' is already registered")
        self._entries[cleaned_name] = agent_or_factory

    def unregister(self, name: str) -> bool:
        """Remove an agent entry by name. Returns True if it existed."""
        return self._entries.pop(name, None) is not None

    def get(self, name: str) -> BaseAgent | None:
        """Retrieve a registered agent, instantiating it if stored as a factory."""
        entry = self._entries.get(name)
        if entry is None:
            return None
        return entry if isinstance(entry, BaseAgent) else entry()

    def list_names(self) -> list[str]:
        """Return all registered agent names in registration order."""
        return list(self._entries.keys())

    def build_all(self) -> list[BaseAgent]:
        """Resolve and return all registered agents in registration order."""
        agents: list[BaseAgent] = []
        for entry in self._entries.values():
            agents.append(entry if isinstance(entry, BaseAgent) else entry())
        return agents

    def attach_to(self, orchestrator: BaseAgent) -> BaseAgent:
        """Attach all registered agents as children of the given orchestrator."""
        for agent in self.build_all():
            orchestrator.add_child(agent)
        return orchestrator
