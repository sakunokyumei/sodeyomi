import random
import unittest

from sodeyomi import Comment, Preparer, State, prepare, shortlist, shortlist_prepared


class PreparedTests(unittest.TestCase):
    def test_numeric(self):
        build = Preparer(("リア",), limit=3)
        for text in (
            "草888",
            "草999",
            "88",
            "88回目",
            "１２回目",
            "abc123",
            "@リア 1",
            "何時？",
            "初見です（メンシ3年目）",
            "123円",
            "11/22",
            "11/11",
            "0.01",
        ):
            c = Comment(text)
            self.assertEqual(build(c), prepare(c, build.aliases))
        self.assertLessEqual(len(build._cache), 3)
        build.clear()
        self.assertFalse(build._cache)

    def test_equivalence(self):
        rng = random.Random(477)
        build = Preparer(("リア",))
        messages = (
            "こんばんは",
            "こんにちは",
            "リア、好きな色は？",
            "初見です",
            "草888",
            "@リア ようこそ",
            "画面止まった",
            "@ほかの人 こんばんは",
            "歌枠楽しみ",
            "敵だ！",
            "!skip",
            "おはよう",
            "第10回の予定は？",
            "第12回の予定は？",
            "リア、猫は好き？",
            "眠れない",
        )
        for _ in range(500):
            s = State(
                topic=rng.choice(["猫", "10", "ゲーム", ""]),
                aliases=build.aliases,
                segment=rng.choice(["gaming", "karaoke", "just_chatting"]),
                continuing=rng.random() < 0.5,
                prefer_questions=rng.random() < 0.5,
            )
            cs = [
                Comment(
                    rng.choice(messages),
                    age=rng.choice([0, 1, 25, 26, 35, 36, 61]),
                    choice=rng.random() < 0.2,
                    paid=rng.random() < 0.05,
                    member=rng.random() < 0.2,
                    recent=rng.random() < 0.2,
                    addressed=rng.random() < 0.2,
                )
                for _ in range(20)
            ]
            kw = {
                "viewers": [rng.randrange(8) for c in cs],
                "keys": [c.text for c in cs],
                "seen": {"初見です"},
            }
            fast = shortlist_prepared(
                [build(c) for c in cs],
                s,
                ages=[c.age for c in cs],
                recent=[c.recent for c in cs],
                choices=[c.choice for c in cs],
                **kw,
            )
            self.assertEqual(fast, shortlist(cs, s, **kw))

    def test_invalid(self):
        with self.assertRaises(ValueError):
            shortlist_prepared(
                [], State(), ages=[0], recent=[], choices=[], keys=[], viewers=[]
            )
