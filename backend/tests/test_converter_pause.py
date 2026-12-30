import asyncio
from types import SimpleNamespace

import pytest

from app.protocols.agui.converter import AWAITING_STATUS, AdkToAguiConverter, RunState


class _Recorder:
    def __init__(self) -> None:
        self.events: list = []

    async def append(self, run_id, event) -> None:
        self.events.append((run_id, event))


def _adk_event(responses: list) -> SimpleNamespace:
    return SimpleNamespace(content=None,
                           get_function_calls=lambda: [],
                           get_function_responses=lambda: responses)


def _feed(monkeypatch, response) -> RunState:
    monkeypatch.setattr("app.protocols.agui.converter.event_log", _Recorder())
    state = RunState(run_id="r1", thread_id="t1")
    asyncio.run(AdkToAguiConverter(state).feed(_adk_event([response])))
    return state


def test_awaiting_status_pauses_the_run_whatever_tool_returned_it(monkeypatch):
    response = SimpleNamespace(id="r1", name="request_approval",
                               response={"status": AWAITING_STATUS, "surface_id": "s1"})
    state = _feed(monkeypatch, response)
    assert state.pause_reason == AWAITING_STATUS
    assert state.pending_surface_id == "s1"


def test_legacy_ask_choice_response_still_pauses(monkeypatch):
    response = SimpleNamespace(id="r2", name="ask_choice",
                               response={"status": AWAITING_STATUS, "surface_id": "s9"})
    state = _feed(monkeypatch, response)
    assert state.pause_reason == AWAITING_STATUS
    assert state.pending_surface_id == "s9"


def test_other_status_values_do_not_pause(monkeypatch):
    response = SimpleNamespace(id="r3", name="generate_report", response={"status": "completed"})
    assert _feed(monkeypatch, response).pause_reason is None


def test_non_dict_response_does_not_pause(monkeypatch):
    response = SimpleNamespace(id="r4", name="run_stage", response="stage_complete")
    assert _feed(monkeypatch, response).pause_reason is None


def test_awaiting_without_surface_id_fails_loudly(monkeypatch):
    response = SimpleNamespace(id="r5", name="request_approval",
                               response={"status": AWAITING_STATUS})
    with pytest.raises(ValueError, match="surface_id"):
        _feed(monkeypatch, response)