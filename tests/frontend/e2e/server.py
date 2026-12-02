import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "backend"))

import app.database as database

database.DB_PATH = Path(os.environ["E2E_DB_PATH"])

from app.services import ai, auth


OWNER_ID = "e2e-diagnostic-owner"
os.environ["PROFILE_OWNER_ID"] = OWNER_ID


def seed_owner():
    database.init_db()
    with database.get_db() as conn:
        conn.execute(
            "INSERT INTO users (id, email, password_hash, created_at) VALUES (?, ?, ?, ?)",
            (OWNER_ID, "e2e-owner@example.test", auth.hash_password("secret123"),
             datetime.now(timezone.utc).isoformat()),
        )


def provider_mode():
    path = os.getenv("E2E_CONTROL_PATH")
    return Path(path).read_text(encoding="utf-8").strip() if path else "normal"


def mock_structured_completion(prompt, schema, system):
    mode = provider_mode()
    if mode == "offline":
        raise ai.AIUnavailable("Тестовая модель недоступна")
    if mode == "invalid":
        return '{"morning":[]}'
    match = re.search(r"Каталог:\n(\[.*?\])\nФормат:", prompt, flags=re.DOTALL)
    if not match:
        raise RuntimeError("AI planner prompt did not contain its catalog")
    catalog = json.loads(match.group(1))

    def pick(category, time_of_day):
        eligible = [
            item for item in catalog
            if item["category"] == category and item["time"] in ("both", time_of_day)
        ]
        if not eligible:
            raise RuntimeError(f"No {category} candidate for {time_of_day}")
        return min(eligible, key=lambda item: item["price"])["id"]

    selection = {
        "morning": [
            {"id": pick(category, "morning"), "reason": "Fits the profile"}
            for category in ("cleanser", "moisturizer", "spf")
        ],
        "evening": [
            {"id": pick(category, "evening"), "reason": "Fits the profile"}
            for category in ("cleanser", "moisturizer")
        ],
        "summary": "Deterministic test proposal",
    }
    return json.dumps(selection)


def mock_chat_reply(*_args):
    if provider_mode() == "offline":
        raise ai.AIUnavailable("Тестовая модель недоступна")
    return "Deterministic E2E answer"


ai.chat_reply = mock_chat_reply
ai.complete_structured = mock_structured_completion

import uvicorn

from app.main import app


if __name__ == "__main__":
    seed_owner()
    uvicorn.run(app, host="127.0.0.1", port=int(os.getenv("E2E_PORT", "8011")), log_level="warning")
