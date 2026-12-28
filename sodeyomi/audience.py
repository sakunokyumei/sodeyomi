"""Local inference for the 12-token audience Transformer and bounded adaptation."""

import math
from collections import deque

from ._forecast import WEIGHTS
from .policy import KINDS


def _linear(name, x):
    return [
        sum(map(float.__mul__, row, x)) + b
        for row, b in zip(WEIGHTS[name + ".weight"], WEIGHTS[name + ".bias"])
    ]


def forecast(minutes):
    """Expected typical messages next minute from 60 completed bins, oldest first."""
    if len(minutes) != 60 or any(
        type(n) is not int or not 0 <= n <= 10**9 for n in minutes
    ):
        raise ValueError("expected sixty non-negative minute counts")
    x = [math.log1p(n) for n in minutes]
    base = sum(x[-5:]) / 5
    tokens = []
    for i, pos in enumerate(WEIGHTS["pos"]):
        row = _linear("embed", [v - base for v in x[i * 5 : i * 5 + 5]])
        tokens.append([v + p for v, p in zip(row, pos)])
    qkv = [_linear("qkv", t) for t in tokens]
    query = qkv[-1][:12]
    scores = [
        sum(a * b for a, b in zip(query, row[12:24])) / math.sqrt(12) for row in qkv
    ]
    peak = max(scores)
    weights = [math.exp(s - peak) for s in scores]
    scale = sum(weights)
    pooled = [
        v + sum(w * row[i + 24] for w, row in zip(weights, qkv)) / scale
        for i, v in enumerate(tokens[-1])
    ]
    hidden = [max(0.0, h) for h in _linear("ff.0", pooled)]
    return math.expm1(
        min(math.log1p(10**9), max(0.0, base + _linear("ff.2", hidden)[0]))
    )


class Audience:
    """One instance per stream. No message text, disk writes or remote calls."""

    def __init__(self):
        self.completed = self.interrupted = 0
        self._bins = {}
        self._seconds = {}
        self._began = None
        self._start = None
        self._minute = None
        self.prediction = None
        self._pending = None
        self._votes = {k: deque(maxlen=24) for k in KINDS}

    def _advance(self, now):
        if self._began is None:
            self._began = now
        if len(self._seconds) > 60:
            self._seconds = {k: v for k, v in self._seconds.items() if k > now - 60}
        minute = int(now // 60)
        if self._minute is None:
            self._start = minute + 1
        if self._minute is None or minute > self._minute:
            self._bins = {k: v for k, v in self._bins.items() if k >= minute - 60}
            self._minute = minute
            if minute - self._start >= 60:
                self.prediction = forecast(
                    [self._bins.get(m, 0) for m in range(minute - 60, minute)]
                )
        if self._pending:
            start, kind, votes = self._pending
            if now >= start + 20:
                self.completed += 1
                if len(votes) >= 3:
                    self._votes[kind].append(sum(votes.values()) / len(votes))
                self._pending = None

    def disconnect(self):
        """Invalidate incomplete traffic history while preserving settled votes."""
        self.cancel()
        self._bins.clear()
        self._seconds.clear()
        self._began = self._start = self._minute = self.prediction = None

    def cancel(self):
        self.interrupted += int(self._pending is not None)
        self._pending = None

    def performed(self, now, kind):
        self._advance(now)
        self.cancel()
        self._pending = (now, kind, {}) if kind in KINDS else None

    def observe(self, now, viewer, reaction="", *, timestamp=None):
        self._advance(now)
        at = now if timestamp is None else min(now, timestamp)
        if at >= now - 60:
            sec = math.floor(at)
            self._seconds[sec] = min(10**6, self._seconds.get(sec, 0) + 1)
        minute = int(at // 60)
        if minute >= self._minute - 60:
            self._bins[minute] = min(10**9, self._bins.get(minute, 0) + 1)
        if self._pending and viewer is not None:
            start, _, votes = self._pending
            if (
                at >= start
                and len(votes) < 128
                and reaction in ("heart", "applause", "laugh", "confused")
            ):
                votes.setdefault(viewer, -1 if reaction == "confused" else 1)

    def pace(self, now):
        """Adaptive rate in messages/s. Blend 5 s, 30 s and long-range estimates."""
        self._advance(now)
        dt = max(1, now - self._began + 1)
        def window(width):
            return sum(v for t, v in self._seconds.items()
                       if 0 <= math.floor(now) - t < width) / min(width, dt)
        fast, slow = window(5), window(30)
        prior = slow if self.prediction is None else self.prediction / 60
        return (.6 * fast + .3 * slow + .1 * prior) * min(1, dt / 5)

    def bias(self, now):
        self._advance(now)
        adjustment = {
            k: 0.8 * sum(x * .92**i for i, x in enumerate(reversed(v)))
            / (4 + sum(.92**i for i in range(len(v)))) for k, v in self._votes.items() if v
        }
        if self.prediction is not None:
            # Only change the relative appeal of asking the audience.
            adjustment["crowd_question"] = adjustment.get("crowd_question", 0) + (
                0.55 if self.prediction >= 6 else -1.1 if self.prediction < 2 else 0
            )
        return adjustment
