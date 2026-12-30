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
    addressee: str = ""  # Host evidence: "self", "other", or unknown (empty).
    turn_similarity: float | None = None  # Cosine against the latest audible turn.

    def __post_init__(self):
        if self.addressee not in ("", "self", "other"):
            raise ValueError("invalid addressee")
        value = self.turn_similarity
        if value is not None and (type(value) not in (int, float) or not -1 <= value <= 1):
            raise ValueError("invalid turn_similarity")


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
    utterances: tuple[str, ...] = ()  # oldest first, same topic
    answered: tuple[str, ...] = ()
    callbacks: tuple[str, ...] = ()
    personality: str = "balanced"
    quality: str = "balanced"
    topic_turns: int = 0
    pace: float = 0.0  # short horizon expected messages/sec
    connected: bool = True
    contextual: bool = False

    def __post_init__(self):
        for name in ("aliases", "previous", "related_terms", "utterances", "answered", "callbacks"):
            values = getattr(self, name)
            if isinstance(values, list):
                object.__setattr__(self, name, tuple(values))
            elif not isinstance(values, tuple):
                raise TypeError(name)
        if not math.isfinite(self.max_age) or self.max_age < 0:
            raise ValueError("invalid max_age")
        if self.personality not in ("balanced", "gentle", "comic", "dry"):
            raise ValueError("invalid personality")
        if self.quality not in ("fast", "balanced", "careful"):
            raise ValueError("invalid quality")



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


_QUESTION = re.compile(r"\?|¿|[吗嗎]$|나요$|까요$|ですか|ますか|どう思う|教えて|って何|でしょうか")
_ASK = re.compile(r"(?:\?|でしょうか|ですか|ますか|って何|教えて(?:ください)?|どう思う)[。.!?…w笑\s]*$")
_WELCOME = re.compile(r"初次见面|第一次来|처음 왔|primera vez aquí|初見(?:です|だよ|で失礼|[!。\s]|$)|初コメ|(?:はじ|初)めまして|初めて来|first time here")
_NEWS = re.compile(r"(?:(?<!不)合格|卒業|達成|優勝|クリア)(?:した|しました|できた)|受か(?:った|りました)|誕生日(?:です|だよ|[!。]|$)|内定もら|初めて.{1,24}できた|ついに.{1,24}できるようにな")
_CARE = re.compile(r"落ち込|つらい|しんど|不合格|眠れない|悲しい|疲れ(?:た|ました|ちゃった)|寂しい")
_TECH = re.compile(
    r"(?:音声|音量|マイク|音|声|画面|映像|配信|bgm)(?:が|は|の音が|ちょっと|少し|また|、|\s)*"
    r"(?:[聞聴]こえ(?:[なに]|ません|づら)|映ら(?:な|ず)|出(?:ない|ません|てません|ていない)|入って(?:ない|いません)|途切|止ま|固ま|真っ黒|出てな|小さ|大きすぎ|ミュート|割れ|ズレ|ずれ)|"
    r"(?:ハウリング(?:して|が|で|起き)|(?:声|マイク|音声|音)(?:が|は)?(?:二重|反響|こもって)|"
    r"(?:音声|マイク|音|声)(?:の音)?(?:が|は)?(?:左|右)?(?:の)?(?:片耳|片側|片方|左耳|右耳|左|右)"
    r"(?:から|で|に)?(?:しか|だけ)(?:聞こえ|聴こえ|出て)|"
    r"(?:左|右)(?:耳|側)?(?:から)?しか(?:音|声)?(?:が)?(?:聞こえ|聴こえ|出て))|"
    r"(?:no audio|can't hear|mic muted|frozen screen)"
)
_GAME = re.compile(r"足音|リロード|残弾|弾切れ|遮蔽物|リスポーン|ボス|装備|武器|回復|スコア|クリア|ステージ|(?<!素)敵|コンボ|セーブ|攻略|レベル|宝箱")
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
    "コーヒー 珈琲 エスプレッソ ドリップ 焙煎 coffee espresso 커피",
    "天体 星座 望遠鏡 流れ星 星空",
    "撮影 写真 一眼レフ レンズ カメラ",
    "歌枠 セトリ セットリスト 歌声 カラオケ karaoke setlist 노래",
    "音楽 作曲 歌詞 メロディ 楽曲",
    "ゲーム 攻略 ボス プレイ 装備 gaming gameplay 게임",
    "人工知能 機械学習 生成ai llm ニューラル",
    "料理 レシピ 材料 調味料 調理 cooking recipe",
    "目玉焼 目玉やき めだま焼 めだまやき 卵焼 黄身 半熟 白身 friedegg",
    "醤油 しょうゆ しょう油 ソース 塩胡椒 何かけ なにかけ",
    "猫 ねこ ネコ にゃんこ cat kitty 고양이",
    "犬 いぬ イヌ わんこ dog puppy 강아지",
    "推し活 推し色 ペンライト グッズ アクスタ",
    "衣装 新衣装 衣裳 outfit costume 服装",
    "配信機材 オーディオ ミキサー マイク microphone",
    "睡眠 寝落ち 安眠 眠り 寝つき sleep",
    "朝食 朝ごはん 朝ご飯 朝メシ モーニング breakfast",
    "辛さ 激辛 スパイス 唐辛子 スパイシー",
    "お絵描き イラスト 作画 線画 塗り drawing",
    "紅茶 ティー アールグレイ 茶葉",
    "宇宙 銀河 惑星 星雲 galaxy",
    "配信予定 次枠 次の枠 次の配信 schedule",
    "イヤホン 耳かき 囁き ささやき バイノーラル asmr whisper",
    "ラーメン らーめん 拉麺 細麺 替え玉",
    "寿司 すし 鮨 シャリ",
    "動物園 パンダ キリン ゾウさん レッサーパンダ 飼育員 zoo",
    "海の生き物 水族館 イルカ クラゲ ペンギン aquarium",
    "映画 シネマ movie cinema",
    "旅行 旅先 観光地 トラベル travel",
    "配信トラブル 音ズレ ハウリング ノイズ 音割れ",
)
_CONCEPTS = {w: f"#{i}" for i, group in enumerate(_GROUPS) for w in group.split()}
_CONCEPT = re.compile("|".join(re.escape(w) for w in sorted(_CONCEPTS, key=len, reverse=True)
                                if not w.isascii()))
