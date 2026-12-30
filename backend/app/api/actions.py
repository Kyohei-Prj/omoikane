from fastapi import APIRouter, HTTPException

from app.services.action_service import ActionBody, ActionError, submit_action

router = APIRouter(tags=["actions"])


@router.post("/api/threads/{thread_id}/actions")
async def submit(thread_id: str, body: ActionBody) -> dict:
    try:
        outcome = await submit_action(thread_id, body)
    except ActionError as exc:
        raise HTTPException(exc.status_code, exc.detail) from exc
    return outcome.model_dump()
