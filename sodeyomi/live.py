"""Resolve concurrent events without consuming the host's queues or performing I/O."""
from __future__ import annotations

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
    dead_air: float = 18.0
    poll_result: bool = False
    urgent: bool = False
    event: bool = False
    polling: bool = False


def priority(state: State, timing: Timing) -> Decision | None:
    """Resolve non-negotiable turn constraints before inspecting viewer input."""
    if state.busy or state.segment in ("standby", "brb"):
        return Decision("wait", "busy")
    if timing.mic or not timing.since_owner >= timing.owner_gap:
        return Decision("wait", "owner")
    if timing.poll_result:
        return Decision("poll_result", "poll_closed")
    if timing.urgent:
        return Decision("producer_cue", "urgent")
    if timing.event:
        return Decision("stream_event", "queued")
    return None


def screen_reaction(events: Sequence[ScreenEvent]) -> Decision:
    """One reaction per frame. Damage beats score, transient background motion is ignored."""
    priority_order = {"danger": 5, "hp_decreased": 4, "score_increased": 3, "flash": 2}
    best = -1
    decision = Decision("wait", "no_highlight")
    for i, event in enumerate(events):
        if not 0 <= event.age <= 1.5 or event.kind not in priority_order:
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
         screen: Sequence[ScreenEvent] = ()) -> Decision:
    """One host snapshot in, at most one proposed action out."""
    forced = priority(state, timing)
    if forced:
        return forced
    if timing.since_reply >= timing.reply_gap:
        reaction = screen_reaction(screen)
        if reaction.action == "react":
            return reaction
    else:
        return Decision("wait", "interval")
    fill = state.fill and not timing.polling and timing.silence >= timing.dead_air
    return decide(comments, replace(state, fill=fill))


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
        if move.value >= floor and move.risk <= ceiling:
            values = move_features(move, flair, danger)
            scores.append((sum(v * GAME[k] for k, v in values.items()), i))
    scores.sort(reverse=True)
    margin = round(scores[0][0] - scores[1][0], 3) if len(scores) > 1 else None
    if margin is not None and margin < 0.12:
        return Decision("review", "close_moves", margin=margin)
    return Decision("play", "survival" if danger else "game", scores[0][1], margin)