_REFERENCE = re.compile(r"^(?:それ|その|あれ|あの|そこ|こっち|どっち|いつから|どのくらい|何分|何回|どれくらい|how long\b|what about that\b|그거|那个)")
_CALLBACK = re.compile(r"さっき|前回|この前|覚えて|例の|またあの|last time|remember")
_PEER = re.compile(r"^[^\s、,!?。]{1,18}(?:さん|くん|ちゃん)(?:へ|宛|[、, ](?:私も|僕も|わかる|同意|ありがとう))|^>>\d+")
_JOKE = re.compile(r"なんでやねん|それは草|誰がうまい|ツッコミ|ボケて|かーい|じゃんw|フラグ|大喜利|笑った|lol\b|ᄏᄏ|哈哈")
_IRONY = re.compile(r"さすが.*(?:ですねー|棒)|[（(]棒(?:読み)?[)）]|/s$|皮肉")
_TANGENT = re.compile(r"といえば|そういえば|ところで|話変わるけど|関連して|speaking of")
_BAIT = re.compile(r"荒らしに|連投する|釣られ|反応したら負け|無視できるかな|ragebait")
_AUDIO = re.compile(r"無音です|声が出ていない|音量が小さ|音ズレ|音ずれ|no sound|audio (?:is )?(?:gone|muted)|声音太小|没有声音|听不到声音|소리가 안|안 들려|sin audio")
_QUESTION_KEY = re.compile(r"[\s。!?,、~…]+|(?:ですか|ますか|なの|だっけ|かな|です|教えて)(?=[。!?\s]*$)")


def question_key(text):
    return _QUESTION_KEY.sub("", normalize(text).replace("しょうゆ", "醤油")
                             .replace("何時", "なんじ").replace("何かけ", "なにかけ"))


def valid_choice(choice, age):
    return choice and 0 <= age <= 35


def ignored(c, state, text):
    if c.paid or valid_choice(c.choice, c.age) or _report(text):
        return False
    if _BAIT.search(text):
        return True
    if state.answered and is_question(text, state):
        key = question_key(text)
        return bool(key and any(key == question_key(q) for q in state.answered[-16:]))
    return False


def is_question(text, state):
    if state.contextual:
        from .dialogue import is_question as dialogue_question

        return dialogue_question(text)
    return bool(_QUESTION.search(text))


_NEGATED = re.compile(r"小さくな|ミュート(?:じゃな|ではな|解除)|固まってい?な|止まったら|no sound issues|音(?:ズレ|ずれ)(?:は|が)?(?:してい?な|なし|ない)|(?:ハウリング|反響|二重)(?:は|が)?(?:じゃな|ではな|になってい?な|してい?な|なし|ない)|止まって(?:い)?な|割れて(?:い)?な|途切れて(?:い)?な|ずれて(?:い)?な|ズレて(?:い)?な|直った|治った|解決した|復旧した|戻った|聞こえるようにな")
_HYPOTHETICAL = re.compile(r"したら|できたら|したい|すれば|受かったら|もしも|だったら|じゃない|ではない")
_EXCITED = re.compile(r"眠れない(?:ほど|くらい|ぐらい)(?:楽し|嬉し|ワクワク|わくわく)")


