from app.db.models import A2uiSurface
from app.protocols.a2ui.compiler import SUBMIT_ACTION_NAME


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
