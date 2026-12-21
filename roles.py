"""Roles = a narrow system prompt + only the tools that role needs (least privilege)."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Role:
    name: str
    color: str          # accent color used in the terminal and in the video
    prompt: str
    tools: tuple
    write_globs: tuple = ()


PLANNER = Role(
    name="planner", color="#B388FF",
    prompt=("You are the Planner. Turn the goal into a short spec with exact interfaces, "
            "then return a task list with dependencies. Do not write code."),
    tools=("list_files", "read_file", "search_docs", "write_file", "remember", "finish"),
    write_globs=("spec.md",),
)

CODER = Role(
    name="coder", color="#4FC3F7",
    prompt=("You are the Coder. Implement exactly what the spec says for your one task. "
            "Search before you open files. Keep changes minimal."),
    tools=("read_file", "grep", "search_docs", "write_file", "edit_file", "finish"),
    write_globs=("model.py", "api.py"),
)

TESTER = Role(
    name="tester", color="#69F0AE",
    prompt=("You are the Tester. Write focused pytest tests from the spec, or run the "
            "suite and report failures verbatim. Never edit application code."),
    tools=("read_file", "search_docs", "write_file", "run_tests", "finish"),
    write_globs=("test_*.py",),
)

REVIEWER = Role(
    name="reviewer", color="#FFB74D",
    prompt=("You are the Reviewer. Read the change and check it against the spec. "
            "Reply with verdict approve or request_changes. You cannot edit files."),
    tools=("read_file", "grep", "finish"),
)

ROLES = {r.name: r for r in (PLANNER, CODER, TESTER, REVIEWER)}
