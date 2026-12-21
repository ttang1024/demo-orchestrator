from dataclasses import dataclass, asdict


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
