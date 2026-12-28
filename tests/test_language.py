import unittest

from sodeyomi import Audience, Comment, State, decide, delivery, filler, rank


class LanguageTests(unittest.TestCase):
    def test_audio(self):
        for text in ("声が二重になってる", "右耳からしか聞こえない", "音が片方しか出てない",
                     "マイクが反響してる", "ハウリングしてます"):
            self.assertEqual(decide([Comment("おすすめの服は？"), Comment(text)]).index, 1)
        for text in ("ハウリングしてないです", "音声が反響していない", "ハウリングが直った"):
            self.assertNotEqual(delivery(text)[1], "tilt")

    def test_recovered_and_new(self):
        self.assertEqual(delivery("映像は直ったけど音声が途切れてるよ")[1], "tilt")
        self.assertNotEqual(delivery("声が二重になっていないよ")[1], "tilt")

    def test_welcome(self):
        self.assertEqual(delivery("初見です！")[1], "wave")
        for text in ("初見詐欺だよ", "初見です（常連）", "初見です！古参より"):
            self.assertNotEqual(delivery(text)[1], "wave")

    def test_volume_changes_only_eligible_questions(self):
        low, high = Audience(), Audience()
        low.bias(0)
        high.bias(0)
        for i in range(60):
            for _ in range(15):
                high.observe((i+1)*60, None)
        quiet = low.bias(3660)
        busy = high.bias(3660)
        self.assertEqual(filler(State(active=2, fill=True), bias=quiet).action, "topic_talk")
        self.assertEqual(filler(State(active=2, fill=True, playful=True), bias=busy).action, "crowd_question")
        self.assertNotEqual(filler(State(active=0, fill=True), bias=busy).action, "crowd_question")

    def test_learning_can_change_eligible_choice(self):
        a = Audience()
        state = State(fill=True, active=3, playful=True)
        self.assertEqual(filler(state).action, "bit_or_philosophy")
        for i in range(10):
            a.performed(25*i, "crowd_question")
            for k in ("a","b","c"):
                a.observe(25*i+5,k,"heart")
        self.assertEqual(filler(state, bias=a.bias(250)).action, "crowd_question")

    def test_context(self):
        self.assertEqual(delivery("夜に眠れない時どうすれば良い？")[1], "nod")
        self.assertNotEqual(delivery("昨日疲れた？")[1], "nod")
        state = State(segment="karaoke")
        self.assertNotEqual(rank([Comment("ワサビ味のせんべい")], state)[0].reason, "segment")
        self.assertEqual(rank([Comment("次のサビも楽しみ")], state)[0].reason, "segment")
