import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

import sodeyomi as sy
from sodeyomi.__main__ import dispatch
from sodeyomi.replay import evaluate

C, S, T = sy.Comment, sy.State, sy.Timing
ROOT = Path(__file__).resolve().parents[1]


class DirectionTests(unittest.TestCase):
    def test_default_and_manual(self):
        for segment, seconds in [("just_chatting", 4), ("gaming", 8), ("karaoke", 10), ("asmr", 14)]:
            state = S(fill=True, active=3, segment=segment)
            self.assertEqual(sy.silence_limit(state), seconds)
            for n in [seconds - 0.001, seconds]:
                d = sy.tick(state, T(silence=n, since_reply=n))
                self.assertEqual(d.action == "wait", n < seconds)
        self.assertEqual(
            sy.tick(S(fill=True, active=3), T(silence=4, since_reply=4)).action, "crowd_question"
        )
        self.assertEqual(sy.tick(S(fill=True), T(silence=4, fill_gap=5)).action, "wait")
        self.assertEqual(sy.tick(S(fill=True), T(silence=4, polling=True)).action, "wait")
        self.assertEqual(
            sy.tick(S(fill=True), T(silence=4, since_reply=4), [C("今何時？")]).reason, "interval"
        )
        self.assertEqual(sy.silence_limit(S(spike=True), T(dead_air=18)), 18)

    def test_turns(self):
        for gate in ("partner", "playing", "generating", "mic"):
            p = sy.describe(S(fill=True), T(silence=20, **{gate: True}), [C("音声が出てない")])
            self.assertEqual((p.decision.action, p.preview), ("wait", 0))
        self.assertEqual(sy.tick(S(), T(since_partner=1.19), [C("初見です")]).reason, "partner")
        self.assertEqual(sy.tick(S(connected=False, fill=True), T(silence=50)).reason, "disconnected")
        self.assertEqual(sy.tick(S(connected=False), T(urgent=True)).action, "producer_cue")

    def test_tech(self):
        for text in ["声が途切れる", "没有声音", "no sound", "소리가 안 들려", "sin audio"]:
            posts = [C("支援", paid=True), C(text)]
            self.assertEqual(sy.tick(S(), T(since_reply=1), posts).index, 1)
            self.assertEqual(sy.decide(posts).index, 1)
            self.assertEqual(sy.shortlist(posts, S())[0], 1)
        for c in [
            C("音声が戻った"),
            C("音が途切れてないよ"),
            C("音が途切れてる", age=13),
            C("@他 音が途切れてる"),
        ]:
            self.assertEqual(sy.tick(S(), T(since_reply=1), [c]).action, "wait")

    def test_context(self):
        for t in ["何かける？", "醤油派？", "黄身は半熟が好き？", "それって何分焼くの？"]:
            d = sy.decide([C("次のゲーム何する？"), C(t)], S(topic="目玉焼き", continuing=True))
            self.assertEqual(d.index, 1, t)
        state = S(topic="晩ご飯", continuing=True, utterances=("最近はコーヒーも好き", "おいしいよね"))
        self.assertEqual(sy.decide([C("どこのcoffeeが好き？")], state).index, 0)
        self.assertEqual(
            sy.decide([C("この前の望遠鏡どうだった？")], replace(state, callbacks=("天体",))).reason,
            "callback",
        )
        for t in ["佐藤さんへ おすすめは？", "@someone どこ？", "反応したら負け"]:
            self.assertEqual(sy.decide([C(t)]).action, "wait")
        self.assertEqual(sy.decide([C("しょうゆ派？")], S(answered=("醤油派？",))).action, "wait")

    def test_pause(self):
        self.assertEqual(sy.silence_limit(S(utterances=("えっと",))), 6)
        self.assertEqual(sy.silence_limit(S(utterances=("なんでやねん",))), 3)
        self.assertGreater(
            sy.silence_limit(S(utterances=("何派？",))),
            sy.silence_limit(S(spike=True, utterances=("何派？",))),
        )
        self.assertEqual(sy.describe(S(fill=True, topic_turns=6), T(silence=4)).topic_action, "recover")

    def test_session(self):
        s = sy.Session()
        state = S(fill=True, active=3)
        p = s.propose(0, state, T(), [C("何時ですか？")], explain=True)
        s.commit(p.decision, 0)
        s.playback_ended(10, "お昼だよ")
        self.assertEqual(s.propose(13.99, state, T(silence=60), [C("何時ですか？")]).action, "wait")
        self.assertEqual(s.propose(14, state, T(silence=60)).action, "crowd_question")
        s.observe(15, "a")
        for i in range(10):
            s.observe(16, i)
        self.assertGreater(s.audience.pace(16), 1)
        self.assertEqual(s.audience.pace(80), 0)
        s.reset()
        self.assertEqual(s.propose(0, state, T(), [C("何時ですか？")]).action, "reply")

    def test_delivery(self):
        p = sy.describe(S(personality="comic", spike=True), T(), [C("なんでやねん！")])
        self.assertEqual(p.stance, "boke")
        self.assertGreater(p.clip, 0)
        self.assertEqual(sy.describe(comments=[C("なんでやねん！")]).stance, "tsukkomi")
        self.assertNotEqual(sy.describe(comments=[C("さすがですねー（棒）")]).stance, "tsukkomi")
        self.assertEqual(sy.describe(S(topic_turns=5), comments=[C("次はどこ？")]).topic_action, "wrap")
        p = sy.describe(
            S(topic="猫", continuing=True, spike=True), T(), [C("猫の名前は？"), C("猫の年齢は？")]
        )
        self.assertEqual(p.group, (0, 1))
        self.assertEqual(p.topic_action, "deepen")
        self.assertIn("follow_up", p.next_actions)
        self.assertIn("topic", p.contributions[0])
        self.assertGreater(p.confidence, 0)
        self.assertLess(p.confidence, 1)

    def test_crowd(self):
        for active in (0, 3):
            p = sy.describe(S(active=active), T(), [C("草"), C("笑"), C("www")])
            self.assertEqual(p.decision.action, "vibe_react" if active else "wait")
        self.assertEqual(sy.tick(S(active=4), T(), [C("草", age=7)] * 4).action, "wait")

    def test_prepared_signals(self):
        state = S(
            topic="猫",
            continuing=True,
            callbacks=("陶芸",),
            personality="comic",
            answered=("第11回はいつ？",),
            topic_turns=5,
        )
        posts = [
            C(x)
            for x in (
                "猫の名前は？",
                "それ何歳？",
                "さっきの陶芸の話は？",
                "なんでやねん",
                "第11回はいつ？",
                "第12回はいつ？",
                "ところで次枠は？",
                "釣られてる",
                "マイクがミュート",
            )
        ]
        build = sy.Preparer()
        for c in posts:
            self.assertEqual(build(c), sy.prepare(c))
        self.assertEqual(sy.shortlist(posts, state, limit=10), sy.shortlist(posts * 5, state, limit=10))

    def test_validation(self):
        for packet in [
            {"timing": {"dead_air": -1}},
            {"timing": {"pause": "fake"}},
            {"state": {"quality": "wrong"}},
            {"state": {"connected": "no"}},
        ]:
            with self.assertRaises((TypeError, ValueError)):
                dispatch(packet)
        self.assertEqual(dispatch({"timing": {"dead_air": 18}}, explain=True).threshold, 18)

    def test_channel_votes(self):
        source, dest = sy.Session(), sy.Session()
        source.rate("topic_talk", False)
        dest.load_preferences(source.preferences())
        self.assertEqual(dest.preferences(), {"topic_talk": [-1]})
        with self.assertRaises(ValueError):
            dest.load_preferences({"topic_talk": [True]})

    def test_replay(self):
        self.assertEqual(evaluate(ROOT / "training/unseen.jsonl")["total"], 27)
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "slates.jsonl"
            path.write_text(json.dumps({"stream": "test", "packet": {}, "expected": 42}))
            with self.assertRaises(ValueError):
                evaluate(path)
