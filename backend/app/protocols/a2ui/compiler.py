BASIC_CATALOG_ID = "https://a2ui.org/specification/v1_0/catalogs/basic/catalog.json"
SUBMIT_ACTION_NAME = "submit_choice"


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
