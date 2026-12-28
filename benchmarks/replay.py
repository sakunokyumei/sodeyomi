"""Measure first-pass comment selection on a fixed synthetic workload."""

import argparse
import sys
from pathlib import Path
from random import Random
from statistics import median
from time import perf_counter_ns

def stats(times):
    return f"p50={median(times):.3f}ms p95={sorted(times)[94]:.3f}ms"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--source", type=Path, default=Path(__file__).resolve().parents[1],
        help="SodeYomi checkout or pure-Python wheel to measure",
    )
    parser.add_argument("--mixed", action="store_true", help="compare diverse and repetitive live workloads")
    args = parser.parse_args()
    source = args.source.resolve()
    checkout = (source / "sodeyomi" / "__init__.py").is_file()
    wheel = source.suffix == ".whl" and source.is_file()
    if not (checkout or wheel):
        parser.error("--source must point to a SodeYomi checkout or wheel")
    sys.path.insert(0, str(source))
    import sodeyomi

    if not Path(sodeyomi.__file__).is_relative_to(source):
        parser.error(f"SodeYomi was not loaded from {source}")
    (mixed if args.mixed else run)(sodeyomi)


def run(sodeyomi):
    rng = Random(477)
    state = sodeyomi.State(topic="工房", continuing=True, related_terms=("魔法石",))
    has_prepared = hasattr(sodeyomi, "shortlist_prepared") and hasattr(sodeyomi, "Preparer")
    for count in (30, 300, 512):
        raw_times, preparation_times, prepared_times, first_pass_times = [], [], [], []
        raw_hits = prepared_hits = matches = 0
        for trial in range(101):
            rows = [sodeyomi.Comment(f"第{i}回の配信はいつですか？") for i in range(count - 1)]
            target = rng.randrange(count)
            rows.insert(target, sodeyomi.Comment("魔法石の集め方を教えて？"))
            start = perf_counter_ns()
            raw = sodeyomi.shortlist(rows, state)
            elapsed = (perf_counter_ns() - start) / 1e6
            if trial:
                raw_times.append(elapsed)
                raw_hits += target in raw
            if has_prepared:
                build = sodeyomi.Preparer()
                ages, flags = [0] * count, [False] * count
                viewers, keys = range(count), [row.text for row in rows]
                start = perf_counter_ns()
                posts = [build(row) for row in rows]
                prepared_at = perf_counter_ns()
                picked = sodeyomi.shortlist_prepared(
                    posts, state, ages=ages, viewers=viewers, keys=keys,
                    recent=flags, choices=flags,
                )
                selected_at = perf_counter_ns()
                if trial:
                    preparation_times.append((prepared_at - start) / 1e6)
                    prepared_times.append((selected_at - prepared_at) / 1e6)
                    first_pass_times.append((selected_at - start) / 1e6)
                    prepared_hits += target in picked
                    matches += picked == raw

        print(f"n={count} top4={raw_hits}/100 {stats(raw_times)}")
        if has_prepared:
            print(f"  prepared top4={prepared_hits}/100 matches={matches}/100 {stats(prepared_times)}")
            print(f"  preparation {stats(preparation_times)}")
            print(f"  preparation+selection {stats(first_pass_times)}")


def mixed(sy):
    rng = Random(477)
    state = sy.State(topic="工房", continuing=True, related_terms=("魔法石",))
    for count in (31, 32, 512):
        for kind in ("repeat", "distinct", "long", "similarity"):
            rows = []
            for i in range(count):
                stem = "".join(rng.choices("春夏秋冬風星川花月空雲夜雪鳥森", k=80 if kind == "long" else 7))
                text = (f"第{i}回" if kind == "repeat" else stem) + "の配信はいつですか？"
                rows.append(sy.Comment(text, similarity=.4 if kind == "similarity" else None))
            target = count // 2
            rows[target] = sy.Comment("魔法石の集め方を教えて？")
            for name, fn in (("shortlist", lambda: sy.shortlist(rows, state)[0]),
                             ("tick", lambda: sy.tick(state, sy.Timing(), rows).index),
                             ("describe", lambda: sy.describe(state, sy.Timing(), rows).decision.index)):
                times = []
                for trial in range(21):
                    start = perf_counter_ns()
                    chosen = fn()
                    elapsed = (perf_counter_ns() - start) / 1e6
                    if chosen != target:
                        raise ValueError(f"unexpected selection: {chosen}")
                    if trial:
                        times.append(elapsed)
                print(count, kind, name, f"p50={median(times):.3f} p95={sorted(times)[18]:.3f} ms")


if __name__ == "__main__":
    main()
