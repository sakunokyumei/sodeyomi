"""Per-stream clock, bounded exposure history and opt-in host preferences."""

from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass, replace
from hashlib import sha256

from .audience import Audience
from .live import tick
from .policy import KINDS, Decision, State, is_question, question_key, normalize, rank, _report


@dataclass(frozen=True, slots=True)
class Profile:
    playful: bool = False
    prefer_questions: bool = False
    aliases: tuple[str, ...] = ()
    related_terms: tuple[str, ...] = ()

    personality: str = "balanced"
    quality: str = "balanced"
    contextual: bool = False

    def apply(self, state: State) -> State:
        return replace(
            state,
            playful=self.playful or state.playful or self.personality == "comic",
            personality=self.personality if self.personality != "balanced" else state.personality,
            quality=self.quality if self.quality != "balanced" else state.quality,
            prefer_questions=self.prefer_questions or state.prefer_questions,
            aliases=state.aliases or self.aliases,
            related_terms=state.related_terms or self.related_terms,
            contextual=self.contextual or state.contextual,
        )


class Session:
    """Single host, serialized calls. Only a confirmed performance changes history."""

    def __init__(self, profile=Profile()):
        self.profile = profile
        self._votes = {kind: deque(maxlen=32) for kind in KINDS}
        self.reset()

    def reset(self):
        self.audience = Audience()
        self._alerts = deque(maxlen=64)
        self._wave_at = -math.inf
        self._connected = True
        self._answered = deque(maxlen=16)
        self._speech = deque(maxlen=5)
        self._topics = deque(maxlen=8)
        self._topic = ""
        self._turns = 0
        self._partner = self._audio = -math.inf
        self._seen = deque(maxlen=512)
        self._beats = deque(maxlen=8)
        self._last = self._owner = self._now = -math.inf
        self._pending = None

    def _advance(self, now):
        if not math.isfinite(now) or now < self._now:
            raise ValueError("expected monotonic seconds")
        self._now = now
        while self._answered and now - self._answered[0][0] >= 180:
            self._answered.popleft()
        while self._alerts and now - self._alerts[0][0] > 60:
            self._alerts.popleft()
        while self._seen and now - self._seen[0][0] >= 120:
            self._seen.popleft()

    def rate(self, kind, liked):
        """Explicit host vote. Viewer messages never supply this signal."""
        if kind not in self._votes or type(liked) is not bool:
            raise ValueError("expected a beat and boolean feedback")
        self._votes[kind].append(1 if liked else -1)

    def preferences(self):
        """A JSON-compatible channel profile of explicit votes only."""
        return {kind: list(votes) for kind, votes in self._votes.items() if votes}

    def load_preferences(self, votes):
        if not isinstance(votes, dict) or votes.keys() - self._votes.keys():
            raise ValueError("invalid preference kinds")
        if any(not isinstance(xs, list) or len(xs) > 32 or any(type(x) is not int or x not in (-1, 1)
               for x in xs) for xs in votes.values()):
            raise ValueError("invalid preference votes")
        self._votes = {k: deque(votes.get(k, []), maxlen=32) for k in KINDS}

    def observe(self, now, viewer, reaction="", *, timestamp=None):
        """Call once per incoming message, never once per snapshot."""
        self._advance(now)
        if self._connected:
            self.audience.observe(now, viewer, reaction, timestamp=timestamp)

    def playback_ended(self, now, utterance=""):
        self._advance(now)
        self._audio = now
        self._speech.append(utterance[-512:])

    def propose(self, now, state, timing, comments=(), screen=(), *, viewers=(), explain=False):
        if viewers and len(viewers) != len(comments):
            raise ValueError("viewer keys must align with comments")
        if viewers:
            for key in viewers:
                hash(key)
        self._advance(now)
        self._connected = state.connected
        if not self._connected:
            self.audience.disconnect()
        self._pending = None
        if timing.partner:
            self._partner = now
        if timing.playing or timing.generating:
            self._audio = now
        if timing.mic:
            self._owner = now
        timing = replace(
            timing,
            since_owner=min(timing.since_owner, now - self._owner),
            since_reply=min(timing.since_reply, now - self._last),
            since_partner=min(timing.since_partner, now - self._partner),
            silence=min(timing.silence, now - max(self._owner, self._last, self._audio, self._partner)),
        )
        state = self.profile.apply(state)
        same = state.topic == self._topic
        state = replace(
            state,
            previous=(*state.previous, *self._beats)[-8:],
            topic_turns=max(state.topic_turns, self._turns if same else 0),
            utterances=state.utterances or (tuple(self._speech) if same else ()),
            callbacks=state.callbacks or tuple(self._topics),
            pace=max(state.pace, self.audience.pace(now)) if state.connected else 0,
        )
        recent = {key: t for t, key in self._seen}
        if viewers:
            comments = [
                replace(c, recent=True) if key in recent else c for key, c in zip(viewers, comments)
            ]
        answered = {q for _, topic, q in self._answered if topic == state.topic}
        alerts = {identity for _, identity in self._alerts}

        def consumed(c):
            text = normalize(c.text)
            if _report(text):
                return (sha256(text.encode("utf8")).digest(), round(now - c.age, 2)) in alerts
            return (answered and not c.paid and not (c.choice and c.age <= 35) and is_question(text, state)
                    and sha256(question_key(text).encode("utf8")).digest() in answered)

        if answered or alerts:
            comments = [replace(c, age=-1) if consumed(c) else c for c in comments]
        wave = math.isfinite(self._wave_at) and now - self._wave_at > 5
        details = {} if explain else None
        ranked = None
        if explain or (viewers and recent and not timing.playing and not timing.generating
                       and not timing.mic and not state.busy):
            last = [recent.get(k, -math.inf) for k in viewers] if viewers else None
            ranked = rank(comments, replace(state, busy=False), _details=details, _last_seen=last)
        result = tick(state, timing, comments, screen, _new_wave=wave, _ranked=ranked, _viewers=viewers)
        if result.action in KINDS and result.reason == "silence":
            from .policy import filler

            bias = {k: 2 * sum(v) / (len(v) + 4) for k, v in self._votes.items()}
            for k, v in self.audience.bias(now).items():
                bias[k] += v
            result = filler(state, bias=bias)
        if result.action not in ("wait", "review"):
            key = viewers[result.index] if viewers and result.action == "reply" else None
            text = comments[result.index].text if result.action == "reply" else ""
            arrival = now - comments[result.index].age if text else now
            self._pending = result, key, text, state.topic, arrival
        if explain:
            from .director import describe

            return describe(state, timing, comments, screen, result=result, _scored=(ranked, details), _viewers=viewers)
        return result

    def commit(self, decision: Decision, now: float):
        """A new snapshot invalidates any unconfirmed previous proposal."""
        if self._pending is None or decision is not self._pending[0]:
            raise ValueError("stale or non-executable decision")
        self._advance(now)
        _, key, text, topic, arrival = self._pending
        if topic != self._topic:
            if self._topic:
                self._topics.append(self._topic)
            self._topic, self._turns = topic, 0
            self._speech.clear()
        if topic and decision.action in (*KINDS, "reply"):
            self._turns += 1
        if decision.action == "vibe_react":
            self._wave_at = now
        if text:
            if _report(normalize(text)):
                self._alerts.append((now, (sha256(normalize(text).encode("utf8")).digest(), round(arrival, 2))))
            elif question_key(text):
                self._answered.append((now, topic, sha256(question_key(text).encode("utf8")).digest()))
        if self._connected:
            self.audience.performed(now, decision.action)
        self._pending = None
        self._last = now
        if key is not None:
            self._seen.append((now, key))
        if decision.action in KINDS:
            self._beats.append(decision.action)
