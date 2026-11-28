"""Environment-driven configuration."""

from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    slack_bot_token: str
    slack_app_token: str
    llm_api_key: str
    llm_base_url: str = "https://api.openai.com/v1"
    llm_model: str = "gpt-4o-mini"
    db_path: str = "data/memory.sqlite3"
    output_dir: str = "data/outputs"
    max_history_messages: int = 30
    max_tool_rounds: int = 6
    max_document_chars: int = 200_000
    max_upload_bytes: int = 20 * 1024 * 1024

    @classmethod
    def from_env(cls, env: dict[str, str] | None = None) -> "Settings":
        env = dict(os.environ) if env is None else env
        missing = [k for k in ("SLACK_BOT_TOKEN", "SLACK_APP_TOKEN", "LLM_API_KEY") if not env.get(k)]
        if missing:
            raise RuntimeError(f"Missing required environment variables: {', '.join(missing)}")
        return cls(
            slack_bot_token=env["SLACK_BOT_TOKEN"],
            slack_app_token=env["SLACK_APP_TOKEN"],
            llm_api_key=env["LLM_API_KEY"],
            llm_base_url=env.get("LLM_BASE_URL", cls.llm_base_url),
            llm_model=env.get("LLM_MODEL", cls.llm_model),
            db_path=env.get("DB_PATH", cls.db_path),
            output_dir=env.get("OUTPUT_DIR", cls.output_dir),
            max_history_messages=int(env.get("MAX_HISTORY_MESSAGES", cls.max_history_messages)),
            max_tool_rounds=int(env.get("MAX_TOOL_ROUNDS", cls.max_tool_rounds)),
            max_document_chars=int(env.get("MAX_DOCUMENT_CHARS", cls.max_document_chars)),
            max_upload_bytes=int(env.get("MAX_UPLOAD_BYTES", cls.max_upload_bytes)),
        )
