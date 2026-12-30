"""Fit and compare CPU-only reply rankers on the frozen synthetic dialogue scenes."""

import argparse
import json
import subprocess
import sys
from collections import Counter, defaultdict
from contextlib import contextmanager
from dataclasses import dataclass, replace
from itertools import combinations, product
from math import ceil
from pathlib import Path
from pprint import pformat
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from sodeyomi import Comment, Profile, State, rank
from benchmarks.dialogue_perf import with_interactions
from sodeyomi import dialogue, dialogue_model
from sodeyomi.__main__ import _read, dispatch
from sodeyomi.policy import normalize
from training.train import fit


HOLDS = {"wait", "review"}
PRODUCTS = (("question", "turn_match"), ("reference", "turn_available"), ("question", "irony"))


@dataclass(frozen=True)
class Model:
    name: str
    weights: dict
    interactions: dict
    thresholds: tuple = (-1.0, 0.75, 0.5)

    def settings(self):
        return {"WEIGHTS": self.weights, "THRESHOLDS": self.thresholds}


@contextmanager
def model_settings(model):
    if model is None:
        yield
    else:
        weighted = with_interactions(dialogue.weighted, model.interactions) if model.interactions else dialogue.weighted
        with patch.multiple(dialogue_model, **model.settings()), patch.object(dialogue, "weighted", weighted):
            yield


def load_splits():
    splits, groups = {}, {}
    for split in ("train", "validation", "test"):
        path = ROOT / "training" / "dialogue" / (split + ".jsonl")
        rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
        splits[split] = rows
        groups[split] = {
            "case": {r["case"] for r in rows},
            "source": {r["source"] for r in rows},
            "stream": {r["stream"] for r in rows},
            "topic": {normalize(r["packet"]["state"]["topic"]) for r in rows},
        }
        if not rows or len(groups[split]["case"]) != len(rows) or any("" in ids for ids in groups[split].values()):
            raise ValueError(f"missing groups or duplicate cases in {split}")
    for left, right in combinations(splits, 2):
        for axis, ids in groups[left].items():
            if ids & groups[right][axis]:
                raise ValueError(f"shared {axis} between {left} and {right}")
    return splits, {split: {axis: len(values) for axis, values in g.items()} for split, g in groups.items()}


def expected(row):
    label = row["expected"]
    if type(label) is int:
        if not 0 <= label < len(row["packet"]["comments"]):
            raise ValueError(f"invalid reply label in {row['case']}")
        return "reply", label
    if isinstance(label, dict):
        if label["action"] != "react" or not 0 <= label["index"] < len(row["packet"]["screen"]):
            raise ValueError(f"invalid screen label in {row['case']}")
        return label["action"], label["index"]
    return label or "wait", None


def discretionary(row):
    packet = row["packet"]
    return (expected(row)[0] in ("reply", "wait", "review") and bool(packet.get("comments"))
            and row["slice"] not in ("hard_gate", "pause", "screen")
            and not any(c.get("paid") or c.get("choice") for c in packet["comments"]))


def packet_for(row, contextual, hints=True):
    packet = row["packet"]
    result = {**packet, "state": {**packet["state"], "contextual": contextual}}
    if not hints and "comments" in packet:
        result["comments"] = [
            {k: v for k, v in c.items() if k not in ("addressee", "addressed", "turn_similarity", "similarity")}
            for c in packet["comments"]
        ]
    return result


