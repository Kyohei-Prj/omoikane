from google.adk.agents import Agent

from app.agent.model import build_model
from app.agent.prompts import ORCHESTRATOR_PROMPT
from app.agent.tools import make_audit, make_pipeline_tools
from app.protocols.agui.converter import RunState

AGENT_NAME = "pipeline_orchestrator"


def build_agent(state: RunState) -> Agent:
    return Agent(
        name=AGENT_NAME,
        model=build_model(),
        instruction=ORCHESTRATOR_PROMPT,
        tools=make_pipeline_tools(state),
        after_tool_callback=make_audit(state),
    )
