"""Tools the agents can call. Each role only gets the tools it needs, and a few
guards run automatically (path sandbox, write globs, post-edit hook, approval)."""
from __future__ import annotations

import fnmatch
import os
import re
import subprocess
import sys
from pathlib import Path

KNOWLEDGE = Path(__file__).parent / "knowledge"
IRREVERSIBLE = {"delete_file"}  # never run without a human saying yes

DESCRIPTIONS = {
    "list_files": "list files in the workspace",
    "read_file": "read a file (optionally lines start-end)",
    "grep": "search files for a regex; returns path:line: text",
    "write_file": "create or overwrite a file",
    "edit_file": "replace one exact snippet in a file",
    "run_tests": "run pytest in the workspace",
    "search_docs": "retrieve the most relevant knowledge-base chunk",
    "remember": "append a line to NOTES.md (persistent memory)",
    "delete_file": "delete a file (irreversible: needs human approval)",
    "ask_human": "stop and ask the human a question",
    "finish": "declare the task complete with a short summary",
}


class ToolError(Exception):
    pass


class Toolbox:
    def __init__(self, workspace, allowed, write_globs=(), memory=None, approve=None):
        self.ws = Path(workspace)
        self.allowed = set(allowed)
        self.write_globs = write_globs
        self.memory = memory
        self.approve = approve or (lambda tool, args: False)
        self.written = set()  # files this agent changed (checked by the gate)

    def call(self, name, args) -> str:
        if name not in self.allowed:
            return f"ERROR: tool {name!r} is not available to this role"
        if name in IRREVERSIBLE and not self.approve(name, args):
            return f"BLOCKED: {name} needs human approval"
        try:
            return getattr(self, name)(**args)
        except ToolError as e:
            return f"ERROR: {e}"

    # -- guards ---------------------------------------------------------------
    def _path(self, rel) -> Path:
        p = (self.ws / rel).resolve()
        if self.ws.resolve() not in p.parents and p != self.ws.resolve():
            raise ToolError(f"{rel} is outside the workspace")
        return p

    def _check_write(self, rel):
        if not any(fnmatch.fnmatch(rel, g) for g in self.write_globs):
            raise ToolError(f"this role may not write {rel} (allowed: {', '.join(self.write_globs)})")

    def _post_edit_hook(self, rel, text) -> str:
        """Runs after every edit, automatically. The agent can't skip it."""
        if not rel.endswith(".py"):
            return "hook: ok"
        try:
            compile(text, rel, "exec")
            return "hook: syntax OK"
        except SyntaxError as e:
            return f"hook: ERROR: SyntaxError in {rel} line {e.lineno}: {e.msg}"

    # -- tools ----------------------------------------------------------------
    def list_files(self):
        files = sorted(str(p.relative_to(self.ws)) for p in self.ws.rglob("*")
                       if p.is_file() and "__pycache__" not in p.parts and ".pytest_cache" not in p.parts)
        return "\n".join(files) or "(empty)"

    def read_file(self, path, start=None, end=None):
        p = self._path(path)
        if not p.exists():
            raise ToolError(f"{path} does not exist")
        lines = p.read_text().splitlines()
        s, e = (start or 1), (end or len(lines))
        return "\n".join(f"{i:>3} {lines[i - 1]}" for i in range(s, min(e, len(lines)) + 1))

    def grep(self, pattern, path="."):
        rx, hits = re.compile(pattern), []
        root = self._path(path)
        for f in sorted(root.rglob("*.py") if root.is_dir() else [root]):
            for i, line in enumerate(f.read_text().splitlines(), 1):
                if rx.search(line):
                    hits.append(f"{f.relative_to(self.ws)}:{i}: {line.strip()}")
        return "\n".join(hits) or "(no matches)"

    def write_file(self, path, content):
        self._check_write(path)
        p = self._path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content)
        self.written.add(path)
        return f"wrote {path} ({len(content.splitlines())} lines)\n" + self._post_edit_hook(path, content)

    def edit_file(self, path, old, new):
        self._check_write(path)
        p = self._path(path)
        text = p.read_text()
        if text.count(old) != 1:
            raise ToolError(f"snippet must appear exactly once in {path}")
        text = text.replace(old, new)
        p.write_text(text)
        self.written.add(path)
        return f"edited {path}\n" + self._post_edit_hook(path, text)

    def run_tests(self):
        return run_pytest(self.ws)[1]

    def search_docs(self, query):
        return retrieve(query)

    def remember(self, note):
        self.memory.append(note)
        return "saved to NOTES.md"

    def delete_file(self, path):
        self._path(path).unlink()
        return f"deleted {path}"

    def ask_human(self, question):
        return f"(waiting for human) {question}"

    def finish(self, summary, verdict=None, tasks=None):
        return summary


def run_pytest(workspace) -> tuple[bool, str]:
    """The real verification gate: exit code 0 or it didn't happen."""
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "--no-header"],
        cwd=workspace, capture_output=True, text=True,
        env={**os.environ, "COLUMNS": "100"},  # pytest truncates lines to the terminal width
    )
    text = re.sub(r" in \d+\.\d+s", "", proc.stdout + proc.stderr)  # timings would break reproducibility
    out = text.strip().splitlines()
    keep = [l for l in out if l.startswith(("FAILED", "E ", "ERROR")) or " passed" in l or " failed" in l]
    return proc.returncode == 0, "\n".join(keep[-8:]) or "\n".join(out[-5:])


def retrieve(query: str, k: int = 1) -> str:
    """Retrieval on demand: score knowledge chunks by word overlap, return the best."""
    words = set(re.findall(r"\w+", query.lower()))
    chunks = []
    for doc in sorted(KNOWLEDGE.glob("*.md")):
        for chunk in doc.read_text().split("\n## "):
            score = len(words & set(re.findall(r"\w+", chunk.lower())))
            chunks.append((score, doc.name, chunk.strip()))
    chunks.sort(key=lambda c: -c[0])
    return "\n\n".join(f"[{name}] {text}" for _, name, text in chunks[:k])