def fit_rankers(rows):
    examples = []
    for row in rows:
        action, target = expected(row)
        # An ambiguous review has no gold winner. Timing and priority use the live gates.
        if not discretionary(row) or action == "review":
            continue
        packet = packet_for(row, True)
        state = _read(Profile, packet.get("profile", {})).apply(_read(State, packet["state"]))
        values = {}
        candidates = rank([_read(Comment, c) for c in packet["comments"]], state, _details=values)
        if not candidates or any(c.tier >= 2 for c in candidates):
            continue
        slate = {c.index: {k: v for k, v in values[c.index].items() if k not in ("unresolved", "off_topic")}
                 for c in candidates}
        slate[None] = dict.fromkeys(next(iter(slate.values())), 0.0)
        if target not in slate:
            raise ValueError(f"ineligible training label in {row['case']}")
        examples.append((slate[target], [v for i, v in slate.items() if i != target]))

    models = []
    for name, interactions in (("linear", ()), ("interactions", PRODUCTS)):
        def expand(values):
            return {**values, **{a + "*" + b: values[a] * values[b] for a, b in interactions}}

        pairs = []
        for gold, others in examples:
            winner = expand(gold)
            for loser in map(expand, others):
                pairs.append({key: value - loser[key] for key, value in winner.items()})
        weights = fit(pairs)
        models.append(Model(name, weights, {(a, b): weights.pop(a + "*" + b) for a, b in interactions}))
    return models, {"slates": len(examples), "pairs": len(pairs)}


def predictions(rows, model=None, *, hints=True, explain=False):
    with model_settings(model):
        return [dispatch(packet_for(row, model is not None, hints), explain=explain) for row in rows]


def tally(rows, decisions):
    counts = Counter({k: 0 for k in ("exact", "miss", "reply_miss", "interrupt", "wrong_spoken", "swap_hold")})
    for row, decision in zip(rows, decisions, strict=True):
        gold = expected(row)
        actual = decision.action, decision.index
        if actual == gold:
            counts["exact"] += 1
        elif actual[0] in HOLDS:
            counts["swap_hold" if gold[0] in HOLDS else "miss"] += 1
            counts["reply_miss"] += gold[0] == "reply"
        elif gold[0] in HOLDS:
            counts["interrupt"] += 1
        else:
            counts["wrong_spoken"] += 1
    return {"total": len(rows), **counts}


def objective(counts):
    # An incorrect spoken action costs twice a missed action or a wait/review swap.
    speech_errors = counts["interrupt"] + counts["wrong_spoken"]
    return counts["total"] - counts["exact"] + speech_errors, speech_errors, counts["interrupt"]


def tune(model, validation):
    thresholds = product((-2.0, -1.25, -0.75, -0.4, 0.0), (0.5, 0.75, 1.0, 1.25, 1.5, 2.0),
                         (0.25, 0.5, 0.75, 1.0))
    best_loss, best_model, best_counts = None, None, None
    for values in thresholds:
        candidate = replace(model, thresholds=values)
        counts = tally(validation, predictions(validation, candidate))
        loss = objective(counts)
        if best_loss is None or loss < best_loss:
            best_loss, best_model, best_counts = loss, candidate, counts
    return best_model, best_counts


def agreement(rows, decisions):
    outcomes = defaultdict(list)
    for row, d in zip(rows, decisions, strict=True):
        if discretionary(row):
            outcomes[d.action].append((d.action, d.index) == expected(row))
    return outcomes


def calibration(validation, validation_plans, test, test_plans):
    known = agreement(validation, [p.decision for p in validation_plans])
    test_outcomes = agreement(test, [p.decision for p in test_plans])
    result = {}
    for action in ("reply", "wait", "review"):
        reference, observed = known[action], test_outcomes[action]
        p = (sum(reference) + 1) / (len(reference) + 2) if len(reference) >= 3 else None
        result[action] = {
            "validation_hits": sum(reference), "validation_n": len(reference), "p": p,
            "test_hits": sum(observed), "test_n": len(observed),
            "brier": sum((p - x) ** 2 for x in observed) / len(observed) if p is not None and observed else None,
        }
    return result


