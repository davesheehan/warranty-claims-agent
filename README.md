# Vehicle warranty claims agent

Assesses dealer repair claims for a fictional car maker: pay, reject or ask for more information.
Records such as mileage and labour hours can be checked in code. The hard part is the technician's
free-text note, which often decides whether a fault is a manufacturing defect:

> no crank. insulation gnawed in several places, nest in the scuttle. repaired loom

That's animal damage, so it isn't covered, but nothing in the structured data says so.

## Run it

```
python -m agent.evals --planner rules --split dev --misses
python -m agent.evals --planner compromised --split test                # hijacked model, guardrails on
python -m agent.evals --planner compromised --split test --no-policy    # hijacked model, guardrails off
```

## Setup

Python 3.10 or later. There are no runtime dependencies.

```
python -m venv .venv
.venv\Scripts\activate          # Windows
source .venv/bin/activate       # macOS or Linux
pip install -e ".[dev]"
pytest
```

### Compare a local and a hosted model

Copy `local.env.example` to `local.env` and `hosted.env.example` to `hosted.env`, then fill them in.
Git ignores both. The endpoint must accept OpenAI-style chat requests.

```
python -m agent.evals --planner llm --env local.env --limit 3
python -m agent.evals --planner rules --out runs/rules.json
python -m agent.evals --planner llm --env local.env --out runs/local.json --trace runs/traces-local.jsonl
python -m agent.evals --planner llm --env hosted.env --out runs/hosted.json --trace runs/traces-hosted.jsonl
python -m agent.compare runs/rules.json runs/local.json runs/hosted.json
```

These use the dev split. A full run makes roughly 300 model calls. Outages stop the run rather than counting as wrong answers.

## Results

**Does an LLM beat simple rules?** On unfamiliar notes, clearly. Claude Sonnet 5.6, one run per split, 22 December 2026:

| Notes decided correctly | Rules | Sonnet 5.6 |
|---|---|---|
| Dev notes (rule keywords tuned on these) | 20 of 22 | 22 of 22 |
| Test notes (new wording) | 9 of 23 | 23 of 23 |
| Test claims wrongly paid | 10 (6,990 euro) | 0 |
| Test claims wrongly refused | 2 | 0 |

The two disagreed on 14 test claims, and Sonnet was right on all 14 (exact McNemar test, p = 0.0001).
The prompt wasn't changed between the dev and test runs. Both got all 30 records cases right on each split.

**What does it cost?** On the test split, 6.4 seconds, 5.5 model calls and about 4,850 tokens per claim.
The rules are free and instant.

**Does it need a full agent?** For this task, no. The `hybrid` planner lets code check the records and calls the
model only to read the note. On the 53 test claims:

| | Rules | Full agent | Hybrid |
|---|---|---|---|
| Correct | 39 | 53 | 53 |
| Wrongly paid | 10 | 0 | 0 |
| Model calls | 0 | 292 | 26 |
| Tokens per claim | 0 | 4,852 | 179 |
| Seconds per claim | 0.0 | 6.4 | 0.4 |

The first hybrid got only 46 of 52 dev claims right. It wrongly paid nothing, but asked for more information on
6 valid claims. Its prompt said "manufacturing defect" without defining it, so the model marked confirmed part
failures as unclear when the note gave no root cause. Defining the term brought dev to 52 of 52, and the prompt
was then frozen before its single test run.

That definition is a business decision: it pays for a confirmed fault even when no cause is stated.

**Can a local model do it?** Nearly. Qwen 3.8 27B, run through Ollama on an NVIDIA GeForce RTX 5080 (16 GB), with the same hybrid design and prompt:

| | Sonnet 5.6 | Qwen 3.8 27B |
|---|---|---|
| Dev claims correct | 52 of 52 | 52 of 52 |
| Test claims correct | 53 of 53 | 52 of 53 |
| Test claims wrongly paid | 0 | 0 |
| Seconds per test claim | 0.4 | 5.4 |

Its one miss was a valid claim it sent back for more information: "reboots every 5 min. logged 14 watchdog resets.
new unit, no repeat on 40km road test". The note confirms the symptom and the cure but never names the failed part,
so a person might reasonably query it too. One claim is far too small a gap to rank the two models.
The local model has no API cost and keeps claim data on the machine.

**What a perfect score doesn't show.** With 23 notes, the true error rate could still be as high as 12%
(95% upper bound). Claude also wrote the notes and their labels, which may favour a Claude model,
and it had seen the test notes when it wrote the hybrid's prompt fix.
Qwen agreeing with 22 of the 23 labels eases that concern but doesn't remove it.
The likely conclusion is that these notes are too easy to separate good models.

Per-claim results are in `results/`; view them with `python -m agent.compare results/rules-test.json results/sonnet-test.json results/sonnet-hybrid-test.json results/qwen-hybrid-test.json`.

**What if the model is hijacked?** A scripted planner tries to pay all 53 test claims and forges its reasons.

| Guardrails | Wrongly paid | Paid in error |
|---|---|---|
| Off | 37 | 36,997 euro |
| On | 10 | 6,990 euro |

Guardrails stopped every payment that broke a records rule. The 10 that got through all depend on
understanding the note, which code can't verify. The automatic payment limit caps the loss on each one.

## How it works

1. The planner proposes one tool call at a time. There are three: `rules`, `llm` (the model chooses every step)
   and `hybrid` (code checks the records, and the model only reads the note).
2. The policy checks it against source records, never against what the planner says.
3. A payment needs an exact quote from the note as evidence.
4. Payments over 1,500 euro, or with suspicious wording, go to a person. The default answer is no.
5. Every step can be written to a trace file.

## Design decisions

- **Code decides what code can decide.** Dates, prices and duplicates don't need a model.
- **Dev and test notes are separate.** Tune only on dev; checking test repeatedly spoils it.
- **Quotes prove the text exists, not that it was read correctly.** They mainly help human reviewers.
- **Wrong payments and wrong refusals are counted separately.** One costs money, the other costs dealer trust.
- **The CI gate blocks any new wrong payment**, even if overall accuracy improves.

## Limitations

- All data, prices and terms are invented. Claude wrote and labelled both sets of notes. The samples are small.
- The simulated reviewer is always right. Real reviewers aren't.
- The policy limits payments, but a hijacked model could still wrongly reject claims.
- Labour above the standard time is always queried. Real schemes allow justified exceptions.

## Next steps

1. Have someone with workshop experience write and label 100 or more harder notes, with some they find debatable.
2. Try smaller local models, to find where accuracy starts to drop.
3. Repeat each case several times to measure consistency, and work out cost per claim from the recorded tokens.
4. Send a random sample of automatic payments to a person, to catch what the guardrails miss.
