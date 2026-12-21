"""Context management: what the model "sees" each turn.

- token counting (approximate: ~4 characters per token; real tokenizers differ)
- compaction: replace old turns with a short summary that keeps decisions
- external memory: a NOTES.md file re-read at the start of every task
- isolation: every agent gets its own fresh Context
"""
from __future__ import annotations

from pathlib import Path


def count_tokens(text: str) -> int:
    """Rough estimate. Good enough for a budget meter, not for billing."""
    return max(1, len(text) // 4)


class Memory:
    """Persistent notes on disk. Survives compaction, crashes and new sessions."""

    def __init__(self, path):
        self.path = Path(path)

    def read(self) -> str:
        return self.path.read_text() if self.path.exists() else ""

    def append(self, line: str):
        with self.path.open("a") as f:
            f.write(line.rstrip() + "\n")


class Context:
    def __init__(self, system: str, limit: int = 1500, compact_at: float = 0.75,
                 keep_recent: int = 2):
        self.system = system
        self.limit = limit
        self.compact_at = compact_at
        self.keep_recent = keep_recent
        self.messages: list[dict] = []
        self.compactions = 0
        self.on_compact = None  # optional callback(before, after)

    # -- accounting ---------------------------------------------------------
    def used(self) -> int:
        return count_tokens(self.system) + sum(count_tokens(m["content"]) for m in self.messages)

    def fraction(self) -> float:
        return self.used() / self.limit

    # -- writing ------------------------------------------------------------
    def add(self, role: str, content: str, **extra):
        self.messages.append({"role": role, "content": content, **extra})
        if self.used() > self.compact_at * self.limit:
            self.compact()

    def compact(self):
        """Summarize everything except the task (first message) and recent turns."""
        if len(self.messages) <= self.keep_recent + 1:
            return
        before = self.used()
        task, old = self.messages[0], self.messages[1:-self.keep_recent]
        recent = self.messages[-self.keep_recent:]
        summary = summarize(old)
        self.messages = [task, {"role": "user", "content": summary}] + recent
        self.compactions += 1
        if self.on_compact:
            self.on_compact(before, self.used())

    # -- reading ------------------------------------------------------------
    def render(self, reminder: str = "") -> list[dict]:
        """Messages for this turn. The reminder is re-injected every turn, never stored."""
        msgs = list(self.messages)
        if reminder:
            msgs.append({"role": "user", "content": reminder})
        return msgs

    def fork(self, system: str) -> "Context":
        """Isolation: a fresh context for a sub-agent. Nothing is inherited."""
        return Context(system, self.limit, self.compact_at, self.keep_recent)


def summarize(messages: list[dict]) -> str:
    """Deterministic extractive summary: keep decisions and actions, drop raw output.
    (A real agent would often ask the model to write this summary.)"""
    keep = []
    for m in messages:
        for line in m["content"].splitlines():
            if line.startswith(("DECISION:", "NOTE:", "ERROR:")):
                keep.append(line)
        if m["role"] == "assistant" and m.get("tool"):
            keep.append(f"- did {m['tool']}({m.get('arg', '')})")
    return "[summary of earlier turns]\n" + "\n".join(dict.fromkeys(keep))
