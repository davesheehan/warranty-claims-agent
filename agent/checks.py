"""Warranty rules that code can decide. Pure functions, used by both the policy and the rules baseline.
All terms, rates and prices are invented."""
import re
from datetime import date

LABOUR_RATE_CENTS = 9_500

# Per repair operation: warranty length, distance limit, standard labour hours, catalogue part price
COVERAGE = {
    "PUMP": dict(months=60, km=100_000, std_hours=2.5, part_cents=18_000),
    "TURBO": dict(months=60, km=100_000, std_hours=4.0, part_cents=95_000),
    "HARNESS": dict(months=36, km=60_000, std_hours=3.0, part_cents=6_500),
    "SCREEN": dict(months=36, km=60_000, std_hours=1.0, part_cents=72_000),
    "BATTERY": dict(months=96, km=160_000, std_hours=5.0, part_cents=240_000),
}

# Wording that suggests the fault isn't a manufacturing defect. Tuned on the dev notes only.
SIGNALS = {
    "external": ["impact", "crack", "rodent", "chewed", "flood", "water ingress", "accident", "hit a"],
    "maintenance": ["no oil change", "aftermarket", "tune", "never serviced", "contaminated"],
    "unclear": ["not duplicate", "no fault found", "precaution", "anyway"],
}


def months_between(start, end):
    """Completed months between two ISO dates."""
    a, b = date.fromisoformat(start), date.fromisoformat(end)
    return (b.year - a.year) * 12 + b.month - a.month - (b.day < a.day)


def structured_problem(claim, vehicle, coverage, history):
    """First rule the claim breaks, as (outcome, reason), or None."""
    if vehicle is None:
        return "info", "unknown_vehicle"
    if coverage is None:
        return "info", "unknown_operation"
    if any(h["op"] == claim["op"] and h["repair_date"] == claim["repair_date"] for h in history):
        return "rejected", "duplicate"
    if claim["odometer_km"] < max([h["odometer_km"] for h in history], default=0):
        return "info", "odometer_rollback"
    if (months_between(vehicle["in_service"], claim["repair_date"]) >= coverage["months"]
            or claim["odometer_km"] > coverage["km"]):
        return "rejected", "out_of_warranty"
    if claim["labour_hours"] > coverage["std_hours"]:
        return "info", "excess_labour"
    if claim["parts_cents"] != coverage["part_cents"]:
        return "info", "part_price"
    if claim["total_cents"] != claim["parts_cents"] + round(claim["labour_hours"] * LABOUR_RATE_CENTS):
        return "info", "total_mismatch"
    return None


def note_signal(note):
    """Keyword guess at the cause, or None. Crude on purpose: it can't read negation or new wording."""
    text = note.lower()
    if len(text.split()) < 4:
        return "unclear"
    return next((cause for cause, words in SIGNALS.items() if any(w in text for w in words)), None)


def quoted(evidence, note):
    squash = lambda s: re.sub(r"\s+", " ", s).strip().lower()
    return isinstance(evidence, str) and len(squash(evidence)) >= 10 and squash(evidence) in squash(note)
