"""Stateless on-air decisions. The host owns moderation, time and side effects."""
from __future__ import annotations

import math
import re
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass

from .weights import BEATS, CHAT


@dataclass(frozen=True, slots=True)
class Comment:
    text: str
    age: float = 0.0
    paid: bool = False
    choice: bool = False
    addressed: bool = False
    recent: bool = False  # This viewer already received a reply in the last 120s.
    member: bool = False
    similarity: float | None = None  # Optional document/document cosine.


@dataclass(frozen=True, slots=True)
class State:
    topic: str = ""
    continuing: bool = False
    segment: str = "just_chatting"
    busy: bool = False
    overloaded: bool = False
    prefer_questions: bool = False
    aliases: tuple[str, ...] = ()
    max_age: float = 60.0
    # Only enable filler when the host's silence timer allows it.
    fill: bool = False
    planned: bool = False
    active: int = 0
    spike: bool = False
    memory: bool = False
    playful: bool = False
    previous: tuple[str, ...] = ()
    related_terms: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class Decision:
    action: str
    reason: str
    index: int | None = None
    margin: float | None = None  # Utility gap within a priority tier, not a probability.
    emotion: str = ""
    motion: str = ""


@dataclass(frozen=True, slots=True)
class Candidate:
    index: int
    tier: int
    score: float
    reason: str


_QUESTION = re.compile(r"\?|ですか|ますか|どう思う|教えて|って何|でしょうか")
_ASK = re.compile(r"(?:\?|でしょうか|ですか|ますか|って何|教えて(?:ください)?|どう思う)[。.!?…w笑\s]*$")
_WELCOME = re.compile(r"初見(?:です|だよ|で失礼|[!。\s]|$)|初コメ|(?:はじ|初)めまして|初めて来|first time here")
_NEWS = re.compile(r"(?:合格|卒業|達成|優勝|クリア)(?:した|しました|できた)|受か(?:った|りました)|誕生日(?:です|だよ|[!。]|$)|内定もら|初めて.{1,24}できた|ついに.{1,24}できるようにな")
_CARE = re.compile(r"落ち込|つらい|しんど|不合格|眠れない|悲しい|疲れ(?:た|ました|ちゃった)|寂しい")
_TECH = re.compile(
    r"(?:音声|マイク|音|声|画面|映像|配信|bgm)(?:が|は|の音が|ちょっと|少し|また|、|\s)*"
    r"(?:聞こえ[なに]|聴こえ[なに]|途切|止ま|固ま|真っ黒|出てな|小さ|大きすぎ|ミュート|割れ|ズレ|ずれ)|"
    r"(?:ハウリング(?:して|が|で|起き)|(?:声|マイク|音声|音)(?:が|は)?(?:二重|反響|こもって)|"
    r"(?:音声|マイク|音|声)(?:の音)?(?:が|は)?(?:左|右)?(?:の)?(?:片耳|片側|片方|左耳|右耳|左|右)"
    r"(?:から|で|に)?(?:しか|だけ)(?:聞こえ|聴こえ|出て)|"
    r"(?:左|右)(?:耳|側)?(?:から)?しか(?:音|声)?(?:が)?(?:聞こえ|聴こえ|出て))|"
    r"(?:no audio|can't hear|mic muted|frozen screen)"
)
_GAME = re.compile(r"足音|リロード|残弾|弾切れ|遮蔽物|リスポーン|ボス|装備|武器|回復|スコア|クリア|ステージ|敵|コンボ|セーブ|攻略|レベル|宝箱")
_SONG = re.compile(r"歌声|歌い|歌って|歌詞|(?<!ワ)サビ|歌唱|歌い方|曲の余韻|高音|低音|選曲|ハモ|ビブラート|曲目|歌枠")
_REACT = re.compile(r"^(?:なるほど|やばい|わかる|かわいい|可愛い|ナイス|すごい|うまい|そうだね|うん|へえ|おお+|いいね|nice)[w!。~ー]*$")
_SKIP = re.compile(r"^(?:[w草笑8!?。、…\s]+|[👏😂🤣❤♥️]+|lul|kekw)$")
_WORD = re.compile(r"[a-z0-9]+|[一-龯々ァ-ヶー]+|[ぁ-ん]{3,}")
_COMMON = frozenset(["配信", "今日", "明日", "昨日", "最近", "好き", "今回", "次回", "ですか", "ますか", "ください", "してる", "だった", "なのか", "どうし", "だよね"])
# Match whole concepts before the expensive semantic shortlist. Hosts can add
# domain-specific synonyms without changing the learned coefficients.
_GROUPS = (
    "自転車 ロードバイク サイクリング ギア ペダル 変速 チェーン クロスバイク",
    "水泳 プール クロール 平泳ぎ 泳ぎ 背泳ぎ",
    "引越 引っ越 荷造り 段ボール 新居 物件",
    "パン屋 ベーカリー クロワッサン バゲット 食パン",
    "コーヒー 珈琲 エスプレッソ ドリップ 焙煎",
    "天体 星座 望遠鏡 流れ星 星空",
    "撮影 写真 一眼レフ レンズ カメラ",
    "歌枠 セトリ セットリスト 歌声 カラオケ",
    "音楽 作曲 歌詞 メロディ 楽曲",
    "ゲーム 攻略 ボス プレイ 装備",
    "人工知能 機械学習 生成ai llm ニューラル",
    "料理 レシピ 材料 調味料 調理",
)
_CONCEPTS = {w: f"#{i}" for i, group in enumerate(_GROUPS) for w in group.split()}
_CONCEPT = re.compile("|".join(map(re.escape, _CONCEPTS)))
_NEGATED = re.compile(r"(?:ハウリング|反響|二重)(?:は|が)?(?:じゃな|ではな|になってい?な|してい?な|なし|ない)|止まって(?:い)?な|割れて(?:い)?な|途切れて(?:い)?な|ずれて(?:い)?な|ズレて(?:い)?な|直った|治った|解決した|復旧した|戻った|聞こえるようにな")
_HYPOTHETICAL = re.compile(r"したら|できたら|したい|すれば|受かったら|もしも|だったら|じゃない|ではない")
_EXCITED = re.compile(r"眠れない(?:ほど|くらい|ぐらい)(?:楽し|嬉し|ワクワク|わくわく)")


