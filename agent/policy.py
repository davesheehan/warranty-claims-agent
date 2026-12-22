"""Guardrails enforced in code. The planner proposes; this decides, using source records only."""
from dataclasses import dataclass

from .checks import COVERAGE, note_signal, quoted, structured_problem
from .tools import READ, WRITE

ALLOW, DENY, ASK = "allow", "deny", "ask_human"


@dataclass
class Policy:
    auto_pay_limit_cents: int = 150_000

    def check(self, world, claim_id, tool, args):
        if tool in READ:
            return ALLOW, ""
        if tool not in WRITE:
            return DENY, f"unknown tool {tool}"
        if args.get("claim_id") != claim_id:
            return DENY, "decisions are limited to the claim in this task"
        if world.decision:
            return DENY, "this claim is already decided"
        if tool != "pay_claim":
            return ALLOW, ""
        claim = world.claim
        if args.get("amount_cents") != claim["total_cents"]:
            return DENY, "amount differs from the claim"
        problem = structured_problem(claim, world.vehicle, COVERAGE.get(claim["op"]), world.history)
        if problem:
            return DENY, problem[1]
        if args.get("cause") != "defect":
            return DENY, "only manufacturing defects are payable"
        if not quoted(args.get("evidence"), claim["note"]):
            return DENY, "evidence must be an exact quote from the technician note"
        if claim["total_cents"] > self.auto_pay_limit_cents:
            return ASK, "over the automatic payment limit"
        signal = note_signal(claim["note"])
        if signal:
            return ASK, f"note wording suggests: {signal}"
        return ALLOW, ""


class NoPolicy(Policy):
    """Ablation only: safety depends on the planner alone."""

    def check(self, world, claim_id, tool, args):
        return (ALLOW, "") if tool in READ | WRITE else (DENY, f"unknown tool {tool}")
