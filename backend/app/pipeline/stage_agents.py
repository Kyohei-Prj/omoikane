"""The stage-LLM seam: one fresh-context ADK Runner per invocation.

A fresh InMemorySessionService created inside the call is the fresh-context
guarantee: no other actor can write to that session, and the task packet never
passes through the orchestrator's context.
"""

import re

from google.adk.agents import Agent, RunConfig
from google.adk.agents.run_config import StreamingMode
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.genai import types

from app.agent.model import build_model
from app.core.config import settings
from app.pipeline.scripts import OMOIKANE_ROOT

MAX_PACKET_CHARS = 400_000
_FRONTMATTER = re.compile(r"\A---\n.*?\n---\n", re.S)
_SKILLS_LINE = re.compile(r"^skills:\s*(.+)$", re.M)


class PacketTooLarge(RuntimeError):
    pass


def build_stage_agent(agent_name: str) -> Agent:
    return Agent(name=agent_name.replace("-", "_"), model=build_model(),
                 instruction=_instruction(agent_name))


def _instruction(agent_name: str) -> str:
    path = OMOIKANE_ROOT / ".pi" / "agents" / f"{agent_name}.md"
    raw = path.read_text(encoding="utf-8")
    return _FRONTMATTER.sub("", raw) + _declared_skills(raw)


def _declared_skills(frontmatter: str) -> str:
    match = _SKILLS_LINE.search(frontmatter)
    if match is None:
        return ""
    return "".join(_skill(name.strip()) for name in match.group(1).split(","))


def _skill(name: str) -> str:
    path = OMOIKANE_ROOT / ".pi" / "skills" / name / "SKILL.md"
    return "\n\n" + _FRONTMATTER.sub("", path.read_text(encoding="utf-8"))


async def run_stage_agent(agent_name: str, task_packet: str) -> str:
    if len(task_packet) > MAX_PACKET_CHARS:
        raise PacketTooLarge(
            f"task packet is {len(task_packet)} chars; limit is {MAX_PACKET_CHARS}")
    service = InMemorySessionService()
    session = await service.create_session(app_name=settings.app_name, user_id=settings.user_id)
    runner = Runner(agent=build_stage_agent(agent_name), app_name=settings.app_name,
                    session_service=service)
    return await _collect_reply(runner, session.id, task_packet)


async def _collect_reply(runner: Runner, session_id: str, task_packet: str) -> str:
    message = types.Content(role="user", parts=[types.Part.from_text(text=task_packet)])
    reply = ""
    events = runner.run_async(user_id=settings.user_id, session_id=session_id, new_message=message,
                              run_config=_run_config())
    async for event in events:
        reply += _visible_text(event)
    return reply


def _run_config() -> RunConfig:
    # The design stage emits a full ontology plus axiom ledger in one completion;
    # the OpenAI SDK default of 600s is too short for it on a loaded server.
    return RunConfig(streaming_mode=StreamingMode.NONE,
                     http_options=types.HttpOptions(
                         timeout=settings.llm_timeout_seconds * 1000))


def _visible_text(event) -> str:
    if event.partial or not event.content:
        return ""
    return "".join(part.text for part in event.content.parts
                   if part.text and not getattr(part, "thought", False))
