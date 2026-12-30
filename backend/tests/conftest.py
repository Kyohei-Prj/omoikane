import os
import tempfile
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="omoikane-backend-tests-"))
os.environ["DB_PATH"] = str(_TMP / "chat.db")
os.environ["RUNS_DIR"] = str(_TMP / "runs")

import asyncio

import pytest

from app.db.database import init_db


@pytest.fixture(scope="session", autouse=True)
def _database():
    asyncio.run(init_db())