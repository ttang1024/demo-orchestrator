# demo-orchestrator

A small, readable multi-agent coding orchestrator, built for the video
"How AI Coding Agents Really Work". No frameworks: Python 3.10+, `rich`, `pytest`.

```bash
python run_demo.py                          # unit tests, then the full demo
python run_demo.py run "Build a tiny todo service: model, API and tests"
python run_demo.py run --crash-after-wave 2 # simulate a crash...
python run_demo.py resume                   # ...and resume from state.json
python run_demo.py status                   # DAG status from the checkpoint
python run_demo.py test                     # tests for dag.py and context.py
```

| file | what it shows |
|---|---|
| `agent.py` | the agent loop: observe → think → act → observe, with stop conditions |
| `roles.py` | Planner / Coder / Tester / Reviewer: narrow prompt + least-privilege tools |
| `dag.py` | DAG with cycle check, topological sort, ready frontier, parallel run |
| `orchestrator.py` | plan → DAG, verification gates, retries, dynamic fix nodes, checkpoints |
| `context.py` | token estimate, compaction, NOTES.md memory, isolated contexts |
| `tools.py` | tools, path sandbox, write globs, post-edit hook, human approval, retrieval |
| `llm.py` / `mock_script.py` | deterministic mock LLM (default) and optional real API |

**Mock mode is a script, not a model.** It replays fixed replies so the demo is
offline and reproducible. The verification is real: pytest actually runs, fails on a
planted bug, and passes after the fix node edits the code.

Real model (optional): `pip install anthropic`, set credentials, then
`AGENT_LLM=claude python run_demo.py run "your goal"` (model: `AGENT_MODEL`,
default `claude-opus-5-5`). The real-API path is a minimal adapter and was not used
for the video.

Simplifications, on purpose: token counts are estimates (~4 chars/token); the
scheduler runs in "waves" (a production scheduler starts each node as soon as its own
dependencies finish); compaction is extractive rather than model-written.

Every printed line is also recorded to `runs/events.jsonl` so the video can replay
the exact run.
