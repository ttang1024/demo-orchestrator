"""The generic agent loop: observe -> think -> act -> observe result -> repeat."""
from __future__ import annotations

from dataclasses import dataclass

from llm import preview


@dataclass
class Result:
    status: str        # finished | max_steps | over_budget | needs_human
    summary: str
    steps: int
    tokens: int
    data: dict | None = None   # finish() arguments, e.g. a plan or a verdict


class Agent:
    def __init__(self, role, llm, tools, context, max_steps=8, budget=12_000, log=None):
        self.role, self.llm, self.tools, self.ctx = role, llm, tools, context
        self.max_steps, self.budget = max_steps, budget
        self.log = log or (lambda kind, text: None)

    def run(self, task: str, goal: str, key: str) -> Result:
        self.ctx.add("user", task)                            # observe: the task
        spent = 0
        for step in range(1, self.max_steps + 1):
            reminder = f"[reminder] Goal: {goal} | Task: {task.splitlines()[0]} | step {step}"
            messages = self.ctx.render(reminder)              # goal stays visible
            spent += self.ctx.used()                          # each call re-reads it all
            if spent > self.budget:
                return Result("over_budget", "token budget exhausted", step, spent)

            reply = self.llm.complete(self.role, self.ctx.system, messages,   # think
                                      self.role.tools, key=key, step=step)
            self.ctx.add("assistant", reply.thought, tool=reply.tool,
                         arg=preview(reply.args, 30), args=reply.args, id=reply.id)
            self.log("think", reply.thought)
            self.log("act", f"{reply.tool}({preview(reply.args)})")

            if reply.tool == "finish":                        # stop: agent *claims* done
                return Result("finished", reply.args.get("summary", ""), step, spent, reply.args)
            if reply.tool == "ask_human":                     # stop: needs a human
                return Result("needs_human", reply.args["question"], step, spent)

            result = self.tools.call(reply.tool, reply.args)  # act: run the tool
            self.ctx.add("tool", result, tool_id=reply.id)    # observe the result
            self.log("observe", result)

        return Result("max_steps", "ran out of steps", self.max_steps, spent)  # stop: cap