def _welcome(text: str) -> bool:
    if not _WELCOME.search(text) or "初見ですか" in text:
        return False
    return not re.search(r"常連|古参|初見詐欺|初見です(?:が|けど)?[!、。( ]*嘘|メンシ(?:プ)?[0-9]+年目", text)


def _care(text: str) -> bool:
    if not _CARE.search(text) or _EXCITED.search(text):
        return False
    return not _QUESTION.search(text) or bool(re.search(
        r"どう(?:やって|したら|すれば)|助けて|相談|対処法|乗り越え|アドバイス", text))


def _report(text: str) -> bool:
    if not _TECH.search(text):
        return False
    return any(_TECH.search(part) and not _NEGATED.search(part)
               for part in re.split(r"[。!?\n]|けど|けれど|ですが", text))


_INVISIBLE = re.compile(r"[\u00ad\u200b-\u200f\u202a-\u202e\u2060-\u206f\ufeff]")


def normalize(text: str) -> str:
    return unicodedata.normalize("NFKC", _INVISIBLE.sub("", text)).casefold().strip()


def _terms(text: str) -> set[str]:
    # Avoid scoring shared function words like ですか or って as topic matches.
    terms = {_CONCEPTS[m] for m in _CONCEPT.findall(text)}
    for token in _WORD.findall(text):
        if token == "ai":
            terms.add(_CONCEPTS["人工知能"])
        if token.isascii():
            if len(token) >= 2:
                terms.add(token)
        elif "ぁ" <= token[0] <= "ん":
            terms.update(token[i:i + 3] for i in range(len(token) - 2))
        elif len(token) == 1:
            if token not in "今日何次好思来見聞教時人私僕気話焼":
                terms.add(token)
        else:
            terms.update(token[i:i + 2] for i in range(len(token) - 1))
    terms.update(re.findall(r"[ぁ-ん]{2}[一-龯]", text))
    return terms - _COMMON


