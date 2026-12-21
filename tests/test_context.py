from context import Context, Memory, count_tokens, summarize


def test_count_tokens_is_roughly_four_chars():
    assert count_tokens("x" * 400) == 100
    assert count_tokens("") == 1


def test_compaction_triggers_and_keeps_task_and_recent():
    ctx = Context("sys", limit=200, compact_at=0.75, keep_recent=2)
    ctx.add("user", "TASK: build it")
    for i in range(6):
        ctx.add("assistant", f"DECISION: choice {i}", tool="read_file", arg=f"f{i}")
        ctx.add("tool", "x" * 120)
    assert ctx.compactions >= 1
    assert ctx.messages[0]["content"] == "TASK: build it"
    assert ctx.messages[1]["content"].startswith("[summary of earlier turns]")
    assert ctx.used() <= 0.75 * ctx.limit + count_tokens("x" * 120)


def test_summary_keeps_decisions_and_drops_noise():
    s = summarize([
        {"role": "assistant", "content": "DECISION: ids start at 1", "tool": "write_file", "arg": "spec.md"},
        {"role": "tool", "content": "lots of raw output\nERROR: boom"},
    ])
    assert "DECISION: ids start at 1" in s and "ERROR: boom" in s
    assert "raw output" not in s
    assert "write_file(spec.md)" in s


def test_reminder_is_rendered_but_never_stored():
    ctx = Context("sys")
    ctx.add("user", "task")
    msgs = ctx.render("[reminder] goal")
    assert msgs[-1]["content"] == "[reminder] goal"
    assert len(ctx.messages) == 1


def test_fork_gives_isolated_context():
    ctx = Context("sys", limit=999)
    ctx.add("user", "secret parent detail")
    child = ctx.fork("child role")
    assert child.messages == [] and child.limit == 999 and child.system == "child role"


def test_memory_persists_on_disk(tmp_path):
    m = Memory(tmp_path / "NOTES.md")
    m.append("DECISION: use dicts")
    assert "DECISION: use dicts" in Memory(tmp_path / "NOTES.md").read()
