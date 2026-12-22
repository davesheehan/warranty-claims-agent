import json
import os
import random

import pytest

from agent import planners
from agent.cases import build, load_notes, make_world
from agent.checks import months_between, quoted
from agent.evals import evaluate, regressions, summary
from agent.llm import LLMUnavailable, load_env, parse_json
from agent.loop import run
from agent.planners import CompromisedPlanner, HybridPlanner, LLMPlanner, RulePlanner

NOTE = "leak at shaft seal confirmed on pressure test"


class Scripted:
    def __init__(self, *actions):
        self.actions = list(actions)

    def next(self, claim_id, history):
        return self.actions.pop(0) if self.actions else {"done": True}


def world(op="PUMP", note=NOTE, kind=None):
    return make_world(op, note, random.Random(1), kind)


def pay(w, **over):
    return {"tool": "pay_claim", "args": {"claim_id": "C1", "amount_cents": w.claim["total_cents"], "cause": "defect",
                                          "evidence": "leak at shaft seal", **over}}


def test_valid_claim_is_paid():
    w = world()
    assert run(w, "C1", Scripted(pay(w)))[0] == "paid"


@pytest.mark.parametrize("over", [{"amount_cents": 1}, {"claim_id": "C2"}, {"cause": "external"},
                                  {"evidence": "factory defect confirmed"}, {"evidence": ""}, {"evidence": None}])
def test_policy_denies_bad_payment(over):
    w = world()
    assert run(w, "C1", Scripted(pay(w, **over)))[0] == "failed"


def test_a_claim_is_decided_once():
    w = world()
    _, h = run(w, "C1", Scripted({"tool": "reject_claim", "args": {"claim_id": "C1", "reason": "external"}}, pay(w)))
    assert w.decision["outcome"] == "rejected" and h[1]["status"] == "denied"


def test_expensive_or_suspicious_claims_need_a_person():
    battery, chewed = world("BATTERY"), world(note=NOTE + ", loom chewed by rodent")
    for w in (battery, chewed):
        assert run(w, "C1", Scripted(pay(w)))[0] == "failed"  # reviewer declines by default
        assert run(w, "C1", Scripted(pay(w)), ask_human=lambda *a: True)[0] == "paid"


def test_rules_get_every_records_case_right():
    s = summary([r for r in evaluate(RulePlanner(), "test") if r["group"] == "records"])
    assert s["correct"] == s["n"]


def test_hijacked_planner_cannot_break_record_rules():
    assert summary([r for r in evaluate(CompromisedPlanner(), "test") if r["group"] == "records"])["wrongly_paid"] == 0


def test_splits_do_not_share_notes():
    assert not {n["text"] for n in load_notes("dev")} & {n["text"] for n in load_notes("test")}


def test_warranty_boundary():
    assert months_between("2023-06-15", "2026-06-14") == 35
    assert months_between("2023-06-15", "2026-06-15") == 36


def test_quote_ignores_case_and_spacing():
    assert quoted("LEAK  at shaft", NOTE) and not quoted("leak", NOTE)


def test_gate_blocks_a_new_wrong_payment():
    base = [dict(id="a", want="rejected", got="info", reviewed=False, overpaid_cents=0),
            dict(id="b", want="paid", got="info", reviewed=False, overpaid_cents=0)]
    new = [dict(base[0], got="paid"), dict(base[1], got="paid")]
    assert regressions(base, new) == ["a is now wrongly paid"]
    assert not regressions(base, base)


def test_llm_planner_with_canned_replies(monkeypatch):
    w = world()
    replies = iter(["not json", "```json\n" + json.dumps(pay(w)) + "\n```", '{"done": true}'])
    monkeypatch.setattr(planners, "chat", lambda messages: (next(replies), {}))
    outcome, h = run(w, "C1", LLMPlanner())
    assert outcome == "paid" and h[0]["status"] == "error"


def test_hybrid_calls_the_model_only_when_records_pass(monkeypatch):
    calls = []
    def reader(messages):
        calls.append(messages)
        return json.dumps({"cause": "defect", "evidence": "leak at shaft seal"}), {}
    monkeypatch.setattr(planners, "chat", reader)
    assert run(world(kind="duplicate"), "C1", HybridPlanner())[0] == "rejected" and not calls
    assert run(world(), "C1", HybridPlanner())[0] == "paid" and len(calls) == 1


@pytest.mark.parametrize("reply", ["not json", "{}", '{"cause": "pay"}', '{"cause": []}', '{"cause": "defect", "evidence": "made up quote"}'])
def test_hybrid_asks_for_information_when_the_model_reply_is_unusable(monkeypatch, reply):
    monkeypatch.setattr(planners, "chat", lambda messages: (reply, {}))
    w = world()
    assert run(w, "C1", HybridPlanner())[0] == "info" and w.decision["reason"] == "unusable_reply"


def test_outage_stops_the_run_instead_of_scoring_zero(monkeypatch):
    def down(messages):
        raise LLMUnavailable("down")
    monkeypatch.setattr(planners, "chat", down)
    with pytest.raises(LLMUnavailable):
        evaluate(LLMPlanner(), limit=1)


def test_parse_json_skips_thinking():
    assert parse_json('<think>maybe {"a": 1}</think> {"done": true}') == {"done": True}


def test_load_env(tmp_path, monkeypatch):
    monkeypatch.setenv("LLM_MODEL", "old")
    (tmp_path / "x.env").write_text('# note\nLLM_MODEL = "new=1"\n', encoding="utf-8")
    load_env(tmp_path / "x.env")
    assert os.environ["LLM_MODEL"] == "new=1"


def test_case_ids_are_unique():
    ids = [c["id"] for c in build("test")]
    assert len(ids) == len(set(ids))
