# API conventions

## Error handling
Raise ValueError for invalid input such as an empty title.
Raise KeyError when an id does not exist. Never return None for errors.

## Return values
API functions return plain dicts (use Todo.to_dict()), never model objects.

## Listing
List endpoints hide completed items unless include_done=True is passed.
