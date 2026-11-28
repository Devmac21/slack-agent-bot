from unittest.mock import MagicMock

import httpx
import pytest

from slack_agent_bot.agent import Agent
from slack_agent_bot.app import create_app, download_slack_file, handle_message, strip_mentions
from slack_agent_bot.config import Settings
from slack_agent_bot.memory import thread_key

from conftest import FakeLLM, make_response


def http_returning(content):
    return httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(200, content=content)))


def build(memory, settings, responses):
    llm = FakeLLM(responses)
    return Agent(llm, "m", memory, settings.output_dir), llm


def test_strip_mentions():
    assert strip_mentions("<@U123> summarize this") == "summarize this"


def test_settings_from_env():
    s = Settings.from_env({"SLACK_BOT_TOKEN": "a", "SLACK_APP_TOKEN": "b", "LLM_API_KEY": "c",
                           "LLM_MODEL": "llama3", "LLM_BASE_URL": "http://localhost:11434/v1"})
    assert s.llm_model == "llama3" and s.llm_base_url == "http://localhost:11434/v1"
    with pytest.raises(RuntimeError, match="SLACK_BOT_TOKEN"):
        Settings.from_env({})


def test_download_sends_bearer_and_enforces_limit():
    seen = {}

    def handler(req):
        seen["auth"] = req.headers["authorization"]
        return httpx.Response(200, content=b"12345")

    client = httpx.Client(transport=httpx.MockTransport(handler))
    assert download_slack_file("https://files.slack.com/x", "xoxb-1", 10, client) == b"12345"
    assert seen["auth"] == "Bearer xoxb-1"
    with pytest.raises(ValueError):
        download_slack_file("https://files.slack.com/x", "xoxb-1", 3, client)


def test_mention_replies_in_thread(memory, settings):
    agent, llm = build(memory, settings, [make_response("Hello there")])
    slack = MagicMock()
    handle_message(slack, "C1", "100.1", "<@U1> hi", [], agent, memory, settings)
    slack.chat_postMessage.assert_called_once_with(channel="C1", text="Hello there", thread_ts="100.1")
    assert llm.requests[0]["messages"][-1]["content"] == "hi"
    slack.files_upload_v2.assert_not_called()


def test_dm_reply_is_top_level_and_remembered(memory, settings):
    agent, llm = build(memory, settings, [make_response("one"), make_response("two")])
    slack = MagicMock()
    handle_message(slack, "D1", None, "first", [], agent, memory, settings)
    handle_message(slack, "D1", None, "second", [], agent, memory, settings)
    slack.chat_postMessage.assert_called_with(channel="D1", text="two")
    assert len(llm.requests[1]["messages"]) == 4  # system, user, assistant, user


def test_file_upload_is_ingested_and_searchable(memory, settings, docx_bytes):
    agent, llm = build(memory, settings, [make_response("ok")])
    slack = MagicMock()
    files = [{"name": "plan.docx", "url_private_download": "https://files.slack.com/plan.docx"}]
    handle_message(slack, "C1", "1.1", "<@U1> what is the launch date?", files, agent, memory, settings,
                   http=http_returning(docx_bytes))
    docs = memory.get_documents(thread_key("C1", "1.1"))
    assert docs[0][0] == "plan.docx" and "March 3" in docs[0][1]
    assert "Read `plan.docx`" in llm.requests[0]["messages"][-1]["content"]


def test_unsupported_file_is_reported_not_fatal(memory, settings):
    agent, llm = build(memory, settings, [make_response("ok")])
    files = [{"name": "run.exe", "url_private_download": "https://files.slack.com/run.exe"}]
    handle_message(MagicMock(), "C1", "1.1", "look", files, agent, memory, settings, http=http_returning(b"MZ"))
    assert "Skipped `run.exe`" in llm.requests[0]["messages"][-1]["content"]


def test_generated_report_is_uploaded_to_thread(memory, settings):
    import json
    from conftest import make_tool_call

    args = json.dumps({"format": "docx", "title": "Summary", "sections": [{"heading": "H", "text": "t"}]})
    agent, _ = build(memory, settings, [
        make_response(tool_calls=[make_tool_call("c", "generate_report", args)]),
        make_response("Done, see attached."),
    ])
    slack = MagicMock()
    handle_message(slack, "C1", "9.9", "<@U1> make a docx summary", [], agent, memory, settings)
    kwargs = slack.files_upload_v2.call_args.kwargs
    assert kwargs["channel"] == "C1" and kwargs["thread_ts"] == "9.9"
    assert kwargs["filename"] == "Summary.docx" and kwargs["file"].endswith("Summary.docx")


def test_agent_failure_posts_apology(memory, settings):
    class Boom:
        def run(self, *a, **k):
            raise RuntimeError("llm down")

    slack = MagicMock()
    handle_message(slack, "C1", "1.1", "hi", [], Boom(), memory, settings)
    assert "went wrong" in slack.chat_postMessage.call_args.kwargs["text"]


def test_create_app_registers_handlers(memory, settings, monkeypatch):
    import slack_agent_bot.app as app_mod

    agent, _ = build(memory, settings, [])
    registered = []
    fake_app = MagicMock()
    fake_app.event.side_effect = lambda name: (registered.append(name), lambda fn: fn)[1]
    monkeypatch.setattr(app_mod, "App", lambda token: fake_app)
    create_app(settings, agent, memory)
    assert registered == ["app_mention", "message"]
