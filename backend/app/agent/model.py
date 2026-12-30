import httpx
from google.adk.models.lite_llm import LiteLlm

from app.core.config import settings

_resolved_model_id: str | None = None


async def resolve_model_id() -> str:
    global _resolved_model_id
    if settings.llm_model:
        return settings.llm_model
    if _resolved_model_id is None:
        _resolved_model_id = await _fetch_first_model()
    return _resolved_model_id


def current_model_id() -> str:
    return _resolved_model_id or settings.llm_model


def build_model() -> LiteLlm:
    return LiteLlm(
        model=f"openai/{current_model_id()}",
        api_base=settings.llm_base_url,
        api_key=settings.llm_api_key,
    )


async def _fetch_first_model() -> str:
    async with httpx.AsyncClient(timeout=10) as client:
        response = await client.get(f"{settings.llm_base_url}/models")
        response.raise_for_status()
        return response.json()["data"][0]["id"]