def risk_coverage(rows, plans):
    eligible = [(row, p) for row, p in zip(rows, plans, strict=True) if discretionary(row)]
    ranked = sorted(
        ((p.candidates[0].score, ("reply", p.candidates[0].index) != expected(row))
         for row, p in eligible if p.candidates and p.candidates[0].tier < 2),
        key=lambda pair: -pair[0],
    )
    points = []
    for target in (0.25, 0.50, 0.75, 1.0):
        n = min(len(ranked), ceil(target * len(eligible)))
        if n:
            cutoff = ranked[n - 1][0]
            accepted = [wrong for score, wrong in ranked if score >= cutoff]
            points.append({"accepted": len(accepted), "wrong": sum(accepted), "total": len(eligible)})
    replies = [(row, p.decision) for row, p in eligible if p.decision.action == "reply"]
    return {"score_cutoffs": points, "deployed": {
        "accepted": len(replies), "wrong": sum((d.action, d.index) != expected(row) for row, d in replies),
        "total": len(eligible),
    }}


def evaluation(model, validation, test, hints=True):
    on_val = predictions(validation, model, hints=hints, explain=True)
    on_test = predictions(test, model, hints=hints, explain=True)
    decisions = [p.decision for p in on_test]
    return {
        "test": tally(test, decisions),
        "by_slice": {k: tally([r for r in test if r["slice"] == k],
                              [d for r, d in zip(test, decisions, strict=True) if r["slice"] == k])
                     for k in sorted({r["slice"] for r in test})},
        "errors": {r["case"]: {"expected": expected(r), "actual": (d.action, d.index)}
                   for r, d in zip(test, decisions, strict=True) if expected(r) != (d.action, d.index)},
        "calibration": calibration(validation, on_val, test, on_test),
        "risk_coverage": risk_coverage(test, on_test),
    }


def performance(model):
    payload = None if model is None else (model.weights, [(*key, w) for key, w in model.interactions.items()], model.thresholds)
    result = subprocess.run([sys.executable, str(ROOT / "benchmarks/dialogue_perf.py")],
                            input=json.dumps(payload), text=True, capture_output=True, check=True)
    return json.loads(result.stdout)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--write", action="store_true", help="write the validation-selected parameters")
    action.add_argument("--check", action="store_true", help="verify the packaged parameters")
    parser.add_argument("--evaluate", action="store_true", help="report the held-out test with fixed parameters")
    parser.add_argument("--performance", action="store_true", help="measure each model in a fresh CPU process")
    args = parser.parse_args()
    splits, groups = load_splits()
    validation, test = splits["validation"], splits["test"]
    models, training = fit_rankers(splits["train"])
    tuned = [tune(model, validation) for model in models]
    best, _ = min(tuned, key=lambda pair: objective(pair[1]))  # Linear wins exact ties.
    if (args.write or args.check) and best.interactions:
        raise SystemExit("interaction model won validation; the packaged model supports linear weights")
    source = '"""Generated by training/dialogue_fit.py."""\n\n'
    source += "\n".join(f"{k} = {pformat(v, sort_dicts=False)}" for k, v in best.settings().items()) + "\n"
    target = ROOT / "sodeyomi/dialogue_model.py"
    if args.write:
        target.write_text(source, encoding="utf-8", newline="\n")
    if args.check and target.read_text(encoding="utf-8") != source:
        raise SystemExit("dialogue model parameters out of date")
    report = {
        "groups": groups, "training": training, "winner": best.name,
        "validation": {"legacy": tally(validation, predictions(validation)),
                       **{m.name: {**c, "thresholds": m.thresholds} for m, c in tuned}},
    }
    if args.evaluate:
        report["held_out"] = {"legacy": evaluation(None, validation, test),
                              **{m.name: evaluation(m, validation, test) for m, _ in tuned},
                              "legacy_without_host_hints": evaluation(None, validation, test, hints=False),
                              best.name + "_without_host_hints": evaluation(best, validation, test, hints=False)}
    if args.performance:
        report["performance"] = {"legacy": performance(None), **{m.name: performance(m) for m, _ in tuned}}
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
