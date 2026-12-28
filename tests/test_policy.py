"""Dependency-free replay and contracts. No network or streaming account."""
from __future__ import annotations

import itertools
import json
import math
import subprocess
import sys
import unittest
from dataclasses import replace
from pathlib import Path

import sodeyomi as ai

ROOT = Path(__file__).resolve().parents[1]


class ReplayTests(unittest.TestCase):
    def test_critical_move_invariant(self):
        for safe, risky, flair, repeated in itertools.product(
            (0, 0.1, 0.2), (0.5, 0.95, 1), (0, 0.5, 1), (True, False)
        ):
            moves = [ai.Move(0.3, safe, 0, repeated), ai.Move(1, risky, 1)]
            for order in itertools.permutations(moves):
                d = ai.play(order, flair=flair, danger=True)
                self.assertEqual(order[d.index], moves[0])

    def test_regressions(self):
        negative = ai.Comment("朝ごはん何食べた？", recent=True, similarity=0.25)
        state = ai.State(topic="水泳", continuing=True, prefer_questions=True)
        self.assertEqual(ai.decide([negative], state).action, "wait")
        for n in range(2, 11):
            rows = [ai.Comment("初見です！", age=i+3) for i in range(n)]
            self.assertEqual(ai.decide(rows, ai.State(overloaded=True)).action, "reply")
        for text in ("優勝したらどうする", "音が割れてないよ", "眠れないほど楽しい", "音声は止まってないよ"):
            self.assertEqual(ai.delivery(text), ("", ""))
        s = ai.State(aliases=("リア",))
        self.assertNotEqual(ai.decide([ai.Comment("リアクション最高だね")], s).reason, "direct")
        self.assertEqual(ai.decide([ai.Comment("@リア様 質問です")], s).action, "reply")
        self.assertEqual(ai.tick(ai.State(fill=True), ai.Timing(since_reply=4, silence=4, dead_air=3)).action, "topic_talk")
        self.assertEqual(ai.tick(s, ai.Timing(), [ai.Comment("", paid=True)],
                                 [ai.ScreenEvent("scene_changed")]).action, "reply")

    def test_topic_recall(self):
        for word in ("からあげ", "ぶどう", "さかな", "AI"):
            self.assertEqual(ai.decide([ai.Comment(word+"のお話を聞きたい")],
                                       ai.State(topic=word, continuing=True)).reason, "topic")
        for topic, text in (("料理配信", "次の配信はいつ？"), ("たい焼き", "焼きそば食べた")):
            self.assertNotEqual(ai.decide([ai.Comment(text)], ai.State(topic=topic)).reason, "topic")
        for topic, related in (("自転車通学", "坂道でギアは何段にする？"), ("珈琲", "焙煎はどこでする？"),
                               ("天体観測", "流れ星が見えるかな？"), ("写真撮影", "レンズは何使う？")):
            for position in (0, 100, 299):
                rows = [ai.Comment(f"企画その{i}はいつ？", addressed=True) for i in range(299)]
                rows.insert(position, ai.Comment(related))
                self.assertEqual(ai.decide(rows, ai.State(topic=topic, prefer_questions=True)).index, position)

    def test_template_diversity(self):
        rows = [ai.Comment(f"新企画{i}はまだ？", addressed=True) for i in range(30)]
        rows.append(ai.Comment("その曲いいなあ"))
        ranked = ai.rank(rows, ai.State())
        self.assertEqual(ai.diverse(ranked, rows)[1].index, 30)
        self.assertEqual(ai.decide(rows, ai.State(related_terms=("その曲いいなあ",))).index, 30)

    def test_frame_precedence(self):
        s = ai.State(fill=True, active=8, spike=True)
        rows = [ai.Comment("ありがとう", paid=True)]
        for mic, poll, cue, event, damage in itertools.product((False, True), repeat=5):
            t = ai.Timing(mic=mic, poll_result=poll, urgent=cue, event=event, silence=30)
            screen = [ai.ScreenEvent("danger")] if damage else []
            d = ai.tick(s, t, rows, screen)
            expected = next(k for k, flag in [
                ("wait", mic), ("poll_result", poll), ("producer_cue", cue),
                ("stream_event", event), ("react", damage), ("reply", True)] if flag)
            self.assertEqual(d.action, expected)

    def test_time_boundaries(self):
        s = ai.State(fill=True)
        t = ai.Timing(silence=18, dead_air=18)
        pending = [ai.Comment("いつ来るの？")]
        self.assertEqual(ai.tick(s, replace(t, since_owner=19.99), pending).reason, "owner")
        self.assertEqual(ai.tick(s, replace(t, since_owner=20, since_reply=7.99), pending).reason, "interval")
        self.assertEqual(ai.tick(s, replace(t, since_reply=8), pending).action, "reply")
        self.assertEqual(ai.tick(s, replace(t, silence=17.99)).action, "wait")
        self.assertEqual(ai.tick(s, t).action, "topic_talk")
        self.assertEqual(ai.tick(s, replace(t, polling=True)).action, "wait")
        for hold in (ai.State(busy=True), ai.State(segment="brb"), ai.State(segment="standby")):
            self.assertEqual(ai.tick(hold, replace(t, urgent=True), pending).action, "wait")

    def test_source_indices_and_normalization(self):
        s = ai.State(aliases=("ミナ",))
        rows = [ai.Comment("＠ミナト 質問ですか？"), ai.Comment("＠ミナ、何してる？")]
        self.assertEqual(ai.decide(rows, s).index, 1)
        for age in (-0.01, 61, math.nan, math.inf):
            self.assertEqual(ai.decide([ai.Comment("支援", paid=True, age=age)]).action, "wait")
        self.assertEqual(ai.decide([ai.Comment("!request music"), ai.Comment("草")]).action, "wait")

    def test_support_choice_and_fairness(self):
        s = ai.State(prefer_questions=True)
        rows = [ai.Comment("好きな映画は？", recent=True, addressed=True),
                ai.Comment("最近のおすすめは？"), ai.Comment("赤", choice=True),
                ai.Comment("", paid=True), ai.Comment("頑張って", age=6, paid=True)]
        for length, target in [(5, 4), (4, 3), (3, 2), (2, 1)]:
            self.assertEqual(ai.decide(rows[:length], s).index, target)

    def test_live_topics(self):
        for text, topic in [("たこやき買ってきた", "たこやき"), ("電車で行こう", "電車の旅")]:
            s = ai.State(topic=topic, continuing=True)
            self.assertEqual(ai.decide([ai.Comment("お菓子食べた？"), ai.Comment(text)], s).index, 1)
        s = ai.State(topic="料理", continuing=True)
        choices = [ai.Comment("何色にするの？", similarity=0.4), ai.Comment("鍋は何使う？", similarity=0.76)]
        self.assertEqual(ai.decide(choices, s).index, 1)
        self.assertEqual(ai.decide(choices[:1], s).action, "wait")

    def test_uncertainty_never_calls_out(self):
        rows = [ai.Comment("今日も来たよ"), ai.Comment("こっちは晴れだよ")]
        self.assertEqual(ai.decide(rows).action, "review")
        self.assertEqual(ai.decide(rows, ai.State(overloaded=True)).action, "wait")

    def test_reaction_and_delivery(self):
        d = ai.screen_reaction([ai.ScreenEvent("scene_changed"), ai.ScreenEvent("score_increased"),
                                ai.ScreenEvent("hp_decreased", 1.1), ai.ScreenEvent("danger", 2.5)])
        self.assertEqual((d.index, d.emotion), (2, "surprised"))
        self.assertEqual(ai.screen_reaction([ai.ScreenEvent("big_change")]).action, "wait")
        self.assertEqual(ai.decide([ai.Comment("初見です！")]).motion, "wave")
        self.assertEqual(ai.delivery("初見ですか？"), ("", ""))
        self.assertEqual(ai.delivery("マイクが割れてる"), ("neutral", "tilt"))

    def test_diversity_over_time(self):
        history = ()
        for _ in range(30):
            s = ai.State(active=9, spike=True, memory=True, fill=True, previous=history)
            action = ai.filler(s).action
            self.assertNotIn(action, history[-2:])
            history += (action,)
        self.assertGreaterEqual(len(set(history)), 4)
        for n in range(12):
            self.assertIn(ai.filler(ai.State(previous=history[:n], fill=True)).action,
                          ("topic_talk", "bit_or_philosophy"))

    def test_constrained_moves(self):
        moves = [ai.Move(0.85, 0.1, 0.1), ai.Move(0.79, 0.3, 1.0)]
        self.assertEqual(ai.play(moves, flair=0).index, 0)
        self.assertEqual(ai.play(moves, flair=1).index, 1)
        self.assertEqual(ai.play(moves, flair=1, danger=True).index, 0)
        self.assertEqual(ai.play([moves[0]] * 2).action, "review")
        self.assertEqual(ai.play([]).action, "wait")
        self.assertEqual(ai.play([ai.Move(0.9, 0.8, 0), ai.Move(0.5, 0, 1)], flair=1).index, 0)
        for invalid in (True, -0.1, math.nan, 1.1, "1"):
            with self.assertRaises(ValueError):
                ai.Move(invalid, 0, 0)

    def test_jsonl_recovers_after_invalid_frames(self):
        payload = b'bad\n{"timing":{"mic":"false"}}\n' + (ROOT / "examples.jsonl").read_bytes()
        out = subprocess.run([sys.executable, "-m", "sodeyomi"], input=payload, capture_output=True, check=True)
        results = [json.loads(x) for x in out.stdout.splitlines()]
        self.assertEqual([r["action"] for r in results],
                         ["wait", "wait", "wait", "reply", "reply", "vibe_react", "react", "play"])
        self.assertNotIn(b"false", out.stdout)


if __name__ == "__main__":
    unittest.main()
