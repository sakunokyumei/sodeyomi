"""Deterministic multi-comment stress cases, separate from calibration."""
import sys
from collections import Counter
from pathlib import Path
from random import Random

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sodeyomi import Comment, State, ScreenEvent, Timing, Session, tick


def main():
    rng = Random(477)
    cases = Counter()
    for age in (0, 12):
        for report, expected in [
            ("映像が映らない", True), ("声が聞こえません", True), ("マイクがミュート", True),
            ("画面が固まってないよ", False), ("音が止まったけど直った", False),
            ("マイクはミュートじゃないよ", False),
        ]:
            for n in (4, 32, 512):
                posts = [Comment("応援", paid=True)] + [Comment(f"第{i}回は？") for i in range(n-2)]
                i = rng.randrange(n)
                posts.insert(i, Comment(report, age=age))
                d = tick(State(), Timing(), posts, [ScreenEvent("danger")])
                cases["alerts" if expected else "negatives"] += 1
                if expected and (d.action != "reply" or d.index != i):
                    cases["missed"] += 1
                if not expected and d.action != "react":
                    cases["false_alarm"] += 1
                cases["review"] += int(d.action == "review")
    session = Session()
    counts = Counter()
    for t in range(40):
        posts = [Comment(f"第{t}回はどうだった？") for _ in range(4)]
        d = session.propose(10*t, State(topic=str(t)), Timing(), posts, viewers=range(4))
        if d.action == "reply":
            counts[d.index] += 1
            session.commit(d, 10*t)
    print("alerts", dict(cases), "equal-score replies by viewer", dict(counts))
    if cases["missed"] or cases["false_alarm"] or cases["review"] or len(counts) != 4 or max(counts.values()) - min(counts.values()) > 1:
        raise SystemExit("scenario regression")


if __name__ == "__main__":
    main()
