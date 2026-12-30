"""Optional read-only direction and explanations. No generated dialogue or I/O."""

from __future__ import annotations

import re
from dataclasses import dataclass, replace

from .live import Timing, pause_kind, silence_limit, tick
from .policy import (
    _IRONY,
    _JOKE,
    _REACT,
    CHAT,
    Candidate,
    Decision,
    State,
    _terms,
    choose,
    normalize,
    rank,
    style_bonus,
)

_LAUGH = re.compile(r"^(?:[w草笑😂🤣]+|lol+|kekw|ᄏᄏ+|哈哈+)[!。]*$")
_CLAP = re.compile(r"^(?:[8👏❤♥️]+|gg|ナイス|やった)[!。]*$")


def crowd(comments, state, viewers=()):
    """At least three recent matching posts AND host evidence of an active crowd."""
    if state.active < 3 or not state.connected:
        return ()
    groups = [[], [], []]
    distinct = state.contextual and len(viewers) > 0
    seen = [set(), set(), set()] if distinct else None
    for i, c in enumerate(comments):
        if state.contextual and c.addressee == "other":
            continue
        if 0 <= c.age <= min(5, state.max_age) and not c.paid:
            text = normalize(c.text)
            for kind, pattern in enumerate((_LAUGH, _CLAP, _REACT)):
                if pattern.fullmatch(text):
                    if not distinct or (viewers[i] is not None and viewers[i] not in seen[kind]):
                        groups[kind].append(i)
                        if distinct:
                            seen[kind].add(viewers[i])
                    break
    group = max(groups, key=len)
    return tuple(group[:12]) if len(group) >= 3 else ()


@dataclass(frozen=True, slots=True)
class Direction:
    decision: Decision
    pause: str
    threshold: float
    remaining: float
    candidates: tuple[Candidate, ...]
    contributions: dict[int, dict[str, float]]
    excluded: dict[int, str]
    preview: int | None
    group: tuple[int, ...]
    stance: str
    expression: str
    gaze: str
    gesture: str
    length: str
    energy: float
    humor: float
    clip: float
    topic_action: str
    next_actions: tuple[str, ...]
    confidence: float | None
    band: str | None = None
    samples: int = 0
    model_version: str = "0.6.0"


def confidence_band(candidate):
    if candidate.tier >= 2:
        return "priority"
    return "strong" if candidate.score >= 3 else "medium" if candidate.score >= 1.6 else "low"


def _group(rows, comments, top):
    # Suggestions only. Never bundle a paid post, an alert or another viewer's aside.
    if top.tier >= 2 or top.reason not in ("topic", "segment", "callback", "reference"):
        return (top.index,)
    terms = _terms(normalize(comments[top.index].text))
    peers = [
        r.index
        for r in rows
        if r.index != top.index
        and r.tier < 2
        and r.score >= 1
        and r.reason == top.reason
        and not terms.isdisjoint(_terms(normalize(comments[r.index].text)))
    ]
    return (top.index, *peers[:2])


_STATE, _TIMING = State(), Timing()


def describe(state=_STATE, timing=_TIMING, comments=(), screen=(), *, result=None, _scored=None, _viewers=()):
    """Indices refer only to this snapshot. Re-evaluate before acting on a preview."""
    from .calibration import AGREEMENT, COUNTS
    band = None

    details = {}
    visible = replace(state, busy=False)
    if _scored is None:
        ranked = rank(comments, visible, _details=details)
    else:
        ranked, details = _scored
    d = result or tick(state, timing, comments, screen, _ranked=ranked, _viewers=_viewers)
    rows = ranked[: {"fast": 3, "balanced": 8, "careful": 32}[state.quality]]
    rejected = {i: reason for i, reason in details.items() if isinstance(reason, str)}
    parts = {}
    for row in rows:
        f = details[row.index]
        if state.contextual and row.tier < 2:
            from .dialogue import contributions

            parts[row.index] = contributions(f)
            continue
        parts[row.index] = {k: round(v * CHAT[k], 6) for k, v in f.items() if v}
        if bonus := style_bonus(f, state):
            parts[row.index]["style"] = bonus
    preview = None
    if rows and d.action == "wait" and d.reason in ("busy", "playing", "generating", "owner", "partner", "interval"):
        if state.contextual:
            preview = choose(ranked, visible).index
        elif rows[0].tier >= 2 or rows[0].score >= 0.8:
            preview = rows[0].index
    phase = pause_kind(state, timing)
    limit = silence_limit(state, timing)
    wave = crowd(comments, state, _viewers)
    hot = state.spike or state.pace >= 1 or bool(wave)
    group, confidence = (), None
    text = ""
    if d.action == "reply":
        text = normalize(comments[d.index].text)
        top = next(r for r in ranked if r.index == d.index)
        group = _group(rows, comments, top)
        if not state.contextual:
            band = confidence_band(top)
            confidence = AGREEMENT.get(band)
    elif d.action == "vibe_react":
        group = wave
    quiet = d.action in ("wait", "review")
    serious = d.reason in ("technical", "care") or state.segment == "asmr"
    sarcasm = bool(_IRONY.search(text))
    if state.contextual and text:
        from .dialogue import ironic

        sarcasm = ironic(text)
    funny = (
        0
        if serious or (state.contextual and sarcasm)
        else min(
            1.0,
            0.65 * bool(_JOKE.search(text))
            + 0.35 * bool(wave and _LAUGH.fullmatch(normalize(comments[wave[0]].text))),
        )
    )
    clip = (
        0
        if quiet or serious
        else min(1.0, 0.5 * funny + 0.3 * hot + 0.2 * bool(wave) + 0.2 * (d.action == "react"))
    )
    if quiet:
        stance = "watch"
    elif serious or sarcasm:
        stance = "listen"
    elif d.action == "bit_or_philosophy" or (state.personality == "comic" and funny):
        stance = "boke"
    elif funny and state.personality != "gentle":
        stance = "tsukkomi"
    else:
        stance = "respond"
    energy = (
        0.0
        if quiet
        else 0.2
        if serious
        else min(
            1.0,
            {"gentle": 0.32, "dry": 0.35, "comic": 0.7}.get(state.personality, 0.5)
            + 0.2 * hot
            + 0.1 * funny,
        )
    )
    strategy = (
        "hold"
        if quiet
        else "recover"
        if phase == "awkward"
        else "deepen"
        if hot and state.topic
        else "wrap"
        if state.topic_turns >= 5
        else "bridge"
        if d.reason == "tangent"
        else "continue"
    )
    if quiet:
        future = ("recheck", "reply" if preview is not None else "listen")
    elif d.action == "crowd_question":
        future = ("listen", "recheck")
    elif strategy in ("recover", "wrap"):
        future = ("wrap", "topic_talk")
    else:
        future = ("listen", "vibe_react" if wave else "follow_up" if hot else "recheck")
    return Direction(
        d,
        phase,
        limit,
        max(0.0, limit - timing.silence),
        tuple(rows),
        parts,
        rejected,
        preview,
        group,
        stance,
        d.emotion or ("happy" if funny and not quiet else "neutral"),
        "chat" if group or preview is not None else "camera",
        d.motion or ("still" if quiet or serious else "nod" if energy < 0.7 else "wave"),
        "none" if quiet else "short" if hot or serious or d.action == "react" else "normal",
        round(energy, 2),
        round(funny, 2),
        round(clip, 2),
        strategy,
        future,
        confidence, band, COUNTS.get(band, 0),
    )
