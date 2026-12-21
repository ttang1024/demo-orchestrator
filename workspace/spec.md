# Spec: todo service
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
