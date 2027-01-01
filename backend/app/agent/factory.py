from google.adk.agents import Agent

from app.agent import agenttool, flexible
from app.agent.model import build_model
from app.agent.prompts import ORCHESTRATOR_PROMPT
from app.agent.tools import make_audit, make_pipeline_tools
from app.core.config import settings
from app.protocols.agui.converter import RunState

AGENT_NAME = "pipeline_orchestrator"


def build_agent(state: RunState) -> Agent:
    if settings.orchestrator_flow == "agenttool":
        return Agent(
            name=AGENT_NAME,
            model=build_model(),
            instruction=agenttool.AGENTTOOL_PROMPT,
            tools=agenttool.make_agenttool_tools(state),
            after_tool_callback=make_audit(state),
        )
    if settings.orchestrator_flow == "flexible":
        return Agent(
            name=AGENT_NAME,
            model=build_model(),
            instruction=flexible.FLEXIBLE_PROMPT,
            tools=flexible.make_flexible_tools(state),
            after_tool_callback=make_audit(state),
        )
    return Agent(
        name=AGENT_NAME,
        model=build_model(),
        instruction=ORCHESTRATOR_PROMPT,
        tools=make_pipeline_tools(state),
        after_tool_callback=make_audit(state),
    )
