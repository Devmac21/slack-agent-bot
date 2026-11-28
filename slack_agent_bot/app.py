"""Slack Bolt app (Socket Mode): @mentions, DMs, and file uploads."""

from __future__ import annotations

import logging
import re
from pathlib import Path

import httpx
from slack_bolt import App
from slack_bolt.adapter.socket_mode import SocketModeHandler

from .agent import Agent
from .config import Settings
from .documents import SUPPORTED_EXTENSIONS, UnsupportedFileType, extract_text
from .memory import Memory, thread_key

log = logging.getLogger("slack_agent_bot")

MENTION_RE = re.compile(r"<@[A-Z0-9]+>")


def strip_mentions(text: str) -> str:
    return MENTION_RE.sub("", text or "").strip()


def download_slack_file(url: str, bot_token: str, max_bytes: int, http: httpx.Client | None = None) -> bytes:
    client = http or httpx.Client(timeout=60, follow_redirects=True)
    resp = client.get(url, headers={"Authorization": f"Bearer {bot_token}"})
    resp.raise_for_status()
    if len(resp.content) > max_bytes:
        raise ValueError(f"File is larger than {max_bytes} bytes")
    return resp.content


def ingest_files(files: list[dict], key: str, memory: Memory, settings: Settings,
                 http: httpx.Client | None = None) -> list[str]:
    """Download and extract each uploaded file; return human-readable status lines."""
    notes = []
    for f in files or []:
        name = f.get("name", "file")
        url = f.get("url_private_download") or f.get("url_private")
        if not url:
            notes.append(f"Could not access `{name}`.")
            continue
        try:
            data = download_slack_file(url, settings.slack_bot_token, settings.max_upload_bytes, http)
            text = extract_text(name, data, settings.max_document_chars)
        except UnsupportedFileType:
            notes.append(f"Skipped `{name}`: supported types are {', '.join(sorted(SUPPORTED_EXTENSIONS))}.")
            continue
        except Exception as exc:
            log.exception("Failed to read %s", name)
            notes.append(f"Could not read `{name}`: {exc}")
            continue
        if not text:
            notes.append(f"`{name}` contained no extractable text.")
            continue
        memory.add_document(key, name, text)
        notes.append(f"Read `{name}` ({len(text)} characters).")
    return notes


def handle_message(client, channel: str, thread_ts: str | None, text: str, files: list[dict],
                   agent: Agent, memory: Memory, settings: Settings, http: httpx.Client | None = None) -> None:
    """Process one Slack message. `thread_ts=None` means a top-level DM (memory spans the whole DM)."""
    key = thread_key(channel, thread_ts or "dm")
    reply = {"thread_ts": thread_ts} if thread_ts else {}
    notes = ingest_files(files, key, memory, settings, http)
    prompt = strip_mentions(text)
    if notes:
        prompt = (prompt + "\n\n" if prompt else "") + "[Uploaded files: " + " ".join(notes) + "]"
    if not prompt:
        return
    try:
        result = agent.run(key, prompt)
    except Exception:
        log.exception("Agent failed")
        client.chat_postMessage(channel=channel, text="Sorry, something went wrong while talking to the model.", **reply)
        return
    client.chat_postMessage(channel=channel, text=result.text, **reply)
    for path in result.files:
        client.files_upload_v2(
            channel=channel,
            **reply,
            file=str(Path(path)),
            filename=Path(path).name,
            title=Path(path).stem,
        )


def create_app(settings: Settings, agent: Agent, memory: Memory) -> App:
    app = App(token=settings.slack_bot_token)

    @app.event("app_mention")
    def on_mention(event, client):
        thread_ts = event.get("thread_ts") or event["ts"]
        handle_message(client, event["channel"], thread_ts, event.get("text", ""),
                       event.get("files", []), agent, memory, settings)

    @app.event("message")
    def on_message(event, client):
        # Only direct messages; channel messages reach the bot through @mentions.
        if event.get("channel_type") != "im" or event.get("bot_id"):
            return
        if event.get("subtype") not in (None, "file_share"):
            return
        handle_message(client, event["channel"], event.get("thread_ts"), event.get("text", ""),
                       event.get("files", []), agent, memory, settings)

    return app


def main() -> None:
    from dotenv import load_dotenv
    from openai import OpenAI

    load_dotenv()
    logging.basicConfig(level=logging.INFO)
    settings = Settings.from_env()
    memory = Memory(settings.db_path)
    llm = OpenAI(api_key=settings.llm_api_key, base_url=settings.llm_base_url)
    agent = Agent(llm, settings.llm_model, memory, settings.output_dir,
                  settings.max_history_messages, settings.max_tool_rounds)
    app = create_app(settings, agent, memory)
    SocketModeHandler(app, settings.slack_app_token).start()


if __name__ == "__main__":
    main()
