"""The seam between the stage runner and the stage LLM.

Injected so the stage runner's tests never touch ADK. The ADK implementation
(fresh-session Runner over .pi/agents/<agent>.md) lands with the orchestrator wiring;
importing the pipeline core never requires it.
"""

from typing import Awaitable, Callable

# (agent_name, task_packet) -> raw reply text.
ChildRunner = Callable[[str, str], Awaitable[str]]