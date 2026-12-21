"""One command for everything.

  python run_demo.py                 run the tests, then the full demo
  python run_demo.py run [GOAL]      run the demo (mock LLM by default)
  python run_demo.py run --crash-after-wave 2   simulate a crash after wave 2
  python run_demo.py resume          continue from state.json
  python run_demo.py status          print the DAG from state.json
  python run_demo.py test            run the unit tests

Set AGENT_LLM=claude to use the real API instead of the scripted mock.
"""
import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).parent
sys.path.insert(0, str(ROOT))

from dag import DAG  # noqa: E402
from llm import make_llm  # noqa: E402
from mock_script import SCRIPT  # noqa: E402
from orchestrator import Orchestrator, SimulatedCrash  # noqa: E402
from ui import UI  # noqa: E402

DEFAULT_GOAL = "Build a tiny todo service: model, API and tests"


def make(events="events.jsonl"):
    mode = "claude" if os.environ.get("AGENT_LLM") == "claude" else "mock"
    ui = UI(ROOT / "runs" / events)
    return Orchestrator(ROOT, make_llm(SCRIPT), ui, mode), ui


def cmd_run(goal, crash_after_wave=None, events="events.jsonl"):
    orch, ui = make(events)
    orch.start(goal)
    try:
        return 0 if orch.run(crash_after_wave) else 1
    except SimulatedCrash as e:
        ui.line((" ✗✗✗  ", "#FF5252", True), (f"{e} — process killed", "#FF5252", True))
        ui.event("crash", wave=orch.wave)
        return 2


def cmd_resume(events="events.jsonl"):
    orch, ui = make(events)
    if events != "events.jsonl":   # separate log for the resumed session
        ui.reset_events()
    orch.resume()
    return 0 if orch.run() else 1


def cmd_status():
    state = json.loads((ROOT / "state.json").read_text())
    dag = DAG.from_dict(state["dag"])
    UI(ROOT / "runs" / "status.jsonl").dag_table(dag)
    return 0


def cmd_test():
    return subprocess.call([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider",
                            str(ROOT / "tests")])


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd")
    r = sub.add_parser("run")
    r.add_argument("goal", nargs="?", default=DEFAULT_GOAL)
    r.add_argument("--crash-after-wave", type=int)
    r.add_argument("--events", default="events.jsonl")
    rs = sub.add_parser("resume")
    rs.add_argument("--events", default="events.jsonl")
    sub.add_parser("status")
    sub.add_parser("test")
    a = p.parse_args(argv)
    if a.cmd == "run":
        return cmd_run(a.goal, a.crash_after_wave, a.events)
    if a.cmd == "resume":
        return cmd_resume(a.events)
    if a.cmd == "status":
        return cmd_status()
    if a.cmd == "test":
        return cmd_test()
    return cmd_test() or cmd_run(DEFAULT_GOAL)


if __name__ == "__main__":
    sys.exit(main())
