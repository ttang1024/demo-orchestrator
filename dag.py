"""A tiny DAG of tasks: nodes, dependency edges, cycle check, topological order,
and "ready" nodes that can run in parallel."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

PENDING, RUNNING, DONE, FAILED = "pending", "in_progress", "done", "failed"


class CycleError(ValueError):
    pass


@dataclass
class Node:
    id: str
    role: str
    task: str
    deps: list[str] = field(default_factory=list)
    status: str = PENDING
    attempts: int = 0
    output: str = ""


class DAG:
    def __init__(self):
        self.nodes: dict[str, Node] = {}

    def add_node(self, id, role, task, deps=()):
        if id in self.nodes:
            raise ValueError(f"duplicate node {id!r}")
        for d in deps:
            if d not in self.nodes:
                raise KeyError(f"{id!r} depends on unknown node {d!r}")
        self.nodes[id] = Node(id, role, task, list(deps))
        self.check_acyclic()
        return self.nodes[id]

    def add_dependency(self, node_id, dep_id):
        self.nodes[node_id].deps.append(dep_id)
        try:
            self.check_acyclic()
        except CycleError:
            self.nodes[node_id].deps.remove(dep_id)
            raise

    def replace_dependency(self, node_id, old, new):
        deps = self.nodes[node_id].deps
        deps[deps.index(old)] = new
        self.check_acyclic()

    def topological_order(self) -> list[str]:
        """Kahn's algorithm: repeatedly take nodes with no unmet dependencies."""
        indegree = {n: len(node.deps) for n, node in self.nodes.items()}
        children = {n: [] for n in self.nodes}
        for n, node in self.nodes.items():
            for d in node.deps:
                children[d].append(n)
        queue = [n for n, k in indegree.items() if k == 0]
        order = []
        while queue:
            n = queue.pop(0)
            order.append(n)
            for c in children[n]:
                indegree[c] -= 1
                if indegree[c] == 0:
                    queue.append(c)
        if len(order) != len(self.nodes):
            stuck = sorted(set(self.nodes) - set(order))
            raise CycleError(f"cycle among: {', '.join(stuck)}")
        return order

    def check_acyclic(self):
        self.topological_order()

    def ready(self) -> list[Node]:
        """Pending nodes whose dependencies are all done: safe to run in parallel."""
        return [
            node for node in (self.nodes[n] for n in self.topological_order())
            if node.status == PENDING
            and all(self.nodes[d].status == DONE for d in node.deps)
        ]

    def run_parallel(self, nodes, work, max_workers=4):
        """Run work(node) for each node concurrently; results come back in input order."""
        for node in nodes:
            node.status = RUNNING
        with ThreadPoolExecutor(max_workers=max_workers) as pool:
            return list(pool.map(work, nodes))

    def to_dict(self):
        return {n: vars(node) for n, node in self.nodes.items()}

    @classmethod
    def from_dict(cls, data):
        dag = cls()
        for n, d in data.items():
            dag.nodes[n] = Node(**d)
        dag.check_acyclic()
        return dag
