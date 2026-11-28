"""Agent tools: web search, URL fetch, document search, and report generation."""

from __future__ import annotations

import ipaddress
import json
import re
import socket
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable
from urllib.parse import parse_qs, unquote, urlparse

import httpx
from bs4 import BeautifulSoup

from .memory import Memory
from .reports import build_report

USER_AGENT = "slack-agent-bot/0.1 (+https://github.com/Devmac21/slack-agent-bot)"


@dataclass
class ToolContext:
    """Per-request state shared with tools."""

    thread_key: str
    memory: Memory
    output_dir: str
    # Files produced by tools during this request; the Slack layer uploads them afterwards.
    generated_files: list[Path] = field(default_factory=list)


TOOL_SCHEMAS = [
    {
        "type": "function",
        "function": {
            "name": "web_search",
            "description": "Search the web (DuckDuckGo) and return titles, URLs and snippets.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string"},
                    "max_results": {"type": "integer", "minimum": 1, "maximum": 8, "default": 5},
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "fetch_url",
            "description": "Download a public web page and return its readable text (truncated).",
            "parameters": {
                "type": "object",
                "properties": {"url": {"type": "string"}},
                "required": ["url"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_documents",
            "description": (
                "Search files uploaded in this Slack thread (PDF, DOCX, XLSX, text). "
                "Returns matching passages. Use an empty query to list the uploaded files."
            ),
            "parameters": {
                "type": "object",
                "properties": {"query": {"type": "string"}},
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "generate_report",
            "description": (
                "Create a .docx or .pptx file from structured sections and attach it to the Slack thread. "
                "Call this only when the user asks for a document, summary file, or slide deck."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "format": {"type": "string", "enum": ["docx", "pptx"]},
                    "title": {"type": "string"},
                    "sections": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "heading": {"type": "string"},
                                "bullets": {"type": "array", "items": {"type": "string"}},
                                "text": {"type": "string"},
                            },
                            "required": ["heading"],
                        },
                    },
                },
                "required": ["format", "title", "sections"],
            },
        },
    },
]


# ---------------------------------------------------------------- web helpers


def _is_public_host(hostname: str) -> bool:
    try:
        infos = socket.getaddrinfo(hostname, None)
    except socket.gaierror:
        return False
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
            return False
    return True


def _clean_ddg_url(href: str) -> str:
    if "uddg=" in href:
        qs = parse_qs(urlparse(href).query)
        if "uddg" in qs:
            return unquote(qs["uddg"][0])
    return href


def parse_ddg_results(html: str, max_results: int) -> list[dict]:
    soup = BeautifulSoup(html, "html.parser")
    results = []
    for node in soup.select("div.result"):
        link = node.select_one("a.result__a")
        if not link:
            continue
        snippet = node.select_one(".result__snippet")
        results.append(
            {
                "title": link.get_text(" ", strip=True),
                "url": _clean_ddg_url(link.get("href", "")),
                "snippet": snippet.get_text(" ", strip=True) if snippet else "",
            }
        )
        if len(results) >= max_results:
            break
    return results


def web_search(ctx: ToolContext, query: str, max_results: int = 5, http: httpx.Client | None = None) -> str:
    client = http or httpx.Client(timeout=15, headers={"User-Agent": USER_AGENT}, follow_redirects=True)
    try:
        resp = client.post("https://html.duckduckgo.com/html/", data={"q": query})
        resp.raise_for_status()
    except httpx.HTTPError as exc:
        return f"Search failed: {exc}"
    results = parse_ddg_results(resp.text, max(1, min(int(max_results), 8)))
    return json.dumps(results) if results else "No results."


def fetch_url(ctx: ToolContext, url: str, http: httpx.Client | None = None, max_chars: int = 8000) -> str:
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return "Only http(s) URLs are allowed."
    if http is None and not _is_public_host(parsed.hostname):
        return "Refusing to fetch a non-public address."
    client = http or httpx.Client(timeout=15, headers={"User-Agent": USER_AGENT}, follow_redirects=False)
    try:
        resp = client.get(url)
        resp.raise_for_status()
    except httpx.HTTPError as exc:
        return f"Fetch failed: {exc}"
    soup = BeautifulSoup(resp.text, "html.parser")
    for tag in soup(["script", "style", "noscript", "nav", "footer"]):
        tag.decompose()
    text = re.sub(r"\n{3,}", "\n\n", soup.get_text("\n", strip=True))
    return text[:max_chars] + ("\n[truncated]" if len(text) > max_chars else "")


# ------------------------------------------------------------ document search


def _passages(text: str, size: int = 600) -> list[str]:
    paras = [p.strip() for p in re.split(r"\n\s*\n|\n", text) if p.strip()]
    out, cur = [], ""
    for p in paras:
        if len(cur) + len(p) > size and cur:
            out.append(cur)
            cur = p
        else:
            cur = f"{cur}\n{p}" if cur else p
    if cur:
        out.append(cur)
    return out


def search_documents(ctx: ToolContext, query: str, top_k: int = 4) -> str:
    docs = ctx.memory.get_documents(ctx.thread_key)
    if not docs:
        return "No documents have been uploaded in this thread."
    terms = {t for t in re.findall(r"\w+", query.lower()) if len(t) > 2}
    if not terms:
        return "Uploaded files:\n" + "\n".join(f"- {name} ({len(text)} chars)" for name, text in docs)
    scored = []
    for name, text in docs:
        for passage in _passages(text):
            words = re.findall(r"\w+", passage.lower())
            score = sum(words.count(t) for t in terms)
            if score:
                scored.append((score, name, passage))
    if not scored:
        return "No matching passages found."
    scored.sort(key=lambda s: s[0], reverse=True)
    return "\n\n".join(f"[{name}]\n{passage}" for _, name, passage in scored[:top_k])


# ----------------------------------------------------------- report generation


def generate_report(ctx: ToolContext, format: str, title: str, sections: list[dict]) -> str:
    try:
        path = build_report(format, title, sections, ctx.output_dir)
    except ValueError as exc:
        return f"Error: {exc}"
    ctx.generated_files.append(path)
    return f"Created {path.name}; it will be uploaded to the thread."


TOOL_FUNCTIONS: dict[str, Callable[..., str]] = {
    "web_search": web_search,
    "fetch_url": fetch_url,
    "search_documents": search_documents,
    "generate_report": generate_report,
}


def run_tool(ctx: ToolContext, name: str, arguments_json: str) -> str:
    fn = TOOL_FUNCTIONS.get(name)
    if fn is None:
        return f"Unknown tool: {name}"
    try:
        args = json.loads(arguments_json or "{}")
        return fn(ctx, **args)
    except (json.JSONDecodeError, TypeError) as exc:
        return f"Invalid arguments for {name}: {exc}"
    except Exception as exc:  # tool failures go back to the model, not up the stack
        return f"Tool {name} failed: {exc}"
