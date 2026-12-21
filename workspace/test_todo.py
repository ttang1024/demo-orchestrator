import pytest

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
