"""Seeded synthetic workload. Times only shortlist, in milliseconds."""
import sys
from pathlib import Path
from random import Random
from statistics import median
from time import perf_counter_ns

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sodeyomi import Comment, State, shortlist

rng = Random(477)
for count in (30, 300, 512):
    times = []
    hits = 0
    for trial in range(101):
        rows = [Comment(f"第{i}回の配信はいつですか？") for i in range(count - 1)]
        target = rng.randrange(count)
        rows.insert(target, Comment("魔法石の集め方を教えて？"))
        state = State(topic="工房", continuing=True, related_terms=("魔法石",))
        start = perf_counter_ns()
        picked = shortlist(rows, state)
        elapsed = (perf_counter_ns() - start) / 1e6
        if trial:
            times.append(elapsed)
            hits += target in picked
    print(f"n={count} top4={hits}/100 p50={median(times):.2f}ms p95={sorted(times)[94]:.2f}ms")
