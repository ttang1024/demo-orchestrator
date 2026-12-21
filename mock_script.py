"""Scripted replies for MockLLM, keyed by DAG node id, one Reply per loop step.

The script contains two deliberate mistakes so the demo shows recovery:
  1. model.py is first written with a syntax error  -> caught by the post-edit hook
  2. api.py has an inverted filter in list_todos    -> caught by the real pytest gate,
     which makes the orchestrator add a "fix" node to the DAG at runtime.
"""
from llm import Reply as R

SPEC = """# Spec: todo service
DECISION: ids start at 1 and are never reused
DECISION: api functions return plain dicts

model.py
  Todo(id: int, title: str, done: bool = False).to_dict()
  TodoStore.add(title) -> Todo     # empty title -> ValueError
  TodoStore.get(id) -> Todo        # unknown id  -> KeyError
  TodoStore.all() -> list[Todo]

api.py
  create_todo(store, title) -> dict
  complete_todo(store, id) -> dict
  list_todos(store, include_done=False) -> list[dict]
"""

MODEL_BROKEN = '''from dataclasses import dataclass, asdict


@dataclass
class Todo:
    id: int
    title: str
    done: bool = False

    def to_dict(self):
        return asdict(self)


class TodoStore
    def __init__(self):
        self._items = {}
'''

MODEL = '''from dataclasses import dataclass, asdict


@dataclass
class Todo:
    id: int
    title: str
    done: bool = False

    def to_dict(self):
        return asdict(self)


class TodoStore:
    def __init__(self):
        self._items = {}
        self._next_id = 1

    def add(self, title):
        if not title.strip():
            raise ValueError("title must not be empty")
        todo = Todo(self._next_id, title.strip())
        self._items[todo.id] = todo
        self._next_id += 1
        return todo

    def get(self, todo_id):
        if todo_id not in self._items:
            raise KeyError(todo_id)
        return self._items[todo_id]

    def all(self):
        return list(self._items.values())
'''

API = '''from model import TodoStore


def create_todo(store: TodoStore, title: str) -> dict:
    return store.add(title).to_dict()


def complete_todo(store: TodoStore, todo_id: int) -> dict:
    todo = store.get(todo_id)
    todo.done = True
    return todo.to_dict()


def list_todos(store: TodoStore, include_done: bool = False) -> list[dict]:
    return [t.to_dict() for t in store.all() if include_done or t.done]
'''

TESTS = '''import pytest

from api import complete_todo, create_todo, list_todos
from model import TodoStore


def test_ids_start_at_one():
    store = TodoStore()
    assert create_todo(store, "a")["id"] == 1
    assert create_todo(store, "b")["id"] == 2


def test_empty_title_rejected():
    with pytest.raises(ValueError):
        create_todo(TodoStore(), "   ")


def test_complete_marks_done():
    store = TodoStore()
    todo = create_todo(store, "write tests")
    assert complete_todo(store, todo["id"])["done"] is True


def test_unknown_id_raises():
    with pytest.raises(KeyError):
        complete_todo(TodoStore(), 42)


def test_list_hides_done_by_default():
    store = TodoStore()
    create_todo(store, "open")
    complete_todo(store, create_todo(store, "closed")["id"])
    assert [t["title"] for t in list_todos(store)] == ["open"]


def test_list_can_include_done():
    store = TodoStore()
    create_todo(store, "open")
    complete_todo(store, create_todo(store, "closed")["id"])
    assert len(list_todos(store, include_done=True)) == 2
'''

PLAN_TASKS = [
    {"id": "model", "role": "coder", "deps": ["plan"], "task": "Write model.py exactly as in spec.md"},
    {"id": "api", "role": "coder", "deps": ["plan"], "task": "Write api.py exactly as in spec.md"},
    {"id": "tests", "role": "tester", "deps": ["plan"], "task": "Write test_todo.py covering spec.md"},
    {"id": "run_tests", "role": "tester", "deps": ["model", "api", "tests"], "task": "Run the test suite"},
    {"id": "review", "role": "reviewer", "deps": ["run_tests"], "task": "Review model.py and api.py against spec.md"},
]

SCRIPT = {
    "plan": [
        R("Workspace first: what already exists?", "list_files"),
        R("Pull only the conventions that apply, not the whole knowledge base.",
          "search_docs", {"query": "api error handling return values"}),
        R("Fix the interfaces up front so three workers can build in parallel.",
          "write_file", {"path": "spec.md", "content": SPEC}),
        R("Record the key decision in persistent memory.",
          "remember", {"note": "DECISION: spec.md is the contract; ids start at 1"}),
        R("Model, API and tests only share the spec, so they can run in parallel.",
          "finish", {"summary": "spec.md written; 5 tasks planned", "tasks": PLAN_TASKS}),
    ],
    "model": [
        R("Read the contract, nothing else.", "read_file", {"path": "spec.md"}),
        R("Write the model.", "write_file", {"path": "model.py", "content": MODEL_BROKEN}),
        R("The hook reports a syntax error: missing colon. Rewrite the file.",
          "write_file", {"path": "model.py", "content": MODEL}),
        R("Syntax OK. Done.", "finish", {"summary": "model.py: Todo + TodoStore (add/get/all)"}),
    ],
    "api": [
        R("Read the contract. model.py may not exist yet; the spec is enough.",
          "read_file", {"path": "spec.md"}),
        R("Check conventions for errors and return types.",
          "search_docs", {"query": "error handling return values dicts"}),
        R("Write the API layer.", "write_file", {"path": "api.py", "content": API}),
        R("Done.", "finish", {"summary": "api.py: create_todo, complete_todo, list_todos"}),
    ],
    "tests": [
        R("Read the contract.", "read_file", {"path": "spec.md"}),
        R("What should the tests cover?", "search_docs", {"query": "testing what to cover flags"}),
        R("One behaviour per test, every flag covered.",
          "write_file", {"path": "test_todo.py", "content": TESTS}),
        R("Done.", "finish", {"summary": "test_todo.py: 6 tests"}),
    ],
    "run_tests": [
        R("Run the suite.", "run_tests"),
        R("Reporting the result verbatim.", "finish", {"summary": "suite executed"}),
    ],
    "fix": [
        R("The failure is about include_done. Search before opening anything.",
          "grep", {"pattern": "include_done", "path": "api.py"}),
        R("Open just those lines.", "read_file", {"path": "api.py", "start": 14, "end": 15}),
        R("The filter is inverted: it keeps done items. It should keep open ones.",
          "edit_file", {"path": "api.py", "old": "if include_done or t.done]",
                        "new": "if include_done or not t.done]"}),
        R("One-line fix, syntax OK.", "finish", {"summary": "api.py: fixed inverted filter in list_todos"}),
    ],
    "review": [
        R("Check the contract.", "read_file", {"path": "spec.md"}),
        R("Check the model against it.", "read_file", {"path": "model.py"}),
        R("Check the API against it.", "read_file", {"path": "api.py"}),
        R("Do the tests cover every documented error?", "read_file", {"path": "test_todo.py"}),
        R("Errors, ids and filters match the spec. Tests are green.",
          "finish", {"summary": "matches spec; approve", "verdict": "approve"}),
    ],
}