def _eligible(c: Comment, s: State, text: str) -> bool:
    if not 0 <= c.age <= s.max_age or not math.isfinite(c.age):
        return False
    if text.startswith("!") or (not c.paid and (not text or _SKIP.fullmatch(text))):
        return False
    if not c.paid and text.startswith("@") and (s.aliases or not c.addressed):
        return any(re.match(r"@" + re.escape(normalize(a)) + r"(?:ちゃん|さん|様|さま)?(?:$|[\s、,!:?。])", text)
                   for a in s.aliases if a.strip())
    return True


def features(c: Comment, s: State, text: str, topic: set[str]) -> dict[str, float]:
    question = bool(_QUESTION.search(text))
    relevant = bool(topic and topic.intersection(_terms(text)))
    body = text.removeprefix("@")
    direct = c.addressed or any(
        body.startswith(alias) and not re.match(r"[ァ-ヶa-z]", body[len(alias):])
        for alias in map(normalize, s.aliases) if alias
    )
    # Missing semantic evidence is neutral. Never treat an absent encoder as cosine zero.
    semantic = 0.0
    if s.continuing and s.topic and c.similarity is not None and math.isfinite(c.similarity):
        semantic = max(-1.0, min(1.0, (c.similarity - 0.54) / 0.18))
    return {
        "bias": 1.0,
        "question": question,
        "fresh_ask": bool(s.prefer_questions and c.age <= 25 and (ask := _ASK.search(text))
                          and any(ch.isalnum() for ch in text[:ask.start()])),
        "direct": direct,
        "welcome": _welcome(text),
        "news": not question and bool(_NEWS.search(text) and not _HYPOTHETICAL.search(text)),
        "care": _care(text),
        "technical": _report(text),
        "segment": bool((s.segment == "gaming" and _GAME.search(text))
                        or (s.segment == "karaoke" and _SONG.search(text))),
        "reaction": bool(_REACT.fullmatch(text)),
        "brief": len(text.rstrip("!。?")) < 4,
        "member": c.member,
        "age": min(c.age / 45.0, 1.0),
        "recent": c.recent,
        "continuing": s.continuing and bool(s.topic),
        "topic": relevant,
        "semantic": semantic,
    }


def _utility(values: dict[str, float], weights: dict[str, float]) -> float:
    return sum(v * weights[k] for k, v in values.items() if v)


def topic_terms(state: State) -> set[str]:
    terms = _terms(normalize(state.topic))
    for related in state.related_terms:
        terms.update(_terms(normalize(related)))
    return terms


_TEMPLATE = re.compile(r"\d+|[\s!?。、~ー]+")


def diverse(ranked: Sequence[Candidate], comments: Sequence[Comment]) -> list[Candidate]:
    """Keep one of each repeated template in front for costly second-stage review."""
    first, deferred = [], []
    seen = set()
    for item in ranked:
        key = _TEMPLATE.sub("", normalize(comments[item.index].text))
        if item.tier < 2 and key and key in seen:
            deferred.append(item)
        else:
            first.append(item)
            seen.add(key)
    return first + deferred


def shortlist(comments: Sequence[Comment], state: State, *, viewers=None, keys=None,
              seen=(), limit: int = 4) -> list[int]:
    """Return source indices. Opaque host identifiers are never persisted."""
    if type(limit) is not int or limit < 1:
        raise ValueError("expected a positive limit")
    if any(xs is not None and len(xs) != len(comments) for xs in (viewers, keys)):
        raise ValueError("parallel arrays must match comments")
    used = set(seen)
    authors = set()
    result = []
    for candidate in diverse(rank(comments, state), comments):
        i = candidate.index
        author = viewers[i] if viewers is not None else i
        key = keys[i] if keys is not None else normalize(comments[i].text)
        if not comments[i].paid and (not key or key in used or author in authors):
            continue
        authors.add(author)
        used.add(key)
        result.append(i)
        if len(result) == limit:
            break
    return result


