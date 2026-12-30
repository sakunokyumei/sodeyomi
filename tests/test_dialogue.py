import unittest
from dataclasses import replace

from sodeyomi import Comment, Preparer, Profile, ScreenEvent, Session, State, Timing, describe, shortlist_prepared, tick
from sodeyomi.__main__ import dispatch


class DialogueTests(unittest.TestCase):
    def setUp(self):
        self.state = State(topic="繕い物", continuing=True, contextual=True,
                           utterances=("いま留め具を取り付けているよ。",))

    def test_addressed_to_other_keeps_input_indices_and_priority(self):
        comments = [Comment("留め具はどこで買った？", addressee="other", similarity=1),
                    Comment("留め具を何で固定するの", addressee="self", turn_similarity=0.9)]
        plan = describe(self.state, Timing(), comments)
        self.assertEqual((plan.decision.action, plan.decision.index), ("reply", 1))
        self.assertEqual(plan.excluded, {0: "other_addressee"})
        self.assertEqual(plan.decision, tick(self.state, Timing(), comments))
        self.assertAlmostEqual(sum(plan.contributions[1].values()), plan.candidates[0].score, places=5)
        self.assertIsNone(plan.confidence)
        self.assertEqual(plan.samples, 0)
        priority = [replace(comments[0], paid=True), comments[1]]
        self.assertEqual(tick(self.state, Timing(), priority).index, 0)
        preview = describe(self.state, Timing(playing=True), comments)
        self.assertEqual((preview.decision.action, preview.preview), ("wait", 1))

    def test_unresolved_reference_does_not_switch_to_filler(self):
        state = replace(self.state, utterances=(), fill=True, active=4)
        posts = [Comment("そっちは何個で足りる？", turn_similarity=1.0)]
        plan = describe(state, Timing(silence=18), posts)
        self.assertEqual((plan.decision.action, plan.decision.index), ("review", None))
        self.assertIn("grounding", plan.contributions[0])
        self.assertNotIn("turn_similarity", plan.contributions[0])
        self.assertEqual(tick(replace(state, quality="fast"), Timing(silence=18), posts).action, "wait")

    def test_report_screen_and_host_gates(self):
        posts = [Comment("声が聞こえません", age=12, addressee="other"),
                 Comment("留め具を何で固定するの", addressee="self", turn_similarity=1.0)]
        screen = [ScreenEvent("flash", 0.1), ScreenEvent("danger", 0.1)]
        self.assertEqual(tick(self.state, Timing(since_reply=1), posts, screen).reason, "technical")
        cases = ((Timing(playing=True), "playing"), (Timing(generating=True), "generating"),
                 (Timing(mic=True, urgent=True), "owner"), (Timing(since_partner=1), "partner"),
                 (Timing(poll_result=True), "poll_closed"), (Timing(urgent=True), "urgent"),
                 (Timing(event=True), "queued"))
        for timing, reason in cases:
            with self.subTest(reason=reason):
                self.assertEqual(tick(self.state, timing, posts, screen).reason, reason)
        self.assertEqual(tick(replace(self.state, connected=False), Timing(), posts, screen).reason, "disconnected")
        self.assertEqual(tick(self.state, Timing(), (), screen[:1]).action, "wait")
        self.assertEqual(tick(self.state, Timing(), (), [replace(screen[0], danger=True)]).index, 0)
        self.assertEqual(tick(replace(self.state, contextual=False), Timing(), (), screen[:1]).action, "react")

    def test_session_counts_distinct_viewers_and_keeps_preview_consistent(self):
        session = Session(Profile(contextual=True))
        comments = [Comment("草"), Comment("ww"), Comment("笑"), Comment("笑", addressee="other")]
        state = State(active=4)
        repeated = session.propose(0, state, Timing(), comments, viewers=[0, 0, 1, 2], explain=True)
        self.assertEqual((repeated.decision.action, repeated.group), ("wait", ()))
        anonymous = session.propose(1, state, Timing(), comments, viewers=[0, None, 1, 2], explain=True)
        self.assertEqual((anonymous.decision.action, anonymous.group), ("wait", ()))
        plan = session.propose(2, state, Timing(), comments, viewers=[0, 1, 2, 3], explain=True)
        self.assertEqual((plan.decision.action, plan.group), ("vibe_react", (0, 1, 2)))
        session.commit(plan.decision, 2)
        self.assertEqual(session.propose(3, state, Timing(), comments, viewers=[0, 1, 2, 3]).reason, "interval")

    def test_session_uses_played_turn_only_on_the_same_topic(self):
        session = Session(Profile(contextual=True))
        state = replace(self.state, contextual=False, utterances=())
        initial = session.propose(0, state, Timing(), [Comment("準備できた？", paid=True)])
        session.commit(initial, 0)
        session.playback_ended(2, "留め具は道具箱に入れたよ。")
        comments = [Comment("留め具はどこにあった？", addressee="self", turn_similarity=0.9)]
        plan = session.propose(9, state, Timing(), comments, explain=True)
        self.assertEqual((plan.decision.action, plan.decision.index), ("reply", 0))
        self.assertIn("turn_similarity", plan.contributions[0])
        moved = session.propose(10, replace(state, topic="収納棚"), Timing(), comments, explain=True)
        self.assertNotIn("turn_similarity", moved.contributions[0])
        with self.assertRaises(ValueError):
            session.commit(plan.decision, 10)

    def test_prepared_cache_preserves_host_addressee(self):
        build = Preparer()
        post = Comment("留め具は14個なの？", addressee="other")
        posts = [build(post), build(replace(post, text="留め具は15個なの？", addressee="self"))]
        indices = shortlist_prepared(posts, self.state, ages=[0, 0], viewers=[0, 1],
                                     keys=["one", "two"], recent=[False, False], choices=[False, False])
        self.assertEqual(indices, [1])

    def test_json_input_validation(self):
        for fields in ({"addressee": "unknown"}, {"turn_similarity": 1.1}, {"turn_similarity": True},
                       {"turn_similarity": float("nan")}):
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                dispatch({"comments": [{"text": "はい", **fields}]})
        with self.assertRaises(TypeError):
            dispatch({"profile": {"contextual": "true"}})


if __name__ == "__main__":
    unittest.main()
