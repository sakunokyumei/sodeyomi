"""Per-stream clock, bounded exposure history and opt-in host preferences."""
from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass, replace

from .live import tick
from .policy import KINDS, Decision, State


@dataclass(frozen=True, slots=True)
class Profile:
    playful: bool = False
    prefer_questions: bool = False
    aliases: tuple[str, ...] = ()
    related_terms: tuple[str, ...] = ()

    def apply(self, state: State) -> State:
        return replace(state, playful=self.playful or state.playful,
                       prefer_questions=self.prefer_questions or state.prefer_questions,
                       aliases=state.aliases or self.aliases,
                       related_terms=state.related_terms or self.related_terms)


class Session:
    """Single host, serialized calls. Only a confirmed performance changes history."""

    def __init__(self, profile=Profile()):
        self.profile = profile
        self._votes = {kind: deque(maxlen=32) for kind in KINDS}
        self.reset()

    def reset(self):
        self._seen = deque(maxlen=512)
        self._beats = deque(maxlen=8)
        self._last = self._owner = self._now = -math.inf
        self._pending = None

    def _advance(self, now):
        if not math.isfinite(now) or now < self._now:
            raise ValueError("expected monotonic seconds")
        self._now = now
        while self._seen and now - self._seen[0][0] >= 120:
            self._seen.popleft()

    def rate(self, kind, liked):
        """Explicit host vote. Viewer messages never supply this signal."""
        if kind not in self._votes or type(liked) is not bool:
            raise ValueError("expected a beat and boolean feedback")
        self._votes[kind].append(1 if liked else -1)

    def propose(self, now, state, timing, comments=(), screen=(), *, viewers=()):
        self._advance(now)
        self._pending = None
        if timing.mic:
            self._owner = now
        if viewers and len(viewers) != len(comments):
            raise ValueError("viewer keys must align with comments")
        timing = replace(timing, since_owner=min(timing.since_owner, now-self._owner),
                         since_reply=min(timing.since_reply, now-self._last),
                         silence=min(timing.silence, now-max(self._owner, self._last)))
        state = self.profile.apply(state)
        state = replace(state, previous=(*state.previous, *self._beats)[-8:])
        recent = {key for _, key in self._seen}
        if viewers:
            comments = [replace(c, recent=True) if key in recent else c
                        for key, c in zip(viewers, comments)]
        result = tick(state, timing, comments, screen)
        if result.action in KINDS:
            from .policy import filler
            bias = {k: 2 * sum(v) / (len(v) + 4) for k, v in self._votes.items()}
            result = filler(state, bias=bias)
        if result.action not in ("wait", "review"):
            key = viewers[result.index] if viewers and result.action == "reply" else None
            self._pending = result, key
        return result

    def commit(self, decision: Decision, now: float):
        """A new snapshot invalidates any unconfirmed previous proposal."""
        self._advance(now)
        if self._pending is None or decision is not self._pending[0]:
            raise ValueError("stale or non-executable decision")
        _, key = self._pending
        self._pending = None
        self._last = now
        if key:
            self._seen.append((now, key))
        if decision.action in KINDS:
            self._beats.append(decision.action)
