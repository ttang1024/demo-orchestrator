"""The orchestrator: holds the big picture so the workers don't have to.

goal -> plan node -> DAG of tasks -> run ready nodes in parallel -> verify each
result with a real check -> retry / add fix nodes on failure -> checkpoint after
every wave so a crash or a new session can resume.
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path

from agent import Agent
from context import Context, Memory
from dag import DAG, DONE, FAILED, PENDING, RUNNING
from roles import ROLES
from tools import Toolbox, run_pytest

MAX_ATTEMPTS = 2     # per node: first try + one retry with feedback
MAX_FIXES = 2        # dynamic fix rounds before escalating to a human
CONTEXT_LIMIT = 800   # tokens per agent: deliberately tiny so compaction is visible


class SimulatedCrash(Exception):
    pass


class Orchestrator:
    def __init__(self, root, llm, ui, mode="mock"):
        self.root = Path(root)
        self.ws = self.root / "workspace"
        self.state_path = self.root / "state.json"
        self.memory = Memory(self.ws / "NOTES.md")
        self.llm, self.ui, self.mode = llm, ui, mode
        self.dag, self.goal, self.wave, self.tokens = DAG(), "", 0, 0
        self.feedback: dict[str, str] = {}

    # -- lifecycle ------------------------------------------------------------
    def start(self, goal):
        shutil.rmtree(self.ws, ignore_errors=True)
        self.ws.mkdir(parents=True)
        self.ui.reset_events()
        self.goal = goal
        self.memory.append(f"# NOTES (persistent memory)\nGoal: {goal}")
        self.dag.add_node("plan", "planner", f"Plan this goal: {goal}")
        self.ui.banner(goal, self.mode)
        self.ui.orch("new run · DAG starts with one node: plan")
        self.checkpoint()

    def resume(self):
        state = json.loads(self.state_path.read_text())
        self.goal, self.wave, self.tokens = state["goal"], state["wave"], state["tokens"]
        self.feedback = state["feedback"]
        self.dag = DAG.from_dict(state["dag"])
        for node in self.dag.nodes.values():
            if node.status == RUNNING:          # interrupted mid-flight: run it again
                node.status = PENDING
        done = sum(n.status == DONE for n in self.dag.nodes.values())
        self.ui.banner(self.goal, self.mode)
        self.ui.orch(f"resume from checkpoint: wave {self.wave}, {done}/{len(self.dag.nodes)} nodes done", "#FFD740")
        self.ui.dag_table(self.dag)

    def checkpoint(self):
        state = {"goal": self.goal, "wave": self.wave, "tokens": self.tokens,
                 "feedback": self.feedback, "dag": self.dag.to_dict()}
        tmp = self.state_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(state, indent=2))
        tmp.replace(self.state_path)        # atomic: never a half-written checkpoint

    # -- main loop --------------------------------------------------------------
    def run(self, crash_after_wave=None):
        while ready := self.dag.ready():
            self.wave += 1
            names = " · ".join(n.id for n in ready)
            par = f"  ⇉ {len(ready)} in parallel" if len(ready) > 1 else ""
            self.ui.orch(f"wave {self.wave}: {names}{par}", "#FFFFFF")
            self.ui.event("wave", wave=self.wave, nodes=[n.id for n in ready])
            for n in ready:
                self.ui.event("node", node=n.id, status=RUNNING)
            results = self.dag.run_parallel(ready, self.execute)
            for node, (result, logs, ctx, files) in zip(ready, results):
                self.ui.agent_logs(node, logs)
                self.ui.ctx_bar(node.id, node.role, ctx.used(), ctx.limit, ctx.compactions)
                self.tokens += result.tokens
                self.settle(node, result, files)
            self.checkpoint()
            self.ui.orch(f"checkpoint saved → state.json (wave {self.wave})", "#7A8599")
            self.ui.dag_table(self.dag)
            if crash_after_wave == self.wave:
                raise SimulatedCrash(f"simulated crash after wave {self.wave}")
        return self.finish()

    def finish(self):
        nodes = self.dag.nodes.values()
        open_nodes = [n.id for n in nodes if n.status not in (DONE, FAILED)]
        last = self.dag.nodes[self.dag.topological_order()[-1]]
        ok = not open_nodes and last.status == DONE
        self.ui.event("finish", ok=ok, tokens=self.tokens)
        if ok:
            self.ui.orch(f"DONE ✓ all gates passed · {len(self.dag.nodes)} nodes · "
                         f"{self.tokens:,} context tokens read", "#69F0AE")
        else:
            self.ui.orch(f"STOPPED: needs a human · open: {', '.join(open_nodes) or '—'}", "#FF5252")
        return ok

    # -- one node = one agent with its own fresh context (isolation) --------------
    def execute(self, node):
        role = ROLES[node.role]
        node.attempts += 1
        logs = []
        ctx = Context(role.prompt, limit=CONTEXT_LIMIT)
        ctx.on_compact = lambda before, after: logs.append(
            ("compact", f"compacted {before} → {after} tokens (decisions kept)"))
        tools = Toolbox(self.ws, role.tools, role.write_globs, self.memory)
        agent = Agent(role, self.llm, tools, ctx, log=lambda k, t: logs.append((k, t)))
        result = agent.run(self.brief(node), self.goal, key=node.id)
        return result, logs, ctx, sorted(tools.written)

    def brief(self, node):
        """Everything a worker needs, nothing it doesn't: task, inputs, memory, feedback."""
        parts = [node.task]
        inputs = [f"- {d}: {self.dag.nodes[d].output}" for d in node.deps]
        if inputs:
            parts.append("Inputs from dependencies:\n" + "\n".join(inputs))
        parts.append("Memory (NOTES.md):\n" + self.memory.read())
        if node.id in self.feedback:
            parts.append("ERROR: previous attempt failed:\n" + self.feedback[node.id])
        return "\n\n".join(parts)

    # -- verification gates ---------------------------------------------------
    def verify(self, node, result, files) -> tuple[bool, str]:
        """Done means a check passed, not that the model said so."""
        if result.status != "finished":
            return False, f"agent stopped: {result.status} ({result.summary})"
        if node.role == "planner":
            ok = (self.ws / "spec.md").exists() and bool((result.data or {}).get("tasks"))
            return ok, "spec.md + task list" if ok else "no spec or no tasks"
        if node.id.startswith("run_tests"):
            return run_pytest(self.ws)          # the orchestrator re-runs the tests itself
        if node.role == "reviewer":
            verdict = (result.data or {}).get("verdict")
            return verdict == "approve", f"verdict: {verdict}"
        for f in files:                          # workers: what they wrote must compile
            try:
                compile((self.ws / f).read_text(), f, "exec")
            except SyntaxError as e:
                return False, f"{f} line {e.lineno}: {e.msg}"
        return bool(files), f"{', '.join(files)} compiles" if files else "no files written"

    def settle(self, node, result, files=()):
        ok, why = self.verify(node, result, files)
        mark = "✓" if ok else "✗"
        self.ui.orch(f"gate {mark} {node.id}: {why.splitlines()[-1] if why else ''}",
                     "#69F0AE" if ok else "#FF5252")
        self.ui.event("gate", node=node.id, ok=ok, why=why)
        if ok:
            node.status, node.output = DONE, result.summary
            self.memory.append(f"- done {node.id}: {result.summary}")
            self.feedback.pop(node.id, None)
            if node.role == "planner":
                self.expand(result.data["tasks"])
        elif node.id.startswith("run_tests"):
            self.add_fix(node, why)
        elif node.attempts < MAX_ATTEMPTS:
            node.status = PENDING                # retry, with the error fed back
            self.feedback[node.id] = why
            self.ui.orch(f"retry {node.id} (attempt {node.attempts + 1}/{MAX_ATTEMPTS}) with error as feedback", "#FFD740")
        else:
            node.status = FAILED
            self.ui.orch(f"escalate: {node.id} failed {node.attempts}× → ask a human", "#FF5252")
        self.ui.event("node", node=node.id, status=node.status)

    # -- dynamic DAG ----------------------------------------------------------
    def expand(self, tasks):
        for t in tasks:
            self.dag.add_node(t["id"], t["role"], t["task"], t["deps"])
        self.ui.orch(f"DAG +{len(tasks)} nodes from plan: {', '.join(t['id'] for t in tasks)}", "#B388FF")
        self.ui.event("dag_add", nodes=[t["id"] for t in tasks])

    def add_fix(self, failed, why):
        """Tests failed: add a fix node and a fresh test run, and re-wire dependents."""
        failed.status = FAILED
        n = sum(1 for k in self.dag.nodes if k.startswith("fix_")) + 1
        if n > MAX_FIXES:
            self.ui.orch(f"escalate: tests still failing after {MAX_FIXES} fixes → ask a human", "#FF5252")
            return
        fix = self.dag.add_node(f"fix_{n}", "coder", "Make the failing tests pass.\n" + why, failed.deps)
        rerun = self.dag.add_node(f"run_tests_{n + 1}", "tester", "Run the test suite", [fix.id])
        for node in self.dag.nodes.values():
            if failed.id in node.deps and node.id != fix.id:
                self.dag.replace_dependency(node.id, failed.id, rerun.id)
        self.ui.orch(f"DAG +2 nodes: {fix.id} → {rerun.id} (review now waits for {rerun.id})", "#FFD740")
        self.ui.event("dag_add", nodes=[fix.id, rerun.id])
