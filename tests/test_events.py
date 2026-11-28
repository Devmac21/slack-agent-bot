"""Exercises the event handlers registered in create_app, with Bolt's App mocked out."""
from unittest.mock import MagicMock

import slack_agent_bot.app as app_mod
from slack_agent_bot.agent import Agent

from conftest import FakeLLM, make_response


def register(memory, settings, monkeypatch, responses):
    handlers = {}
    fake_app = MagicMock()
    fake_app.event.side_effect = lambda name: (lambda fn: handlers.setdefault(name, fn) or fn)
    monkeypatch.setattr(app_mod, "App", lambda token: fake_app)
    agent = Agent(FakeLLM(responses), "m", memory, settings.output_dir)
    app_mod.create_app(settings, agent, memory)
    return handlers


def test_mention_starts_thread_at_message_ts(memory, settings, monkeypatch):
    h = register(memory, settings, monkeypatch, [make_response("hey")])
    slack = MagicMock()
    h["app_mention"]({"channel": "C1", "ts": "5.5", "text": "<@U1> hi"}, slack)
    slack.chat_postMessage.assert_called_once_with(channel="C1", text="hey", thread_ts="5.5")


def test_dm_handled_but_channel_and_bot_messages_ignored(memory, settings, monkeypatch):
    h = register(memory, settings, monkeypatch, [make_response("dm reply")])
    slack = MagicMock()
    h["message"]({"channel": "C1", "channel_type": "channel", "ts": "1", "text": "x"}, slack)
    h["message"]({"channel": "D1", "channel_type": "im", "ts": "1", "text": "x", "bot_id": "B1"}, slack)
    h["message"]({"channel": "D1", "channel_type": "im", "ts": "1", "text": "x", "subtype": "message_changed"}, slack)
    slack.chat_postMessage.assert_not_called()
    h["message"]({"channel": "D1", "channel_type": "im", "ts": "1", "text": "hello"}, slack)
    slack.chat_postMessage.assert_called_once_with(channel="D1", text="dm reply")
