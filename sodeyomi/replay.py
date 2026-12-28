"""Local replay of moderated candidate slates. Reports omit input text and IDs."""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

from .__main__ import dispatch
from .director import confidence_band
from .policy import KINDS


def read(path):
    with Path(path).open(encoding="utf-8-sig") as f:
        for n, line in enumerate(f, 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
                if not isinstance(row, dict) or not isinstance(row.get("stream"), str) or not row["stream"]:
                    raise ValueError
                packet = row["packet"]
                if not isinstance(packet, dict):
                    raise ValueError
                expected = row["expected"]
                if type(expected) is int:
                    if not 0 <= expected < len(packet.get("comments", ())):
                        raise ValueError
                elif expected not in (None, *KINDS, "react", "stream_event", "poll_result", "producer_cue", "review"):
                    raise ValueError
                result = dispatch(packet, explain=True)
            except (KeyError, TypeError, ValueError, OverflowError, RecursionError) as e:
                raise ValueError(f"invalid snapshot on line {n}") from e
            yield row, result


def evaluate(path, *, trace=False):
    counts = Counter(total=0, agree=0, disagree=0, review=0, replies=0, calibrated=0)
    bands, streams, topics = {}, set(), set()
    loss = 0
    for n, (row, plan) in enumerate(read(path), 1):
        streams.add(row["stream"])
        topic = row["packet"].get("state", {}).get("topic")
        if topic:
            topics.add(topic)
        expected = row["expected"]
        d = plan.decision
        actual = d.index if d.action == "reply" else None if d.action == "wait" else d.action
        counts["total"] += 1
        counts["agree" if expected == actual else "review" if d.action == "review" else "disagree"] += 1
        if d.action == "reply":
            counts["replies"] += 1
            candidate = next(r for r in plan.candidates if r.index == actual)
            band = confidence_band(candidate)
            pair = bands.setdefault(band, [0, 0])
            pair[0] += int(expected == actual)
            pair[1] += 1
            if plan.confidence is not None:
                counts["calibrated"] += 1
                loss += (plan.confidence - int(expected == actual)) ** 2
        if trace:
            print(
                json.dumps(
                    dict(
                        row=n,
                        action=d.action,
                        index=d.index,
                        reason=d.reason,
                        threshold=plan.threshold,
                        matched=expected == actual,
                    )
                )
            )
    return dict(
        counts,
        streams=len(streams),
        topics=len(topics),
        bands=bands,
        brier=round(loss / counts["calibrated"], 5) if counts["calibrated"] else None,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    parser.add_argument("--trace", action="store_true")
    parser.add_argument("--expect", nargs=3, type=int, metavar=("AGREE", "DISAGREE", "REVIEW"))
    args = parser.parse_args()
    result = evaluate(args.path, trace=args.trace)
    print(json.dumps(result))
    if args.expect and (not result["total"] or args.expect != [result[k] for k in ("agree", "disagree", "review")]):
        raise SystemExit("unexpected replay counts")


if __name__ == "__main__":
    main()
