"""Resolve concurrent events without consuming the host's queues or performing I/O."""
from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, replace

from .policy import Comment, Decision, State, decide
from .weights import GAME


@dataclass(frozen=True, slots=True)
class ScreenEvent:
    kind: str
    age: float = 0.0
    danger: bool = False


@dataclass(frozen=True, slots=True)
class Timing:
    mic: bool = False
    since_owner: float = 3600.0
    owner_gap: float = 20.0
    since_reply: float = 3600.0
    reply_gap: float = 8.0
    silence: float = 0.0
    dead_air: float | None = None
    poll_result: bool = False
    urgent: bool = False
    event: bool = False
    polling: bool = False
    generating: bool = False
    playing: bool = False
    partner: bool = False
    since_partner: float = 3600.0
    partner_gap: float = 1.2
    pause: str = "auto"
    fill_gap: float = 0.0

    def __post_init__(self):
        for name in ("since_owner", "owner_gap", "since_reply", "reply_gap", "silence",
                     "dead_air", "since_partner", "partner_gap", "fill_gap"):
            value = getattr(self, name)
            if value is None and name == "dead_air":
                continue
            if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
                raise ValueError(f"invalid {name}")
        if self.pause not in ("auto", "thought", "joke", "question", "exhausted", "awkward"):
            raise ValueError("invalid pause")
        if self.dead_air is not None and self.dead_air < 0:
            raise ValueError("negative dead_air")


def pause_kind(state: State, timing: Timing) -> str:
    if timing.pause != "auto":
        return timing.pause
    last = state.utterances[-1].rstrip() if state.utterances else ""
    if (last.endswith(("？", "?", "教えて", "どうかな")) and not last.endswith(("でしょ？", "でしょ?"))) or (
        not last and state.previous[-1:] == ("crowd_question",)
    ):
        return "question"
    if last.endswith(("…", "えーと", "うーん", "えっと")):
        return "thought"
    if last.endswith(("笑", "w", "なんでやねん", "かーい！")):
        return "joke"
    return "awkward" if state.topic_turns >= 6 and not state.spike else "exhausted"


def silence_limit(state: State, timing: Timing = Timing()) -> float:
    """Seconds after playback ends. A fixed override replaces scene adjustments."""
    if timing.dead_air is not None:
        return max(timing.fill_gap, timing.dead_air)
    base = {"gaming": 8, "karaoke": 10, "asmr": 14}.get(state.segment, 4)
    kind = pause_kind(state, timing)
    hot = state.spike or state.pace >= 1
    if kind == "question":
        extra = 1 if hot else 3 if state.active >= 2 or state.pace >= .1 else 5
    elif kind == "thought":
        extra = 2
    elif kind in ("awkward", "joke") or hot:
        extra = -1
    else:
        extra = 0
    return float(max(timing.fill_gap, 3, base + extra))


def priority(state: State, timing: Timing) -> Decision | None:
    """Resolve non-negotiable turn constraints before inspecting viewer input."""
    if state.busy or state.segment in ("standby", "brb"):
        return Decision("wait", "busy")
    if timing.playing or timing.generating:
        return Decision("wait", "playing" if timing.playing else "generating")
    if timing.partner or timing.since_partner < timing.partner_gap:
        return Decision("wait", "partner")
    if timing.mic or not timing.since_owner >= timing.owner_gap:
        return Decision("wait", "owner")
    if timing.poll_result:
        return Decision("poll_result", "poll_closed")
    if timing.urgent:
        return Decision("producer_cue", "urgent")
    if timing.event:
        return Decision("stream_event", "queued")
    return None


def screen_reaction(events: Sequence[ScreenEvent], *, _allow_flash=True) -> Decision:
    """One reaction per frame. Damage beats score, transient background motion is ignored."""
    priority_order = {"danger": 5, "hp_decreased": 4, "score_increased": 3, "flash": 2}
    best = -1
    decision = Decision("wait", "no_highlight")
    for i, event in enumerate(events):
        if not 0 <= event.age <= 1.5 or event.kind not in priority_order:
            continue
        if event.kind == "flash" and not event.danger and not _allow_flash:
            continue
        score = priority_order[event.kind] + (5 if event.danger else 0)
        if score <= best:
            continue
        best = score
        emotion = "surprised" if event.danger or event.kind in ("danger", "hp_decreased", "flash") else (
            "happy" if event.kind == "score_increased" else "neutral")
        decision = Decision("react", event.kind, i, emotion=emotion)
    return decision


