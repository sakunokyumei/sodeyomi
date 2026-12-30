"""Bounded evidence for ordinary replies in the opt-in dialogue policy."""

import re

from . import dialogue_model
from .policy import Decision, _IRONY, _QUESTION, _REFERENCE, _terms, normalize

_QUESTION_END = re.compile(
    r"(?:何(?!も|だか|となく|気|でも)|ど(?:こ|れ|っち|んな|う|のくらい)(?!でも|かに|しても)|"
    r"いつ(?!も|でも)|いくつ(?!も|でも))[^。!?]{0,28}$|"
    r"(?:[うくすつぬぶむるた]の|なの|ないの|かな|かね|んだろう?|大丈夫そ)[。…]*$"
)
_DEICTIC = re.compile(r"^(?:じゃあ[、, ]*)?(?:あれ|そっち|あっち|こっち|そちら|あちら|こちら|どれくらい)")
_BACKCHANNEL = re.compile(r"(?:そっか+|ふむ(?:ふむ)?|たしかに|確かに|ほんとそれ|そうなんだ|うんうん)[!。~ー]*$")
_RHETORICAL = re.compile(r"誰が.{0,28}(?:んだよ|わけ)|どこの.{0,24}(?:んだよ|だよ)|んなわけ|わけない(?:でしょ)?")
_CONTENT = re.compile(r"[一-龯々]+|[ァ-ヶa-z]{2,}|#[0-9]+")
_TURN_SHIFT = re.compile(r"(?:次|今度|今|いま)は|続いて|それとも")
_GENERIC = frozenset(("今", "前", "後", "一旦", "確認", "止", "説明", "予定", "最後"))


def is_question(text):
    return bool(_QUESTION.search(text) or _QUESTION_END.search(text))


def ironic(text):
    return bool(_IRONY.search(text) or _RHETORICAL.search(text))


def turn_terms(state):
    if not state.continuing or not state.utterances:
        return frozenset(), False
    latest = normalize(state.utterances[-1])
    terms = frozenset(term for term in _terms(latest) if _CONTENT.fullmatch(term) and term not in _GENERIC)
    return terms, bool(_TURN_SHIFT.search(latest))


def evidence(comment, state, text, legacy, score, turn, shifted, words):
    question = legacy["question"] or bool(_QUESTION_END.search(text))
    reference = question and bool(_REFERENCE.search(text) or _DEICTIC.search(text))
    overlap = bool(turn and not turn.isdisjoint(words))
    cosine = comment.turn_similarity
    # A latest-turn cosine is applicable only when the corresponding turn is present.
    semantic = 0.0
    if cosine is not None and state.continuing and state.utterances and state.utterances[-1].strip():
        semantic = max(-1.0, min(1.0, (cosine - 0.55) / 0.30))
    topic_match = legacy["topic"] or legacy["segment"] or legacy["callback"]
    direct = legacy["direct"] or comment.addressee == "self"
    unresolved = reference and not (overlap or semantic > 0.5 or (turn and not shifted))
    off_topic = (state.continuing and state.topic and question and not reference
                 and not (topic_match or overlap or direct or semantic > 0 or legacy["semantic"] > 0))
    return {
        "bias": 1.0,
        "legacy": max(-3.0, min(5.0, score)) / 2,
        "question": question,
        "topic_match": topic_match,
        "turn_match": overlap,
        "reference": reference,
        "turn_available": bool(turn),
        "irony": ironic(text),
        "backchannel": legacy["reaction"] or bool(_BACKCHANNEL.fullmatch(text)),
        "direct": direct,
        "turn_similarity": semantic,
        "unresolved": unresolved,
        "off_topic": bool(off_topic),
    }


def weighted(values):
    for name, weight in dialogue_model.WEIGHTS.items():
        if (value := values[name]):
            yield name, value * weight


def speech_limit(values, score):
    weak, reply, _ = dialogue_model.THRESHOLDS
    if values["off_topic"]:
        return min(score, weak)
    if values["unresolved"]:
        return min(score, (weak + reply) / 2)
    return score


def contributions(values):
    parts = dict(weighted(values))
    score = sum(parts.values())
    if penalty := speech_limit(values, score) - score:
        parts["grounding"] = penalty
    return {name: round(value, 6) for name, value in parts.items()}


def choose(ranked, state):
    top = ranked[0]
    gap = top.score - max(0.0, ranked[1].score if len(ranked) > 1 else 0.0)
    weak, reply, separation = dialogue_model.THRESHOLDS
    if top.score <= weak:
        return Decision("wait", "weak", margin=round(weak - top.score, 3))
    if top.score < reply or gap < separation:
        action = "wait" if state.overloaded or state.quality == "fast" else "review"
        return Decision(action, "uncertain", margin=round(gap, 3))
    return Decision("reply", top.reason, top.index, round(gap, 3))
