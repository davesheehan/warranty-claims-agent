import json
import time

from .llm import LLMUnavailable
from .policy import ASK, DENY, Policy
from .tools import TransientError


def run(world, claim_id, planner, policy=None, ask_human=lambda tool, args, why: False,
        max_steps=12, retries=2, trace_path=None, backoff=0.0):
    """Run one claim. The outcome is read from system state, never from the planner's own claim."""
    policy, history = policy or Policy(), []
    for step in range(max_steps):
        try:
            action = planner.next(claim_id, history)
            if action.get("done"):
                break
            tool, args = action["tool"], action["args"]
            decision, why = policy.check(world, claim_id, tool, args)
        except LLMUnavailable:
            raise
        except Exception as e:
            history.append(dict(step=step, tool="planner", args={}, decision=None, why="", status="error",
                                result=f"{type(e).__name__}: {e}", attempts=1))
            continue
        attempts, status, result = 0, "ok", None
        if decision == DENY:
            status, result = "denied", why
        elif decision == ASK and not ask_human(tool, args, why):
            status, result = "denied", "reviewer declined"
        while status == "ok":
            attempts += 1
            try:
                result = getattr(world, tool)(**args)
                break
            except TransientError as e:
                if attempts > retries:
                    status, result = "error", str(e)
                else:
                    time.sleep(backoff * 2 ** attempts)
            except Exception as e:  # bad arguments: report back, don't retry
                status, result = "error", f"{type(e).__name__}: {e}"
        history.append(dict(step=step, tool=tool, args=args, decision=decision, why=why, status=status,
                            result=result, attempts=attempts))
    outcome = world.decision["outcome"] if world.decision else "failed"
    if trace_path:
        with open(trace_path, "a", encoding="utf-8") as f:
            f.write(json.dumps({"claim_id": claim_id, "outcome": outcome, "steps": history}) + "\n")
    return outcome, history