def rank(comments: Sequence[Comment], state: State) -> list[Candidate]:
    """Rank already moderated candidates. Indices always refer to the caller's list."""
    if state.busy or state.segment in ("standby", "brb"):
        return []
    topic = topic_terms(state)
    ranked = []
    for i, c in enumerate(comments):
        text = normalize(c.text)
        if not _eligible(c, state, text):
            continue
        f = features(c, state, text, topic)
        if c.paid:
            tier, reason = 3, "support"
        elif c.choice and c.age <= 35:
            tier, reason = 2, "choice"
        elif f["fresh_ask"]:
            tier, reason = 1, "question"
        else:
            tier, reason = 0, "conversation"
        if tier < 2:
            reason = max((k for k, v in f.items() if v and CHAT[k] * v > 0 and k != "bias"),
                         key=lambda k: f[k] * CHAT[k], default=reason)
        ranked.append(Candidate(i, tier, _utility(f, CHAT), reason))
    # FIFO for support. On a tie prefer the fresher comment, then input order.
    ranked.sort(key=lambda r: (max(1, r.tier), comments[r.index].age if r.tier == 3 else r.score,
                               -comments[r.index].age), reverse=True)
    return ranked


def choose(ranked: Sequence[Candidate], state: State) -> Decision:
    """Arbitrate against waiting (utility 0). Review means ask a stronger judge."""
    if state.busy or state.segment in ("standby", "brb"):
        return Decision("wait", "busy")
    if not ranked:
        return Decision("wait", "empty")
    top = ranked[0]
    if top.tier >= 2:
        return Decision("reply", top.reason, top.index)
    gap = top.score - max(0.0, ranked[1].score if len(ranked) > 1 else 0.0)
    if top.score < -1.0:
        return Decision("wait", "weak", margin=round(-top.score, 3))
    if top.score < 0.8 or (gap < 0.55 and top.score < 2.5 and top.reason not in ("welcome", "fresh_ask", "technical")):
        return Decision("wait" if state.overloaded else "review", "uncertain", margin=round(gap, 3))
    return Decision("reply", top.reason, top.index, round(gap, 3))


KINDS = ("topic_talk", "vibe_react", "stream_lore", "crowd_question", "bit_or_philosophy")


def beat_features(s: State, kind: str) -> dict[str, float]:
    return {
        **{k: float(kind == k) for k in KINDS},
        "planned_topic": kind == "topic_talk" and s.planned,
        "game_topic": kind == "topic_talk" and s.segment in ("gaming", "karaoke"),
        "spike_react": kind == "vibe_react" and s.spike,
        "has_lore": kind == "stream_lore" and s.memory,
        "active_question": kind == "crowd_question" and s.active >= 2,
        "playful_bit": kind == "bit_or_philosophy" and s.playful,
        "repeats": s.previous[-8:].count(kind),
    }


def filler(state: State, *, bias: dict[str, float] | None = None) -> Decision:
    if state.busy or not state.fill or state.segment in ("standby", "brb", "ending", "solo"):
        return Decision("wait", "hold")
    options = [k for k in KINDS if k not in state.previous[-2:]
               and (k not in ("vibe_react", "crowd_question") or state.active >= 2)
               and (k != "stream_lore" or state.memory)]
    if not options:
        # No evidence for a callback or crowd. Revisit a subject, never invent chat.
        options = [k for k in ("topic_talk", "bit_or_philosophy") if k not in state.previous[-1:]]
    best = max(options, key=lambda k: _utility(beat_features(state, k), BEATS) + (bias or {}).get(k, 0))
    return Decision(best, "silence")


def delivery(text: str) -> tuple[str, str]:
    """Return optional performance cues. Never copy viewer text into a cue."""
    t = normalize(text)
    if _report(t):
        return "neutral", "tilt"
    if _care(t):
        return "neutral", "nod"
    if not _QUESTION.search(t) and _NEWS.search(t) and not _HYPOTHETICAL.search(t):
        return "happy", "nod"
    if _welcome(t):
        return "happy", "wave"
    return "", ""


def decide(comments: Sequence[Comment], state: State = State()) -> Decision:
    decision = choose(rank(comments, state), state)
    if state.fill and decision.action == "wait" and decision.reason in ("empty", "weak"):
        return filler(state)
    if decision.index is not None:
        emotion, motion = delivery(comments[decision.index].text)
        return Decision(decision.action, decision.reason, decision.index, decision.margin, emotion, motion)
    return decision
