import json

import httpx

from slack_agent_bot.tools import (ToolContext, fetch_url, parse_ddg_results, run_tool,
                                   search_documents, web_search)

DDG_HTML = """
<div class="result"><a class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fexample.com%2Fa&rut=x">Example A</a>
<a class="result__snippet">Snippet A</a></div>
<div class="result"><a class="result__a" href="https://example.org/b">Example B</a></div>
"""


def ctx(memory, tmp_path):
    return ToolContext(thread_key="t", memory=memory, output_dir=str(tmp_path))


def test_parse_ddg_results():
    results = parse_ddg_results(DDG_HTML, 5)
    assert results[0] == {"title": "Example A", "url": "https://example.com/a", "snippet": "Snippet A"}
    assert results[1]["url"] == "https://example.org/b"
    assert len(parse_ddg_results(DDG_HTML, 1)) == 1


def test_web_search_uses_http_client(memory, tmp_path):
    transport = httpx.MockTransport(lambda req: httpx.Response(200, text=DDG_HTML))
    out = web_search(ctx(memory, tmp_path), "bolt", http=httpx.Client(transport=transport))
    assert json.loads(out)[0]["title"] == "Example A"


def test_web_search_error(memory, tmp_path):
    transport = httpx.MockTransport(lambda req: httpx.Response(500))
    out = web_search(ctx(memory, tmp_path), "bolt", http=httpx.Client(transport=transport))
    assert out.startswith("Search failed")


def test_fetch_url_extracts_text(memory, tmp_path):
    html = "<html><script>x()</script><body><h1>Title</h1><p>Body text</p></body></html>"
    transport = httpx.MockTransport(lambda req: httpx.Response(200, text=html))
    out = fetch_url(ctx(memory, tmp_path), "https://example.com", http=httpx.Client(transport=transport))
    assert "Title" in out and "Body text" in out and "x()" not in out


def test_fetch_url_blocks_private_and_non_http(memory, tmp_path):
    c = ctx(memory, tmp_path)
    assert "non-public" in fetch_url(c, "http://127.0.0.1/admin")
    assert "Only http" in fetch_url(c, "file:///etc/passwd")


def test_search_documents(memory, tmp_path):
    c = ctx(memory, tmp_path)
    assert "No documents" in search_documents(c, "x")
    memory.add_document("t", "plan.txt", "The launch date is March 3.\n\nBudget owner is Priya.")
    assert "March 3" in search_documents(c, "launch date")
    assert "plan.txt" in search_documents(c, "")
    assert "No matching" in search_documents(c, "zebra")


def test_run_tool_generate_report_and_errors(memory, tmp_path):
    c = ctx(memory, tmp_path)
    args = json.dumps({"format": "docx", "title": "R", "sections": [{"heading": "H", "bullets": ["a"]}]})
    assert "Created R.docx" in run_tool(c, "generate_report", args)
    assert c.generated_files[0].exists()
    assert "Unknown tool" in run_tool(c, "nope", "{}")
    assert "Invalid arguments" in run_tool(c, "web_search", "{not json")
    assert "Invalid arguments" in run_tool(c, "web_search", json.dumps({"wrong": 1}))
    assert "Error" in run_tool(c, "generate_report", json.dumps({"format": "xls", "title": "R", "sections": []}))