def _welcome(text: str) -> bool:
    if not _WELCOME.search(text) or re.search(r"初見ですか|(?:初めまして|はじめまして|初見)(?:じゃ|では)な", text):
        return False
    return not re.search(r"常連|古参|初見詐欺|初見です(?:が|けど)?[!、。( ]*嘘|メンシ(?:プ)?[0-9]+年目", text)


def _care(text: str) -> bool:
    if not _CARE.search(text) or _EXCITED.search(text):
        return False
    return not _QUESTION.search(text) or bool(re.search(
        r"どう(?:やって|したら|すれば)|助けて|相談|対処法|乗り越え|アドバイス", text))


def _report(text: str) -> bool:
    if not (_TECH.search(text) or _AUDIO.search(text)):
        return False
    active = set()
    last = None
    for part in re.split(r"[。!?、,\n]|けど|けれど|ですが", text):
        target = re.search(r"画面|映像|音|声|マイク|bgm", part)
        if target:
            last = "video" if target[0] in ("画面", "映像") else "audio"
        if _NEGATED.search(part):
            active.discard(last)
        elif _TECH.search(part) or _AUDIO.search(part):
            active.add(last)
    return bool(active)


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
            if token in _CONCEPTS:
                terms.add(_CONCEPTS[token])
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
    if text.startswith("!") or (not c.paid and (not text or (_SKIP.fullmatch(text) and not valid_choice(c.choice, c.age)))):
        return False
    if (not c.paid and not c.addressed and _PEER.search(text)
            and not any(re.match(re.escape(normalize(a)) + r"(?:さん|くん|ちゃん)(?:へ|宛|[、, ])", text)
                        for a in s.aliases if normalize(a))):
        return False
    if not c.paid and text.startswith("@") and (s.aliases or not c.addressed):
        return any(re.match(r"@" + re.escape(normalize(a)) + r"(?:ちゃん|さん|様|さま)?(?:$|[\s、,!:?。])", text)
                   for a in s.aliases if a.strip())
    return True


def features(c: Comment, s: State, text: str, topic: set[str], *, words=None) -> dict[str, float]:
    question = bool(_QUESTION.search(text))
    terms = words if words is not None else _terms(text) if topic or s.callbacks else set()
    relevant = bool(topic and not topic.isdisjoint(terms))
    reference = bool(s.continuing and topic and question and _REFERENCE.search(text))
    callback = bool(s.callbacks and _CALLBACK.search(text) and any(
        not terms.isdisjoint(_terms(normalize(x))) for x in s.callbacks[-8:]))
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
        "brief": len(text.rstrip("!。?")) < (3 if question else 4),
        "member": c.member,
        "age": min(c.age / 45.0, 1.0),
        "recent": c.recent,
        "continuing": s.continuing and bool(s.topic),
        "topic": relevant,
        "reference": reference and not relevant,
        "callback": callback,
        "joke": bool(_JOKE.search(text) and not _IRONY.search(text)),
        "irony": bool(_IRONY.search(text)),
        "tangent": bool(_TANGENT.search(text) and question),
        "semantic": semantic,
    }


def _utility(values: dict[str, float], weights: dict[str, float]) -> float:
    return sum(v * weights[k] for k, v in values.items() if v)


