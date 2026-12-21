import pytest

from dag import DAG, DONE, PENDING, CycleError


def diamond():
    d = DAG()
    d.add_node("plan", "planner", "p")
    d.add_node("model", "coder", "m", ["plan"])
    d.add_node("api", "coder", "a", ["plan"])
    d.add_node("tests", "tester", "t", ["plan"])
    d.add_node("run", "tester", "r", ["model", "api", "tests"])
    return d


def test_topological_order_respects_dependencies():
    order = diamond().topological_order()
    assert order[0] == "plan" and order[-1] == "run"
    assert all(order.index(x) < order.index("run") for x in ("model", "api", "tests"))


def test_unknown_dependency_rejected():
    with pytest.raises(KeyError):
        DAG().add_node("a", "coder", "x", ["missing"])


def test_cycle_detected_and_rolled_back():
    d = diamond()
    with pytest.raises(CycleError):
        d.add_dependency("plan", "run")
    assert d.nodes["plan"].deps == []      # the bad edge was not kept
    d.check_acyclic()


def test_ready_nodes_are_the_parallel_frontier():
    d = diamond()
    assert [n.id for n in d.ready()] == ["plan"]
    d.nodes["plan"].status = DONE
    assert {n.id for n in d.ready()} == {"model", "api", "tests"}
    d.nodes["model"].status = DONE
    d.nodes["api"].status = DONE
    assert {n.id for n in d.ready()} == {"tests"}


def test_run_parallel_runs_concurrently_and_keeps_order():
    import threading
    d = diamond()
    d.nodes["plan"].status = DONE
    barrier = threading.Barrier(3, timeout=2)   # deadlocks unless all 3 run at once
    out = d.run_parallel(d.ready(), lambda n: (barrier.wait(), n.id)[1])
    assert out == ["model", "api", "tests"]


def test_replace_dependency_for_dynamic_fix_nodes():
    d = diamond()
    d.add_node("review", "reviewer", "rv", ["run"])
    d.add_node("fix_1", "coder", "f", ["model", "api", "tests"])
    d.add_node("run_2", "tester", "r2", ["fix_1"])
    d.replace_dependency("review", "run", "run_2")
    assert d.nodes["review"].deps == ["run_2"]
    assert d.topological_order().index("run_2") < d.topological_order().index("review")


def test_roundtrip_through_dict_for_checkpoints():
    d = diamond()
    d.nodes["plan"].status = DONE
    d2 = DAG.from_dict(d.to_dict())
    assert d2.nodes["plan"].status == DONE
    assert d2.nodes["model"].status == PENDING
    assert d2.topological_order() == d.topological_order()
