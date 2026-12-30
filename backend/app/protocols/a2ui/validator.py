from app.db.models import A2uiSurface
from app.pipeline.review import UNSPECIFIED
from app.protocols.a2ui.compiler import REVIEW_SUBMIT_ACTION_NAME, SUBMIT_ACTION_NAME


class ActionRejected(ValueError):
    pass


def validate_choice_action(surface: A2uiSurface, action: dict) -> list[str]:
    if action.get("name") != SUBMIT_ACTION_NAME:
        raise ActionRejected(f"unknown action name: {action.get('name')!r}")
    context = action.get("context") or {}
    if context.get("questionId") != surface.question_id:
        raise ActionRejected("questionId does not match the surface")
    selected = context.get("selected")
    if not isinstance(selected, list) or not selected:
        raise ActionRejected("selected must be a non-empty list")
    allowed = {o["value"] for o in surface.options}
    for value in selected:
        if value not in allowed:
            raise ActionRejected(f"selected value not allowed: {value!r}")
    return selected


def resolve_labels(surface: A2uiSurface, selected: list[str]) -> list[str]:
    labels = {o["value"]: o["label"] for o in surface.options}
    return [labels[v] for v in selected]


def validate_review_action(surface: A2uiSurface, action: dict) -> dict[str, str]:
    _reject_action_name(action)
    answers = _answers_of(action)
    expected = _expected_questions(surface)
    normalized = _normalize_answers(expected, answers)
    _reject_missing(expected, normalized)
    return {qid: normalized[qid] for qid in expected}


def _reject_action_name(action: dict) -> None:
    if action.get("name") != REVIEW_SUBMIT_ACTION_NAME:
        raise ActionRejected(f"unknown action name: {action.get('name')!r}")


def _answers_of(action: dict) -> dict:
    answers = (action.get("context") or {}).get("answers")
    if not isinstance(answers, dict):
        raise ActionRejected("context.answers must be an object")
    return answers


def _expected_questions(surface: A2uiSurface) -> dict[str, dict]:
    return {q["question_id"]: q
            for item in (surface.items or [])
            for q in item.get("questions", [])}


def _normalize_answers(expected: dict[str, dict], answers: dict) -> dict[str, str]:
    normalized = {}
    for question_id, value in answers.items():
        if question_id not in expected:
            raise ActionRejected(f"unknown question id: {question_id!r}")
        normalized[question_id] = _single(expected[question_id], question_id, _unwrap(value))
    return normalized


def _unwrap(value):
    if not isinstance(value, list):
        return value
    if len(value) != 1:
        raise ActionRejected(
            f"a mutually exclusive question takes exactly one answer, got {len(value)}")
    return value[0]


def _single(question: dict, question_id: str, value) -> str:
    allowed = set(question["interpretations"]) | {UNSPECIFIED}
    if value not in allowed:
        raise ActionRejected(f"answer not allowed for {question_id}: {value!r}")
    return value


def _reject_missing(expected: dict[str, dict], answers: dict) -> None:
    missing = sorted(set(expected) - set(answers))
    if missing:
        raise ActionRejected(f"missing answers for: {missing}")
