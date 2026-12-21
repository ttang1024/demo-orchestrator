"""Two interchangeable "models":

- MockLLM: deterministic scripted replies (default). Offline and reproducible, so the
  video recording is identical on every run. It does NOT reason; it plays a script.
- ClaudeLLM: real model via the Anthropic API. Enable with AGENT_LLM=claude
  (needs `pip install anthropic` and credentials). Optional, not used for the video.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field

from tools import DESCRIPTIONS


@dataclass
class Reply:
    thought: str
    tool: str
    args: dict = field(default_factory=dict)
    id: str = ""


class MockLLM:
    def __init__(self, script):
        self.script = script  # {script_key: [Reply, ...]}

    def complete(self, role, system, messages, tools, key, step):
        replies = self.script.get(key) or self.script[key.rsplit("_", 1)[0]]
        reply = replies[min(step, len(replies)) - 1]
        return Reply(reply.thought, reply.tool, dict(reply.args), id=f"{key}-{step}")


class ClaudeLLM:
    MODEL = os.environ.get("AGENT_MODEL", "claude-opus-5-5")

    def __init__(self):
        import anthropic  # imported lazily so mock mode needs no dependency
        self.client = anthropic.Anthropic()

    def complete(self, role, system, messages, tools, key, step):
        response = self.client.beta.messages.create(
            model=self.MODEL,
            max_tokens=16000,
            system=system,
            tools=[_tool_schema(t) for t in tools],
            messages=_to_api(messages),
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        )
        if response.stop_reason == "refusal":
            return Reply("model declined", "ask_human", {"question": "model refused the task"})
        text = " ".join(b.text for b in response.content if b.type == "text")
        for block in response.content:
            if block.type == "tool_use":
                return Reply(text, block.name, dict(block.input), id=block.id)
        return Reply(text, "finish", {"summary": text})


ARGS = {
    "list_files": {},
    "read_file": {"path": "string", "start": "integer", "end": "integer"},
    "grep": {"pattern": "string", "path": "string"},
    "write_file": {"path": "string", "content": "string"},
    "edit_file": {"path": "string", "old": "string", "new": "string"},
    "run_tests": {},
    "search_docs": {"query": "string"},
    "remember": {"note": "string"},
    "delete_file": {"path": "string"},
    "ask_human": {"question": "string"},
    "finish": {"summary": "string", "verdict": "string", "tasks": "array"},
}
REQUIRED = {"read_file": ["path"], "grep": ["pattern"], "write_file": ["path", "content"],
            "edit_file": ["path", "old", "new"], "search_docs": ["query"], "remember": ["note"],
            "delete_file": ["path"], "ask_human": ["question"], "finish": ["summary"]}


def _tool_schema(name):
    return {"name": name, "description": DESCRIPTIONS[name],
            "input_schema": {"type": "object",
                             "properties": {k: {"type": v} for k, v in ARGS[name].items()},
                             "required": REQUIRED.get(name, [])}}


def _to_api(messages):
    """Our flat history -> API messages (tool_use / tool_result pairs, alternating roles)."""
    out, open_ids = [], set()
    for m in messages:
        if m["role"] == "assistant" and m.get("tool"):
            content = ([{"type": "text", "text": m["content"]}] if m["content"] else []) + [
                {"type": "tool_use", "id": m["id"], "name": m["tool"], "input": m.get("args", {})}]
            out.append({"role": "assistant", "content": content})
            open_ids.add(m["id"])
        elif m["role"] == "tool" and m.get("tool_id") in open_ids:
            out.append({"role": "user", "content": [
                {"type": "tool_result", "tool_use_id": m["tool_id"], "content": m["content"]}]})
            open_ids.discard(m["tool_id"])
        else:  # user text, summaries, or tool results whose call was compacted away
            block = {"type": "text", "text": m["content"]}
            if out and out[-1]["role"] == "user":
                out[-1]["content"].append(block)
            else:
                out.append({"role": "user", "content": [block]})
    return out


def make_llm(script):
    return ClaudeLLM() if os.environ.get("AGENT_LLM") == "claude" else MockLLM(script)


def preview(args, width=48):
    s = json.dumps(args, ensure_ascii=False)
    return s if len(s) <= width else s[: width - 1] + "…"
