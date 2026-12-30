"""Bounded queue hosts may prepare a post once and rescore it across turns."""

from __future__ import annotations

import math
import re
from collections import OrderedDict
from collections.abc import Sequence
from dataclasses import dataclass, replace

from .policy import (
    _CALLBACK,
    _GAME,
    _REFERENCE,
    _SKIP,
    _SONG,
    _TEMPLATE,
    CHAT,
    Comment,
    State,
    _eligible,
    _terms,
    _utility,
    features,
    ignored,
    normalize,
    question_key,
    style_bonus,
    topic_terms,
    valid_choice,
    technical_decay,
)


@dataclass(frozen=True, slots=True)
class Prepared:
    """A post tied to one author profile. Drop on removal or metadata change."""

    paid: bool
    aliases: tuple[str, ...]
    allowed: bool
    reaction: bool
    template: str
    terms: frozenset[str]
    question: bool
    game: bool
    song: bool
    static: float
    technical: bool
    reference: bool
    callback: bool
    joke: bool
    care: bool
    tangent: bool
    key: str
    bait: bool
    addressee: str = ""


def prepare(comment: Comment, aliases: tuple[str, ...] = ()) -> Prepared:
    return _prepare(comment, aliases, normalize(comment.text))


# Numeric counters often vary within the same burst. Keep the exact digit
# count for length-sensitive patterns and restore numeric terms per post.
_NUMBER = re.compile(r"[0-9]+")
_UNSAFE_NUMBER = re.compile(r"[a-z][0-9]|[0-9][a-z]")


class Preparer:
    """Per-queue bounded reuse. Clear alongside pending comments."""

    def __init__(self, aliases=(), limit=128):
        if type(limit) is not int or limit < 1:
            raise ValueError("limit must be positive")
        self.aliases = tuple(aliases)
        self.limit = limit
        self._cache = OrderedDict()
        self._numeric = not any(_NUMBER.search(normalize(a)) for a in self.aliases)

    def clear(self):
        self._cache.clear()

    def __call__(self, comment: Comment) -> Prepared:
        text = normalize(comment.text)
        if not self._numeric or text.startswith("@") or _UNSAFE_NUMBER.search(text):
            return _prepare(comment, self.aliases, text)
        digits = _NUMBER.findall(text)
        if digits and _SKIP.fullmatch(text):
            return _prepare(comment, self.aliases, text)
        canonical = _NUMBER.sub(lambda m: "0" * len(m[0]), text) if digits else text
        key = (canonical, comment.paid, comment.addressed, comment.member, comment.addressee)
        p = self._cache.get(key)
        if p is None:
            p = _prepare(comment, self.aliases, canonical)
            self._cache[key] = p
            if len(self._cache) > self.limit:
                self._cache.popitem(last=False)
        else:
            self._cache.move_to_end(key)
        if not digits:
            return p
        terms = p.terms.difference("0" * len(d) for d in digits if len(d) >= 2)
        terms = terms.union(d for d in digits if len(d) >= 2)
        return Prepared(p.paid, p.aliases, p.allowed, p.reaction, p.template, terms, p.question, p.game,
                        p.song, p.static, p.technical, p.reference, p.callback, p.joke, p.care,
                        p.tangent, text if p.key else "", p.bait, p.addressee)


def _prepare(comment, aliases, text):
    """Age, recent, choice and similarity are supplied or evaluated later."""
    state = State(aliases=aliases, prefer_questions=True)
    c = (
        replace(comment, age=0.0, recent=False)
        if comment.age or comment.recent
        else comment
    )
    values = features(c, state, text, set())
    question = values.pop("fresh_ask")
    return Prepared(
        c.paid,
        aliases,
        _eligible(replace(c, choice=False) if c.choice else c, state, text),
        bool(_SKIP.fullmatch(text)),
        _TEMPLATE.sub("", text),
        frozenset(_terms(text)),
        bool(question),
        bool(_GAME.search(text)),
        bool(_SONG.search(text)),
        _utility(values, CHAT),
        values["technical"],
        bool(values["question"] and _REFERENCE.search(text)),
        bool(_CALLBACK.search(text)),
        values["joke"], values["care"], values["tangent"],
        text if values["question"] else "",
        ignored(replace(c, choice=False) if c.choice else c, state, text),
        c.addressee,
    )


def shortlist_prepared(
    posts: Sequence[Prepared],
    state: State,
    *,
    ages,
    viewers,
    keys,
    recent,
    choices,
    seen=(),
    limit=4,
) -> list[int]:
    """First pass only, before embedding. All parallel arrays use input order."""
    if type(limit) is not int or limit < 1:
        raise ValueError("expected positive limit")
    if any(len(arr) != len(posts) for arr in (ages, viewers, keys, recent, choices)):
        raise ValueError("parallel arrays must match posts")
    if not state.connected or state.busy or state.segment in ("standby", "brb"):
        return []
    terms = topic_terms(state)
    continuing = CHAT["continuing"] if state.continuing and state.topic else 0.0
    gaming = state.segment == "gaming"
    singing = state.segment == "karaoke"
    answered = {question_key(q) for q in state.answered[-16:]} - {""}
    callbacks = [_terms(normalize(x)) for x in state.callbacks[-8:]]
    style = state.personality != "balanced" or state.topic_turns >= 5
    ranked = []
    for i, p in enumerate(posts):
        if p.aliases != state.aliases:
            raise ValueError("re-prepare posts after changing aliases")
        age = ages[i]
        choice = valid_choice(choices[i], age)
        if not (p.allowed or (p.reaction and choice)) or not 0 <= age <= state.max_age or not math.isfinite(age):
            continue
        if not (p.paid or choice) and (p.bait or (
                answered and p.key and not p.technical and question_key(p.key) in answered)):
            continue
        tier = 4 if p.technical and age <= 12 else 3 if p.paid else 2 if choice else 1
        if state.contextual and p.addressee == "other" and tier == 1:
            continue
        score = p.static - (technical_decay(age) if p.technical else 0)
        if state.prefer_questions and p.question and age <= 25:
            score += CHAT["fresh_ask"]
        if (gaming and p.game) or (singing and p.song):
            score += CHAT["segment"]
        score += min(age / 45.0, 1.0) * CHAT["age"]
        if recent[i]:
            score += CHAT["recent"]
        score += continuing
        if terms and not p.terms.isdisjoint(terms):
            score += CHAT["topic"]
        elif terms and state.continuing and p.reference:
            score += CHAT["reference"]
        if p.callback and any(not p.terms.isdisjoint(x) for x in callbacks):
            score += CHAT["callback"]
        if style:
            score += style_bonus({"joke": p.joke, "care": p.care, "tangent": p.tangent}, state)
        ranked.append((-tier, -age if tier == 3 else -round(score * 1_000_000), age, i))
    ranked.sort()
    templates, authors, used = set(), set(), set(seen)
    result, later = [], []
    for tier, _, _, i in ranked:
        key = posts[i].template
        if tier == -1 and key and key in templates:
            later.append(i)
            continue
        templates.add(key)
        if not posts[i].paid and (
            not keys[i] or keys[i] in used or viewers[i] in authors
        ):
            continue
        authors.add(viewers[i])
        used.add(keys[i])
        result.append(i)
        if len(result) == limit:
            return result
    for i in later:
        if keys[i] and keys[i] not in used and viewers[i] not in authors:
            authors.add(viewers[i])
            used.add(keys[i])
            result.append(i)
            if len(result) == limit:
                break
    return result
