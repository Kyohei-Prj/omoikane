from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings

BACKEND_DIR = Path(__file__).resolve().parents[2]
REPO_ROOT = BACKEND_DIR.parent


class Settings(BaseSettings):
    model_config = {"env_file": BACKEND_DIR / ".env", "extra": "ignore"}

    llm_base_url: str = "http://localhost:9931/v1"
    llm_api_key: str = "local"
    llm_model: str = ""
    llm_timeout_seconds: int = 1800
    db_path: Path = REPO_ROOT / "data" / "chat.db"
    runs_dir: Path = REPO_ROOT / "workspace" / "runs"
    app_name: str = "chat_app"
    user_id: str = "local_user"
    cors_origins: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]
    orchestrator_flow: Literal["runbook", "agenttool", "flexible"] = "runbook"


settings = Settings()
