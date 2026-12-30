from app.pipeline.review import UNSPECIFIED

BASIC_CATALOG_ID = "https://a2ui.org/specification/v1_0/catalogs/basic/catalog.json"
SUBMIT_ACTION_NAME = "submit_choice"
REVIEW_SUBMIT_ACTION_NAME = "submit_review"
UNSPECIFIED_OPTION = {"label": "Unspecified (no constraint)", "value": UNSPECIFIED}


def compile_choice_surface(
    surface_id: str, question_id: str, question: str, options: list[dict]
) -> list[dict]:
    return [
        {"version": "1.0", "createSurface": {"surfaceId": surface_id, "catalogId": BASIC_CATALOG_ID}},
        {
            "version": "1.0",
            "updateComponents": {"surfaceId": surface_id, "components": _choice_components(question, options, question_id)},
        },
        {
            "version": "1.0",
            "updateDataModel": {"surfaceId": surface_id, "path": "/", "value": {"selected": [], "questionId": question_id}},
        },
    ]


def _choice_components(question: str, options: list[dict], question_id: str) -> list[dict]:
    return [
        {"id": "root", "component": "Column", "children": ["title", "choices", "submit"]},
        {"id": "title", "component": "Text", "text": question},
        {
            "id": "choices",
            "component": "ChoicePicker",
            "options": [{"label": o["label"], "value": o["value"]} for o in options],
            "value": {"@path": "/selected"},
            "variant": "mutuallyExclusive",
        },
        {
            "id": "submit",
            "component": "Button",
            "child": "submit_label",
            "variant": "primary",
            "action": {
                "event": {
                    "name": SUBMIT_ACTION_NAME,
                    "context": {"questionId": question_id, "selected": {"@path": "/selected"}},
                }
            },
        },
        {"id": "submit_label", "component": "Text", "text": "Submit"},
    ]


def compile_review_surface(surface_id: str, items: list[dict]) -> list[dict]:
    return [
        {"version": "1.0", "createSurface": {"surfaceId": surface_id, "catalogId": BASIC_CATALOG_ID}},
        {
            "version": "1.0",
            "updateComponents": {"surfaceId": surface_id, "components": _review_components(items)},
        },
        {
            "version": "1.0",
            "updateDataModel": {"surfaceId": surface_id, "path": "/", "value": {"answers": {}}},
        },
    ]


def _review_components(items: list[dict]) -> list[dict]:
    components = [{"id": "root", "component": "Column",
                   "children": [f"item_{i}" for i in range(len(items))] + ["submit"]}]
    for i, item in enumerate(items):
        components += _item_components(item, i)
    label = {"id": "submit_label", "component": "Text", "text": "Approve"}
    return components + [_review_submit(), label]


def _item_components(item: dict, i: int) -> list[dict]:
    children = [f"summary_{i}"]
    for j in range(len(item["questions"])):
        children += [f"question_{i}_{j}", f"picker_{i}_{j}"]
    header = {"id": f"item_{i}", "component": "Column", "children": children}
    summary = {"id": f"summary_{i}", "component": "Text",
               "text": f"[{item['status']}] {item['summary']}"}
    questions = [c for j, q in enumerate(item["questions"]) for c in _question_components(q, i, j)]
    return [header, summary] + questions


def _question_components(question: dict, i: int, j: int) -> list[dict]:
    return [
        {"id": f"question_{i}_{j}", "component": "Text", "text": question["question"]},
        {
            "id": f"picker_{i}_{j}",
            "component": "ChoicePicker",
            "options": [{"label": v, "value": v} for v in question["interpretations"]]
            + [UNSPECIFIED_OPTION],
            "value": {"@path": f"/answers/{question['question_id']}"},
            "variant": "mutuallyExclusive",
        },
    ]


def _review_submit() -> dict:
    return {
        "id": "submit",
        "component": "Button",
        "child": "submit_label",
        "variant": "primary",
        "action": {
            "event": {
                "name": REVIEW_SUBMIT_ACTION_NAME,
                "context": {"answers": {"@path": "/answers"}},
            }
        },
    }
