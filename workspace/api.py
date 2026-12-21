from model import TodoStore


def create_todo(store: TodoStore, title: str) -> dict:
    return store.add(title).to_dict()


def complete_todo(store: TodoStore, todo_id: int) -> dict:
    todo = store.get(todo_id)
    todo.done = True
    return todo.to_dict()


def list_todos(store: TodoStore, include_done: bool = False) -> list[dict]:
    return [t.to_dict() for t in store.all() if include_done or not t.done]
