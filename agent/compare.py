"""Compare saved runs on the same cases: python -m agent.compare rules.json local.json hosted.json"""
import argparse
import json
from pathlib import Path

from .evals import summary


def main():
    p = argparse.ArgumentParser()
    p.add_argument("files", nargs="+")
    runs = {}
    for path in p.parse_args().files:
        with open(path, encoding="utf-8") as f:
            runs[Path(path).stem] = json.load(f)
    if len({frozenset(r["id"] for r in rows) for rows in runs.values()}) > 1:
        raise SystemExit("These runs cover different cases. Use the same --split and --limit for each.")
    print(f"{'run':<20}{'notes':>10}{'records':>10}{'wrongly paid':>14}{'wrongly refused':>17}{'reviewed':>10}{'s/claim':>9}{'calls':>7}{'tokens/claim':>14}")
    for name, rows in runs.items():
        s, notes = summary(rows), summary([r for r in rows if r["group"] != "records"])
        n = s["n"]
        tokens = sum(r.get("tokens_in", 0) + r.get("tokens_out", 0) for r in rows) / n
        print(f"{name[:19]:<20}{notes['correct']:>6}/{notes['n']:<3}{s['correct'] - notes['correct']:>6}/{n - notes['n']:<3}"
              f"{s['wrongly_paid']:>14}{s['wrongly_refused']:>17}{s['reviewed']:>10}"
              f"{sum(r.get('seconds', 0) for r in rows) / n:>9.1f}{sum(r.get('calls', 0) for r in rows):>7}{tokens:>14,.0f}")
    print("\nCases where the runs disagree:")
    by_id = {name: {r["id"]: r for r in rows} for name, rows in runs.items()}
    for r in next(iter(runs.values())):
        got = {name: rows[r["id"]]["got"] for name, rows in by_id.items()}
        if len(set(got.values())) > 1:
            print(f"- {r['id']} (wanted {r['want']}): " + ", ".join(f"{k} {v}" for k, v in got.items()) + f"\n    {r['note']}")


if __name__ == "__main__":
    main()
