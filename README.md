# slack-agent-bot

A small Slack bot built with [Bolt for Python](https://slack.dev/bolt-python/) in **Socket Mode** (no public URL needed). It talks to any OpenAI-compatible chat API and lets the model call tools. It is a personal project written in November 2026 as a working example of a Slack agent; it has no users and no production deployment.

## What it does

- **Chats with an LLM agent** when you @mention it in a channel or send it a DM. The model can call tools in a loop (up to `MAX_TOOL_ROUNDS`).
- **Tools available to the model**
  - `web_search`: DuckDuckGo HTML search (best effort; the page format is not an official API and may change).
  - `fetch_url`: fetches a public web page and returns its text. It refuses non-http(s) URLs and private/loopback addresses.
  - `search_documents`: keyword search over files uploaded in the current thread.
  - `generate_report`: builds a `.docx` (python-docx) or `.pptx` (python-pptx) from structured sections.
- **Reads uploaded files** (`.pdf`, `.docx`, `.xlsx`, plus `.txt/.md/.csv/.json/.log`). Text is extracted (pypdf, python-docx, openpyxl), stored in SQLite for that thread, and the agent answers questions from it. PDFs must contain extractable text; there is no OCR.
- **Uploads generated documents back** to the same thread with `files_upload_v2`.
- **Per-thread memory in SQLite.** Conversation turns (including tool calls) and extracted document text are keyed by `channel:thread_ts`. In a DM without a thread, the whole DM is one conversation.

Example prompts: "@Agent Bot summarize the attached PDF in 5 bullets", "what does the Sales sheet say about EMEA?", "turn this into a 4 slide pptx", "search the web for Bolt Socket Mode and give me a docx brief".

## Layout

```
slack_agent_bot/
  app.py        Bolt app, event handlers, file download/upload
  agent.py      LLM loop with tool calling and memory
  tools.py      tool schemas + implementations
  documents.py  PDF/DOCX/XLSX text extraction
  reports.py    .docx / .pptx generation
  memory.py     SQLite thread memory
  config.py     environment settings
manifest.yaml   Slack app manifest
tests/          pytest suite (Slack and LLM clients are mocked)
```

## Setup

### 1. Create the Slack app

1. Go to <https://api.slack.com/apps> > **Create New App** > **From an app manifest**, pick your workspace, and paste `manifest.yaml`.
2. **Install to Workspace** and copy the **Bot User OAuth Token** (`xoxb-...`) from *OAuth & Permissions*.
3. Under *Basic Information* > *App-Level Tokens*, generate a token with the `connections:write` scope (`xapp-...`). This is needed for Socket Mode.
4. Invite the bot to a channel with `/invite @Agent Bot`, or open a DM with it.

Bot scopes in the manifest: `app_mentions:read`, `chat:write`, `files:read` (download uploads), `files:write` (upload reports), `im:history`, `im:read`, `im:write`. Subscribed events: `app_mention`, `message.im`.

### 2. Configure

```bash
cp .env.example .env   # then fill it in
```

| Variable | Required | Default | Meaning |
|---|---|---|---|
| `SLACK_BOT_TOKEN` | yes | | `xoxb-` bot token |
| `SLACK_APP_TOKEN` | yes | | `xapp-` app-level token (Socket Mode) |
| `LLM_API_KEY` | yes | | API key for the LLM endpoint |
| `LLM_BASE_URL` | no | `https://api.openai.com/v1` | Any OpenAI-compatible endpoint |
| `LLM_MODEL` | no | `gpt-4o-mini` | Model name; must support tool calling |
| `DB_PATH` | no | `data/memory.sqlite3` | SQLite file |
| `OUTPUT_DIR` | no | `data/outputs` | Where generated files are written |
| `MAX_HISTORY_MESSAGES` | no | `30` | Messages replayed to the model per request |
| `MAX_TOOL_ROUNDS` | no | `6` | Tool-call iterations per request |
| `MAX_DOCUMENT_CHARS` | no | `200000` | Max extracted text kept per file |
| `MAX_UPLOAD_BYTES` | no | `20971520` | Max accepted upload size |

### 3. Run

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python -m slack_agent_bot
```

Or with Docker (the SQLite file and generated files live in the `/app/data` volume):

```bash
docker build -t slack-agent-bot .
docker run --rm --env-file .env -v slack-agent-data:/app/data slack-agent-bot
```

## Tests

```bash
pip install -r requirements-dev.txt
pytest
```

The tests use fake Slack and LLM clients plus `httpx.MockTransport`, so they need no network or credentials. They cover memory, text extraction for PDF/DOCX/XLSX, `.docx`/`.pptx` generation, tools, the agent's tool-calling loop, and the Slack handlers (mention, DM, file ingestion, report upload). Nothing has been tested against a live Slack workspace or a specific LLM provider in the automated suite.

## Limitations

- Document search is simple keyword scoring, not embeddings.
- Replies are posted when the agent finishes; there is no streaming.
- No queueing or rate-limit handling beyond what Bolt and the SDKs provide; a slow LLM call occupies one Bolt worker thread.
- Memory has no expiry; delete the SQLite file to reset it.