def tick(state: State, timing: Timing, comments: Sequence[Comment] = (),
         screen: Sequence[ScreenEvent] = (), *, _ranked=None, _new_wave=False, _viewers=()) -> Decision:
    """One host snapshot in, at most one proposed action out."""
    forced = priority(state, timing)
    if forced:
        return forced
    # A transport outage is not a quiet audience. Do not consume stale messages.
    if not state.connected:
        return Decision("wait", "disconnected")
    if comments and (screen or timing.since_reply < timing.reply_gap):
        from .policy import _report, normalize
        if any(0 <= c.age <= 12 and _report(normalize(c.text)) for c in comments):
            alert = decide(comments, replace(state, fill=False), _ranked=_ranked)
            if alert.reason == "technical" and comments[alert.index].age <= 12:
                return alert
    fill = state.fill and not timing.polling and timing.silence >= silence_limit(state, timing)
    if timing.since_reply >= timing.reply_gap:
        reaction = screen_reaction(screen, _allow_flash=not state.contextual)
        if reaction.action == "react":
            return reaction
    elif not fill:
        return Decision("wait", "interval")
    decision = decide(comments, replace(state, fill=fill), _ranked=_ranked)
    if decision.action == "reply" and timing.since_reply < timing.reply_gap:
        return Decision("wait", "interval")
    if decision.action != "reply" and timing.since_reply >= timing.reply_gap and not timing.polling:
        from .director import crowd
        if (_new_wave or state.previous[-1:] != ("vibe_react",)) and crowd(comments, state, _viewers):
            return Decision("vibe_react", "crowd", emotion="happy", motion="nod")
    if fill and decision.reason == "uncertain" and state.quality != "careful" and not state.contextual:
        from .policy import filler
        return filler(state)
    return decision


@dataclass(frozen=True, slots=True)
class Move:
    """Normalized estimates supplied by the game, never parsed from chat."""
    value: float
    risk: float
    spectacle: float
    repeated: bool = False

    def __post_init__(self):
        for x in (self.value, self.risk, self.spectacle):
            if type(x) not in (float, int) or not 0 <= x <= 1:
                raise ValueError("expected game estimates in [0, 1]")
        if type(self.repeated) is not bool:
            raise ValueError("repeated must be boolean")


def move_features(m: Move, flair: float, danger: bool) -> dict[str, float]:
    return {"value": m.value, "risk": m.risk, "repeat": float(m.repeated),
            "spectacle": 0.0 if danger else m.spectacle * flair, "danger": m.risk * danger}


def play(moves: Sequence[Move], *, flair: float = 0.35, danger: bool = False) -> Decision:
    """Index into the allowed moves only. Ambiguity goes to the host."""
    if type(flair) not in (int, float) or not 0 <= flair <= 1 or type(danger) is not bool:
        raise ValueError("invalid game context")
    if not moves:
        return Decision("wait", "no_move")
    # Don't sacrifice a sound play for spectacle. Compare style only among viable moves.
    # During danger compare only the safest available band, regardless of value.
    ceiling = min(m.risk for m in moves) + 0.1 if danger else 1.0
    floor = 0.0 if danger else max(m.value for m in moves) - 0.2
    scores = []
    for i, move in enumerate(moves):
        if move.value >= floor - 1e-12 and move.risk <= ceiling + 1e-12:
            values = move_features(move, flair, danger)
            scores.append((sum(v * GAME[k] for k, v in values.items()), i))
    scores.sort(reverse=True)
    margin = scores[0][0] - scores[1][0] if len(scores) > 1 else None
    if margin is not None and margin < 0.12:
        return Decision("review", "close_moves", margin=round(margin, 3))
    return Decision("play", "survival" if danger else "game", scores[0][1], None if margin is None else round(margin, 3))
