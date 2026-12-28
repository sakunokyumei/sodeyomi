"""Replay labeled snapshots without the encoder, a GPU or network access."""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from sodeyomi import Comment, State, decide  # noqa: E402


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("path", type=Path, nargs="?", default=ROOT / "training" / "check.jsonl")
    parser.add_argument("--no-encoder", action="store_true")
    parser.add_argument("--verbose", action="store_true")
    parser.add_argument("--expect", type=int)
    args = parser.parse_args()
    counts = Counter(agree=0, disagree=0, review=0)
    for n, line in enumerate(args.path.read_text(encoding="utf-8").strip().split("\n"), 1):
        case = json.loads(line)
        if args.no_encoder:
            for c in case["comments"]:
                c.pop("similarity", None)
        choice = decide([Comment(**x) for x in case["comments"]], State(**case["state"]))
        expected = case["expected"]
        if choice.action == "review":
            outcome = "review"
        elif choice.action == ("wait" if expected is None else "reply") and choice.index == expected:
            outcome = "agree"
        else:
            outcome = "disagree"
        counts[outcome] += 1
        if args.verbose and outcome != "agree":
            print(n, case["domain"], expected, choice)
    print(json.dumps(counts))
    if args.expect is not None and (not counts["agree"] or counts["agree"] != args.expect or counts["disagree"] or counts["review"]):
        raise SystemExit("unexpected evaluation counts")


if __name__ == "__main__":
    main()
