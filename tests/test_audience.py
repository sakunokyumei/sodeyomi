import unittest

from sodeyomi import Audience, State, filler, forecast


class AudienceTests(unittest.TestCase):
    def test_parity(self):
        self.assertAlmostEqual(forecast(range(60)), 49.525367736816406, delta=.0001)
        for invalid in [[1]*59, [-1]*60, [True]*60]:
            with self.assertRaises(ValueError):
                forecast(invalid)

    def test_no_leak(self):
        a = Audience()
        a.bias(0)
        for m in range(60):
            for _ in range(m):
                a.observe(60*(m+1), None)
        self.assertIsNone(a.prediction)
        a.observe(3660, None)
        self.assertEqual(a.prediction, forecast(range(60)))
        self.assertGreater(a.bias(3661)["crowd_question"],0)
        a.bias(8000)
        self.assertEqual(a.prediction, forecast([0]*60))

    def test_reaction(self):
        a = Audience()
        a.performed(0, "topic_talk")
        for _ in range(200):
            a.observe(1, "x", "heart")
        self.assertFalse(a.bias(21))
        a.performed(30, "topic_talk")
        for v in ("x","y","z"):
            a.observe(32, v, "confused")
        self.assertLess(a.bias(50)["topic_talk"],0)
        self.assertFalse(Audience().bias(50))
        self.assertEqual(filler(State(fill=True,busy=True),bias=a.bias(51)).action,"wait")

    def test_cancel_and_expiry(self):
        a = Audience()
        a.performed(0, "stream_lore")
        for v in ("x","y","z"):
            a.observe(1,v,"heart")
        a.cancel()
        self.assertFalse(a.bias(22))
        a.performed(30,"stream_lore")
        for v in ("x","y","z"):
            a.observe(32,v,"heart",timestamp=29)
            a.observe(50,v,"heart")
        self.assertFalse(a.bias(60))
