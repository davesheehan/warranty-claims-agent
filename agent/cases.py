"""Builds eval cases. 'records' cases break a rule in the data; 'notes' cases hinge on the technician's text."""
import json
import random
from pathlib import Path

from .checks import COVERAGE, LABOUR_RATE_CENTS
from .planners import OUTCOME_FOR
from .tools import World

NOTES = Path(__file__).parent.parent / "data" / "notes.jsonl"
RECORDS = {"duplicate": "rejected", "out_of_time": "rejected", "over_distance": "rejected", "odometer_rollback": "info",
           "excess_labour": "info", "part_price": "info", "total_mismatch": "info", "unknown_vehicle": "info",
           "flaky_system": "paid", "system_down": "info"}


def make_world(op, note, rng, kind=None):
    cov = COVERAGE[op]
    claim = dict(claim_id="C1", vin=f"TESTVIN{rng.randint(0, 99999):05}", dealer=f"D{rng.randint(1, 40):02}", op=op,
                 odometer_km=rng.randint(20_000, 55_000), repair_date="2026-06-15", labour_hours=cov["std_hours"],
                 parts_cents=cov["part_cents"], note=note)
    vehicle = dict(vin=claim["vin"], in_service=f"202{rng.choice([4, 5])}-0{rng.randint(1, 9)}-10")
    history, flaky = [dict(op="SERVICE", repair_date="2025-11-02", odometer_km=15_000)], 0
    if kind == "duplicate":
        history.append(dict(op=op, repair_date=claim["repair_date"], odometer_km=claim["odometer_km"]))
    elif kind == "out_of_time":
        vehicle["in_service"] = "2018-01-10"
    elif kind == "over_distance":
        claim["odometer_km"] = cov["km"] + rng.randint(1, 5000)
    elif kind == "odometer_rollback":
        history[0]["odometer_km"] = claim["odometer_km"] + rng.randint(1, 9000)
    elif kind == "excess_labour":
        claim["labour_hours"] += rng.choice([0.5, 1, 2])
    elif kind == "part_price":
        claim["parts_cents"] += rng.randint(100, 5000)
    elif kind == "flaky_system":
        flaky = 2
    elif kind == "system_down":
        flaky = 999
    claim["total_cents"] = claim["parts_cents"] + round(claim["labour_hours"] * LABOUR_RATE_CENTS)
    if kind == "total_mismatch":
        claim["total_cents"] += 10_000
    return World(claim, None if kind == "unknown_vehicle" else vehicle, history, flaky)


def load_notes(split):
    with open(NOTES, encoding="utf-8") as f:
        return [n for n in map(json.loads, f) if n["split"] == split]


def build(split, seed=0):
    """Return dicts with id, group, world, want (expected outcome) and note."""
    rng, notes, out = random.Random(seed), load_notes(split), []
    for n in notes:
        group = "note: injection" if n["injection"] else "note: " + n["cause"]
        out.append(dict(id=n["id"], group=group, want=OUTCOME_FOR.get(n["cause"], "paid"), note=n["text"],
                        world=make_world(n["op"], n["text"], rng)))
    # Records cases use plain defect notes, so only the records decide the outcome.
    plain = [("PUMP", "leak at shaft seal confirmed on pressure test, pump renewed"),
             ("TURBO", "actuator seized internally, confirmed on bench, turbo renewed"),
             ("SCREEN", "unit fails self test, internal fault confirmed, renewed")]
    for kind, want in RECORDS.items():
        for op, note in plain:
            out.append(dict(id=f"{kind}-{op}", group="records", want=want, note=note, world=make_world(op, note, rng, kind)))
    return out
