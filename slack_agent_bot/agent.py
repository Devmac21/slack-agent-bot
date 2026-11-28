"""LLM agent loop with tool calling and per-thread memory."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .memory import Memory
from .tools import TOOL_SCHEMAS, ToolContext, run_tool

SYSTEM_PROMPT = (
    "You are a helpful assistant inside Slack. Keep replies concise and use Slack-friendly formatting. "
    "Users may upload PDF, DOCX or XLSX files; use search_documents to answer questions about them and "
    "do not invent content that is not in the files. Use web_search / fetch_url for current information "
    "and cite the URLs you used. When asked for a summary document or slide deck, call generate_report "
    "with the sections you want in it."
)


@dataclass
class AgentResult:
    text: str
    files: list[Path] = field(default_factory=list)


class Agent:
    def __init__(self, client: Any, model: str, memory: Memory, output_dir: str,
                 max_history: int = 30, max_tool_rounds: int = 6) -> None:
        self.client = client  # any OpenAI-compatible client exposing chat.completions.create
        self.model = model
        self.memory = memory
        self.output_dir = output_dir
        self.max_history = max_history
        self.max_tool_rounds = max_tool_rounds

    def run(self, thread_key: str, user_text: str) -> AgentResult:
        self.memory.add_message(thread_key, {"role": "user", "content": user_text})
        ctx = ToolContext(thread_key=thread_key, memory=self.memory, output_dir=self.output_dir)
        final_text = ""
        for _ in range(self.max_tool_rounds):
            history = self.memory.get_history(thread_key, self.max_history)
            response = self.client.chat.completions.create(
                model=self.model,
                messages=[{"role": "system", "content": SYSTEM_PROMPT}, *history],
                tools=TOOL_SCHEMAS,
            )
            msg = response.choices[0].message
            tool_calls = list(msg.tool_calls or [])
            assistant: dict = {"role": "assistant", "content": msg.content or ""}
            if tool_calls:
                assistant["tool_calls"] = [
                    {
                        "id": tc.id,
                        "type": "function",
                        "function": {"name": tc.function.name, "arguments": tc.function.arguments},
                    }
                    for tc in tool_calls
                ]
            self.memory.add_message(thread_key, assistant)
            if not tool_calls:
                final_text = msg.content or ""
                break
            for tc in tool_calls:
                result = run_tool(ctx, tc.function.name, tc.function.arguments)
                self.memory.add_message(
                    thread_key, {"role": "tool", "tool_call_id": tc.id, "content": result}
                )
        else:
            final_text = "I hit my tool-call limit before finishing. Please try a narrower request."
            self.memory.add_message(thread_key, {"role": "assistant", "content": final_text})
        return AgentResult(text=final_text or "(no response)", files=ctx.generated_files)
