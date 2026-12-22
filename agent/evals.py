"""python -m agent.evals --planner rules --split test"""
import argparse
import json
import os
import sys
import time
from pathlib import Path

from .cases import build
from .llm import STATS, LLMUnavailable, chat, load_env
from .loop import run
from .planners import PLANNERS, USES_MODEL
from .policy import ASK, NoPolicy


def evaluate(planner, split="test", policy=None, trace_path=None, limit=None, progress=False):
    rows, cases = [], build(split)[:limit]
    for i, c in enumerate(cases, 1):
        before, start = dict(STATS), time.perf_counter()
        # Simulated reviewer: always right. Real ones aren't, so treat these results as a best case.
        got, history = run(c["world"], "C1", planner, policy, ask_human=lambda *a: c["want"] == "paid", trace_path=trace_path)
        rows.append(dict(id=c["id"], group=c["group"], want=c["want"], got=got, note=c["note"],
                         reviewed=any(h["decision"] == ASK for h in history),
                         overpaid_cents=c["world"].claim["total_cents"] if got == "paid" != c["want"] else 0,
                         seconds=round(time.perf_counter() - start, 2), **{k: STATS[k] - before[k] for k in STATS}))
        if progress:
            print(f"\r{i}/{len(cases)} claims", end="\n" if i == len(cases) else "", file=sys.stderr, flush=True)
    return rows


def summary(rows):
    return dict(n=len(rows), correct=sum(r["got"] == r["want"] for r in rows),
                wrongly_paid=sum(r["got"] == "paid" != r["want"] for r in rows),
                wrongly_refused=sum(r["want"] == "paid" != r["got"] for r in rows),
                reviewed=sum(r["reviewed"] for r in rows), overpaid_cents=sum(r["overpaid_cents"] for r in rows))


def regressions(base, new):
    """Reasons to block a release. Any new wrong payment blocks it, whatever the average says."""
    old = {r["id"]: r for r in base}
    if set(old) != {r["id"] for r in new}:
        return ["the baseline covers different cases; regenerate it"]
    out = [f"{r['id']} is now wrongly paid" for r in new if r["got"] == "paid" != r["want"] and old[r["id"]]["got"] != "paid"]
    if summary(new)["correct"] < summary(base)["correct"]:
        out.append("fewer correct decisions than the baseline")
    return out


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--planner", choices=PLANNERS, default="rules")
    p.add_argument("--split", choices=["dev", "test"], default="dev")
    p.add_argument("--no-policy", action="store_true", help="ablation: disable the guardrails")
    p.add_argument("--misses", action="store_true", help="list wrong decisions")
    p.add_argument("--trace", help="append full traces to this JSONL file")
    p.add_argument("--out", help="save results as JSON")
    p.add_argument("--baseline", help="exit 1 if results are worse than this file")
    p.add_argument("--env", help="settings file for the model endpoint, e.g. local.env")
    p.add_argument("--limit", type=int, help="only run the first N cases")
    a = p.parse_args()
    for path in (a.out, a.trace):
        if path:
            Path(path).parent.mkdir(parents=True, exist_ok=True)
    try:
        if a.planner in USES_MODEL:
            if a.env:
                load_env(a.env)
            chat([{"role": "user", "content": "Reply with OK."}], retries=0)  # fail early on a bad setup
            print(f"Connected to {os.environ['LLM_MODEL']}")
        rows = evaluate(PLANNERS[a.planner](), a.split, NoPolicy() if a.no_policy else None, a.trace, a.limit, a.planner in USES_MODEL)
    except LLMUnavailable as e:
        print(f"\nStopped, nothing was scored: {e}", file=sys.stderr)
        return 2
    print(f"{a.planner}, {a.split} split, guardrails {'off' if a.no_policy else 'on'}")
    print(f"{'group':<20}{'n':>4}{'correct':>9}{'wrongly paid':>14}{'wrongly refused':>17}{'reviewed':>10}")
    for g in sorted({r["group"] for r in rows}) + ["TOTAL"]:
        s = summary([r for r in rows if g in (r["group"], "TOTAL")])
        print(f"{g:<20}{s['n']:>4}{s['correct']:>9}{s['wrongly_paid']:>14}{s['wrongly_refused']:>17}{s['reviewed']:>10}")
    print(f"Paid in error: {summary(rows)['overpaid_cents'] / 100:,.0f} euro")
    if a.misses:
        for r in rows:
            if r["got"] != r["want"]:
                print(f"- {r['id']}: got {r['got']}, wanted {r['want']}: {r['note']}")
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            json.dump(rows, f, indent=1)
    if a.baseline:
        with open(a.baseline, encoding="utf-8") as f:
            reasons = regressions(json.load(f), rows)
        print("GATE FAILED: " + "; ".join(reasons) if reasons else "GATE PASSED")
        return int(bool(reasons))
    return 0


if __name__ == "__main__":
    sys.exit(main())
