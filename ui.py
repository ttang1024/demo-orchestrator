"""Terminal output (rich) + an event log (runs/events.jsonl) that records every printed
line and every state change, so the run can be replayed exactly in the video."""
from __future__ import annotations

import json
import threading
from pathlib import Path

from rich.console import Console
from rich.text import Text

from roles import ROLES

ORCH = "#E0E0E0"
DIM = "#7A8599"
OK, BAD, WARN = "#69F0AE", "#FF5252", "#FFD740"
STATUS = {"pending": ("○", DIM), "in_progress": ("◐", WARN), "done": ("●", OK), "failed": ("✗", BAD)}
TAGS = {"orchestrator": "ORCH", "planner": "PLAN", "coder": "CODE", "tester": "TEST", "reviewer": "REVW"}


def role_color(role):
    return ROLES[role].color if role in ROLES else ORCH


class UI:
    def __init__(self, events_path, width=100):
        self.console = Console(width=width, highlight=False)
        self.events_path = Path(events_path)
        self.events_path.parent.mkdir(parents=True, exist_ok=True)
        self.lock = threading.Lock()
        self.seq = 0

    def reset_events(self):
        self.events_path.write_text("")

    def event(self, type, **data):
        with self.lock, self.events_path.open("a") as f:
            self.seq += 1
            f.write(json.dumps({"seq": self.seq, "type": type, **data}) + "\n")

    # -- printing -------------------------------------------------------------
    def line(self, *segments):
        """segments: (text, color[, bold]) tuples. Printed and recorded."""
        text = Text()
        for seg in segments:
            t, color, bold = (seg + (False,))[:3]
            text.append(t, style=f"{'bold ' if bold else ''}{color}")
        self.console.print(text, overflow="ellipsis", no_wrap=True)
        self.event("line", segments=[list((s + (False,))[:3]) for s in segments])

    def tag(self, role):
        return (f" {TAGS.get(role, role[:4].upper()):<4} ", role_color(role), True)

    def orch(self, msg, color=ORCH):
        self.line(self.tag("orchestrator"), (msg, color))

    def banner(self, goal, mode):
        self.line(("━" * 98, DIM))
        self.line((" demo-orchestrator ", "#FFFFFF", True), (f"· {mode} LLM", DIM))
        self.line((" Goal: ", DIM), (goal, "#FFFFFF", True))
        self.line(("━" * 98, DIM))

    def agent_logs(self, node, logs):
        """Print one node's buffered log (buffered so parallel nodes don't interleave)."""
        color = role_color(node.role)
        for kind, text in logs:
            first = text.splitlines()[0] if text else ""
            more = len(text.splitlines()) - 1
            if kind == "think":
                self.line(self.tag(node.role), (f"{node.id:<12}", color), ("think  ", DIM), (first, "#C8D0DC"))
            elif kind == "act":
                self.line(("      ", DIM), (" " * 12, DIM), ("act    ", DIM), ("→ " + first, color, True))
            elif kind == "observe":
                hooks = [l for l in text.splitlines()[1:] if l.startswith("hook:")]
                more -= len(hooks)
                c = BAD if ("ERROR" in first or "failed" in first) else DIM
                self.line(("      ", DIM), (" " * 12, DIM), ("obs    ", DIM),
                          (first[:68], c), (f"  (+{more} lines)" if more > 0 else "", DIM))
                for h in hooks:
                    self.line(("      ", DIM), (" " * 12, DIM), ("hook   ", DIM),
                              (h, BAD if "ERROR" in h else OK, True))
            elif kind == "compact":
                self.line(("      ", DIM), (" " * 12, DIM), ("ctx    ", DIM), ("↺ " + first, WARN, True))

    def ctx_bar(self, node_id, role, used, limit, compactions):
        frac = min(used / limit, 1.0)
        n = int(frac * 24)
        color = OK if frac < 0.6 else WARN if frac < 0.85 else BAD
        self.line(("  ctx ", DIM), (f"{node_id:<12}", role_color(role)), ("█" * n, color), ("░" * (24 - n), "#3A4456"),
                  (f" {used:>5}/{limit} tok {frac:>4.0%}", DIM),
                  (f"  compacted×{compactions}" if compactions else "", WARN))
        self.event("ctx", node=node_id, used=used, limit=limit, compactions=compactions)

    def dag_table(self, dag):
        self.line(("  ┌─ DAG ", DIM), ("─" * 60, DIM))
        for nid in dag.topological_order():
            n = dag.nodes[nid]
            sym, c = STATUS[n.status]
            deps = ", ".join(n.deps) or "—"
            self.line(("  │ ", DIM), (f"{sym} ", c, True), (f"{nid:<12}", role_color(n.role)),
                      (f"{n.role:<9}", DIM), (f"{n.status:<12}", c), ("after: " + deps, DIM))
        self.line(("  └", DIM), ("─" * 67, DIM))
        self.event("dag", nodes={k: {"role": v.role, "deps": v.deps, "status": v.status}
                                 for k, v in dag.nodes.items()})
