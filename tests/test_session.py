import unittest

from sodeyomi import Comment, Profile, Session, State, Timing, decide, shortlist
from sodeyomi.__main__ import dispatch


class SessionTests(unittest.TestCase):
    def setUp(self):
        self.s = Session()
        self.state = State(fill=True)
        self.t = Timing(silence=90, dead_air=18)

    def test_cancel(self):
        a = self.s.propose(0, self.state, self.t)
        self.assertEqual(a.action, "topic_talk")
        self.assertEqual(self.s.propose(1, self.state, Timing(mic=True)).action, "wait")
        with self.assertRaises(ValueError):
            self.s.commit(a, 1)
        self.assertEqual(self.s.propose(20, self.state, self.t).reason, "owner")
        self.assertEqual(self.s.propose(21, self.state, self.t), a)

    def test_history(self):
        a = self.s.propose(0, self.state, self.t)
        self.s.commit(a, 1)
        with self.assertRaises(ValueError):
            self.s.commit(a, 1)
        self.assertEqual(self.s.propose(3, self.state, self.t).reason, "interval")
        self.assertEqual(self.s.propose(12, self.state, self.t).action, "wait")
        self.assertNotEqual(self.s.propose(22, self.state, self.t).action, a.action)
        with self.assertRaises(ValueError):
            self.s.propose(1, self.state, self.t)

    def test_preference(self):
        for _ in range(12):
            self.s.rate("bit_or_philosophy", True)
        self.assertEqual(self.s.propose(0, self.state, self.t).action, "bit_or_philosophy")
        self.assertEqual(self.s.propose(1, State(fill=True, busy=True), self.t).action, "wait")
        self.assertEqual(Session().propose(1, self.state, self.t).action, "topic_talk")

    def test_profile(self):
        packet = {"profile":{"playful":True}, "state":{"fill":True}, "timing":{"silence":90}}
        self.assertEqual(dispatch(packet), Session(Profile(playful=True)).propose(0,self.state,self.t))
        self.assertEqual(dispatch(packet).action, "bit_or_philosophy")

    def test_viewers(self):
        comments = [Comment("好きな色は？"), Comment("好きな花は？")]
        a = self.s.propose(0, State(), self.t, comments[:1], viewers=["a"])
        self.s.commit(a, 0)
        self.assertEqual(self.s.propose(20, State(), self.t, comments, viewers=["a","b"]).index, 1)
        self.s.reset()
        self.assertEqual(self.s.propose(0, State(), self.t, comments[:1], viewers=["a"]), a)

    def test_shortlist(self):
        rows = [Comment("好きな色は？"), Comment("好きな花は？"), Comment("初見です")]
        self.assertEqual(len(shortlist(rows, State(), viewers=["a","a","b"])), 2)
        self.assertEqual(shortlist(rows, State(), keys=["x","x","y"], seen=["x"]), [2])
        with self.assertRaises(ValueError):
            shortlist(rows, State(), viewers=[1])

    def test_continuity_under_permutation(self):
        # Vary input order and check the exceptions to topicality.
        for topic in ("陶芸", "宇宙船", "登山", "映画祭", "鉄道模型"):
            state = State(topic=topic, continuing=True, prefer_questions=True)
            related = Comment(topic + "の体験会に参加したよ")
            other = Comment("何時に起きたの？", addressed=True)
            for competitor, expected in [(other, related), (Comment("音声が途切れてる"), None),
                                         (Comment("応援してる", paid=True), None)]:
                for rows in ([competitor, related], [related, competitor]):
                    d = decide(rows, state)
                    self.assertEqual(d.action, "reply")
                    self.assertIs(rows[d.index], expected or competitor)

    def test_invalid(self):
        for packet in [{"timing":{"owner_gap":-1}}, {"profile":{"aliases":"x"}},
                       {"comments":[{"text":"x","similarity":2}]}]:
            with self.assertRaises((TypeError, ValueError)):
                dispatch(packet)