def topic_terms(state: State) -> set[str]:
    terms = _terms(normalize(state.topic))
    if state.quality != "fast" and state.continuing:
        for line in state.utterances[-(5 if state.quality == "careful" else 3):]:
            terms.update(_terms(normalize(line)))
    for related in state.related_terms:
        terms.update(_terms(normalize(related)))
    if _CONCEPTS["目玉焼"] in terms:
        terms.add(_CONCEPTS["醤油"])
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
    # Sample across the queue. A one-off preparation pass only pays off on repeated templates.
    if not state.contextual and len(comments) >= 32 and all(c.similarity is None for c in comments):
        sample = {_TEMPLATE.sub("", normalize(comments[i * len(comments) // 16].text))
                  for i in range(16)}
    else:
        sample = None
    if sample is not None and len(sample) <= 8:
        from .prepared import Preparer, shortlist_prepared
        build = Preparer(state.aliases)
        return shortlist_prepared(
            [build(c) for c in comments], state, ages=[c.age for c in comments],
            viewers=range(len(comments)) if viewers is None else viewers,
            keys=[normalize(c.text) for c in comments] if keys is None else keys,
            recent=[c.recent for c in comments], choices=[c.choice for c in comments],
            seen=seen, limit=limit)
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


def style_bonus(f, state):
    joke = {"gentle": -0.4, "comic": 1.6, "dry": 0.8}.get(state.personality, 0.0)
    return (joke * f["joke"] + (0.7 if state.personality == "gentle" else 0) * f["care"]
            + (2.2 if state.topic_turns >= 5 and not state.spike else 0) * f["tangent"])


def technical_decay(age):
    """Keep the interrupt window intact, then fade the bonus over 18 seconds."""
    return CHAT["technical"] * min(1, max(0, (age - 12) / 18))


def rank(comments: Sequence[Comment], state: State, *, _details=None, _last_seen=None) -> list[Candidate]:
    """Rank already moderated candidates. Indices always refer to the caller's list."""
    if not state.connected or state.busy or state.segment in ("standby", "brb"):
        return []
    topic = topic_terms(state)
    if state.contextual:
        from . import dialogue

        turn, shifted = dialogue.turn_terms(state)
    ranked = []
    for i, c in enumerate(comments):
        text = normalize(c.text)
        if not _eligible(c, state, text) or ignored(c, state, text):
            if _details is not None:
                _details[i] = ("expired" if not 0 <= c.age <= state.max_age else
                               "reaction" if _SKIP.fullmatch(text) else
                               "filtered" if not _eligible(c, state, text) else "ignore")
            continue
        words = _terms(text) if state.contextual and turn else None
        f = features(c, state, text, topic, words=words)
        if f["technical"]:
            f["technical"] = 1 - technical_decay(c.age) / CHAT["technical"]
        if c.paid:
            tier, reason = 3, "support"
        elif valid_choice(c.choice, c.age):
            tier, reason = 2, "choice"
        elif f["fresh_ask"]:
            tier, reason = 1, "question"
        else:
            tier, reason = 0, "conversation"
        if tier < 2:
            reason = max((k for k, v in f.items() if v and CHAT[k] * v > 0 and k != "bias"),
                         key=lambda k: f[k] * CHAT[k], default=reason)
        score = _utility(f, CHAT) + style_bonus(f, state)
        if f["technical"] and c.age <= 12:
            tier, reason = 4, "technical"
        if state.contextual and tier < 2:
            if c.addressee == "other":
                if _details is not None:
                    _details[i] = "other_addressee"
                continue
            f = dialogue.evidence(c, state, text, f, score, turn, shifted, words)
            score = dialogue.speech_limit(f, sum(value for _, value in dialogue.weighted(f)))
            if f["unresolved"]:
                reason = "missing_referent"
            elif f["turn_similarity"] > 0 or f["turn_match"]:
                reason = "turn_context"
        if _details is not None:
            _details[i] = f
        ranked.append(Candidate(i, tier, round(score, 6), reason))
    # FIFO for support. On a tie prefer the fresher comment, then input order.
    ranked.sort(key=lambda r: (max(1, r.tier), comments[r.index].age if r.tier == 3 else r.score,
                               -comments[r.index].age,
                               -_last_seen[r.index] if _last_seen and r.tier < 2 else 0), reverse=True)
    return ranked


def choose(ranked: Sequence[Candidate], state: State) -> Decision:
    """Arbitrate against waiting (utility 0). Review means ask a stronger judge."""
    if not state.connected:
        return Decision("wait", "disconnected")
    if state.busy or state.segment in ("standby", "brb"):
        return Decision("wait", "busy")
    if not ranked:
        return Decision("wait", "empty")
    top = ranked[0]
    if top.tier >= 2:
        return Decision("reply", top.reason, top.index)
    if state.contextual:
        from . import dialogue

        return dialogue.choose(ranked, state)
    gap = top.score - max(0.0, ranked[1].score if len(ranked) > 1 else 0.0)
    if top.score < -1.0 or (state.continuing and top.score <= 0 and state.quality != "careful"
                            and top.reason in ("conversation", "question")):
        return Decision("wait", "weak", margin=round(-top.score, 3))
    if state.quality != "careful" and top.reason in ("topic", "callback", "reference", "segment") and top.score >= 1.0:
        return Decision("reply", top.reason, top.index, round(gap, 3))
    if top.score < 0.8 or (gap < 0.55 and top.score < 2.5 and top.reason not in ("welcome", "fresh_ask", "technical")):
        return Decision("wait" if state.overloaded or state.quality == "fast" else "review", "uncertain", margin=round(gap, 3))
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
    if not state.connected:
        return Decision("wait", "disconnected")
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


def decide(comments: Sequence[Comment], state: State = State(), *, _ranked=None) -> Decision:
    decision = choose(rank(comments, state) if _ranked is None else _ranked, state)
    if state.fill and decision.action == "wait" and decision.reason in ("empty", "weak"):
        return filler(state)
    if decision.index is not None:
        emotion, motion = delivery(comments[decision.index].text)
        return Decision(decision.action, decision.reason, decision.index, decision.margin, emotion, motion)
    return decision
