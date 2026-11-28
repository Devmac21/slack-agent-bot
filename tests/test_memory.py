from slack_agent_bot.memory import Memory, thread_key


def test_history_is_per_thread_and_ordered(memory):
    memory.add_message("a", {"role": "user", "content": "one"})
    memory.add_message("b", {"role": "user", "content": "other"})
    memory.add_message("a", {"role": "assistant", "content": "two"})
    assert [m["content"] for m in memory.get_history("a")] == ["one", "two"]
    assert [m["content"] for m in memory.get_history("b")] == ["other"]


def test_history_window_drops_orphan_tool_messages(memory):
    memory.add_message("a", {"role": "user", "content": "q"})
    memory.add_message("a", {"role": "assistant", "content": "", "tool_calls": []})
    memory.add_message("a", {"role": "tool", "tool_call_id": "1", "content": "r"})
    memory.add_message("a", {"role": "assistant", "content": "done"})
    history = memory.get_history("a", limit=2)
    assert [m["role"] for m in history] == ["assistant"]


def test_persists_across_connections(tmp_path):
    path = str(tmp_path / "m.sqlite3")
    Memory(path).add_message("a", {"role": "user", "content": "hi"})
    assert Memory(path).get_history("a")[0]["content"] == "hi"


def test_documents_and_clear(memory):
    memory.add_document("a", "f.txt", "text")
    assert memory.get_documents("a") == [("f.txt", "text")]
    memory.clear_thread("a")
    assert memory.get_documents("a") == []


def test_thread_key():
    assert thread_key("C1", "1.2") == "C1:1.2"
