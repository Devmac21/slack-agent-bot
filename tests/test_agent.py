import json

from slack_agent_bot.agent import Agent

from conftest import FakeLLM, make_response, make_tool_call


def make_agent(llm, memory, settings, **kw):
    return Agent(llm, "test-model", memory, settings.output_dir, **kw)


def test_plain_reply_and_memory(memory, settings):
    llm = FakeLLM([make_response("Hi!"), make_response("Your name is Sam.")])
    agent = make_agent(llm, memory, settings)
    assert agent.run("t1", "I am Sam").text == "Hi!"
    assert agent.run("t1", "who am I?").text == "Your name is Sam."
    sent = llm.requests[1]["messages"]
    assert [m["role"] for m in sent] == ["system", "user", "assistant", "user"]
    assert sent[1]["content"] == "I am Sam"
    assert llm.requests[1]["model"] == "test-model"


def test_threads_are_isolated(memory, settings):
    llm = FakeLLM([make_response("a"), make_response("b")])
    agent = make_agent(llm, memory, settings)
    agent.run("t1", "first")
    agent.run("t2", "second")
    assert len(llm.requests[1]["messages"]) == 2  # system + this thread's user message


def test_tool_call_roundtrip_generates_file(memory, settings):
    args = json.dumps({"format": "pptx", "title": "Deck", "sections": [{"heading": "A", "bullets": ["x"]}]})
    llm = FakeLLM([
        make_response(tool_calls=[make_tool_call("c1", "generate_report", args)]),
        make_response("Here is your deck."),
    ])
    result = make_agent(llm, memory, settings).run("t", "make a deck")
    assert result.text == "Here is your deck."
    assert [f.name for f in result.files] == ["Deck.pptx"] and result.files[0].exists()
    second = llm.requests[1]["messages"]
    assert second[-1]["role"] == "tool" and second[-1]["tool_call_id"] == "c1"
    assert second[-2]["tool_calls"][0]["function"]["name"] == "generate_report"
    assert llm.requests[0]["tools"]


def test_agent_answers_from_uploaded_document(memory, settings):
    memory.add_document("t", "plan.txt", "The launch date is March 3.")
    llm = FakeLLM([
        make_response(tool_calls=[make_tool_call("c1", "search_documents", json.dumps({"query": "launch date"}))]),
        make_response("March 3."),
    ])
    assert make_agent(llm, memory, settings).run("t", "when is launch?").text == "March 3."
    tool_msg = llm.requests[1]["messages"][-1]
    assert "March 3" in tool_msg["content"]


def test_tool_round_limit(memory, settings):
    call = make_tool_call("c", "search_documents", json.dumps({"query": ""}))
    llm = FakeLLM([make_response(tool_calls=[call]) for _ in range(3)])
    result = make_agent(llm, memory, settings, max_tool_rounds=3).run("t", "loop")
    assert "tool-call limit" in result.text
