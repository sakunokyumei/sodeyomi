"""Regression checks for the 0.5.0 review."""
import json
import random
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import sodeyomi as sy
from sodeyomi.policy import normalize
from sodeyomi.replay import evaluate

C, S, T = sy.Comment, sy.State, sy.Timing


class Updates(unittest.TestCase):
    def test_reports(self):
        good = ("音が聞こえません", "音が出ない", "映像が映らない", "音声が直った、画面が真っ黒",
                "マイクが入っていません", "声が出てません")
        bad = ("マイクはミュートじゃないよ", "画面が固まってないよ", "マイクがミュート解除された",
               "音が止まったけど直った", "配信が止まったらどうする？", "no sound issues")
        for text in good + bad:
            rows = [C("支援", paid=True), C(text, age=12)]
            expected = text in good
            self.assertEqual(sy.tick(S(), T(since_reply=1), rows).reason == "technical", expected, text)
            self.assertEqual(sy.tick(S(), T(), rows, [sy.ScreenEvent("danger")]).reason == "technical", expected)
            self.assertEqual(sy.shortlist(rows + [C("草")]*30, S())[0], int(expected))
            self.assertEqual(sy.tick(S(), T(partner=True), rows).action, "wait")

    def test_outage(self):
        s = sy.Session()
        for now in (0, 3600):
            self.assertEqual(s.propose(now, S(connected=False), T()).action, "wait")
        self.assertEqual(s.propose(3660, S(fill=True, active=3), T(silence=5)).action, "crowd_question")
        self.assertIsNone(s.audience.prediction)
        self.assertEqual(sy.filler(S(fill=True, connected=False)).action, "wait")

    def test_move_thresholds(self):
        for delta in (-1e-6, 0, 1e-6):
            for danger, a, b in [(False, sy.Move(.8, 1, 0), sy.Move(.6-delta, 0, 1)),
                                 (True, sy.Move(0, .7, 0), sy.Move(1, .8+delta, 1))]:
                for moves in ([a,b], [b,a]):
                    self.assertEqual(moves[sy.play(moves, flair=1, danger=danger).index], a if delta > 0 else b)

    def test_invalid_commit(self):
        s = sy.Session()
        d = s.propose(0, S(), T(), [C("初見です")], viewers=[0])
        with self.assertRaises(ValueError):
            s.commit(sy.Decision("wait", ""), 100)
        with self.assertRaises(ValueError):
            s.propose(100, S(), T(), viewers=[0])
        s.commit(d, 1)
        self.assertEqual(s.propose(11, S(), T(), [C("好きな花は？"), C("好きな色は？")], viewers=[0,1]).index, 1)

    def test_votes(self):
        a = sy.Audience()
        a.performed(0, "topic_talk")
        for k in range(3):
            a.observe(1, k, "heart")
        self.assertTrue(a.bias(20))
        a.performed(21, "topic_talk")
        a.performed(22, "reply")
        self.assertEqual((a.completed, a.interrupted), (1,1))

    def test_session(self):
        s = sy.Session()
        text = "あ"*513+"ですか？"
        s.commit(s.propose(0, S(), T(), [C(text)]), 0)
        s.playback_ended(1, "どっち派？")
        self.assertEqual(s.propose(10, S(), T(), [C(text)]).action, "wait")
        s.commit(s.propose(11, S(), T(), [C("画面が真っ黒")]), 11)
        s.playback_ended(12)
        p = s.propose(13, S(), T(), [C("画面が真っ黒",age=2)], explain=True)
        self.assertEqual((p.threshold, p.decision.action), (4, "wait"))
        self.assertEqual(s.propose(14, S(), T(), [C("画面が真っ黒")]).action,"reply")
        self.assertEqual(s.propose(180, S(), T(), [C(text)]).action, "reply")

    def test_crowd(self):
        s = sy.Session()
        for t, rows, action in [(0, [C("草")]*3, "vibe_react"), (10,[C("今何時？")],"reply"),
                                (20,[C("ㅋㅋ")]*3,"vibe_react")]:
            d = s.propose(t,S(active=3),T(),rows)
            self.assertEqual(d.action,action)
            s.commit(d,t)
        for t in range(30,36):
            s.commit(s.propose(t,S(),T(urgent=True)),t)
        self.assertEqual(s.propose(50,S(),T(),explain=True).threshold,4)

    def test_language(self):
        self.assertFalse(sy.rank([C("リアトさんへ 質問ですか？")],S(aliases=["リア"])))
        for text, key in [("素敵な衣装ですね","segment"),("不合格しました","news"),("初めましてじゃないです","welcome")]:
            self.assertNotIn(key,sy.describe(S(segment="gaming"),T(),[C(text)]).contributions[0])
        self.assertEqual(sy.silence_limit(S(previous=["crowd_question"])),9)
        with self.assertRaises(ValueError):
            T(since_partner=float("nan"))
        for text in ("8","草","反応したら負けですか？"):
            for count in (1,32):
                for age in (35,36):
                    rows = [C(text,age=age,choice=True)]*count
                    self.assertEqual(bool(sy.shortlist(rows,S(aliases=["A"]))),age == 35)

    def test_independent_ranking(self):
        rng = random.Random(477)
        for n in (31,32,80):
            for _ in range(25):
                state = S(topic="猫", continuing=True, answered=["何時？"], callbacks=["料理"],
                          aliases=["リア"], topic_turns=6, personality="comic")
                rows = [C(rng.choice(["草","8","音が出ない","猫だよ","何時？","例の料理は？","ところで次は？",
                                      "@リア 質問","なんでやねん",f"第{i}回は？"]),
                          age=rng.choice([0,12,13,35,36,61]),choice=rng.random()<.3) for i in range(n)]
                ids, used = [], set()
                for row in sy.diverse(sy.rank(rows,state),rows):
                    key = normalize(rows[row.index].text)
                    if key not in used:
                        ids.append(row.index)
                        used.add(key)
                self.assertEqual(sy.shortlist(rows,state,limit=n),ids)
                build = sy.Preparer(state.aliases)
                fast = sy.shortlist_prepared([build(c) for c in rows], state,
                    ages=[c.age for c in rows], viewers=range(n), keys=[normalize(c.text) for c in rows],
                    recent=[False]*n, choices=[c.choice for c in rows], limit=n)
                self.assertEqual(fast,ids)
                self.assertEqual(sy.describe(state,T(),rows).decision,sy.tick(state,T(),rows))

    def test_line_limit(self):
        out = subprocess.check_output([sys.executable,"-m","sodeyomi"],input=b" "*530000+b'{}\n{}\n')
        self.assertEqual([json.loads(x)["reason"] for x in out.splitlines()],["invalid_input","empty"])

    def test_log(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/"input.jsonl"
            for packet,expected in [(None,0),({},"replly")]:
                path.write_text(json.dumps(dict(stream="s",packet=packet,expected=expected)))
                with self.assertRaisesRegex(ValueError,"line 1"):
                    evaluate(path)
            from training.slates import import_slates
            examples = [[C("音が出ない")],[C("他人",age=61)],[C("@X 何派？")],[C("草")]*3,
                        [C("期限",age=90),C("今日は\u2028何時？")]]
            from dataclasses import asdict
            path.write_text("\n".join(json.dumps(dict(stream="s",expected=1 if i==4 else 0,
                packet=dict(comments=list(map(asdict,rows)),state=dict(active=3),timing=dict(silence=1))))
                for i,rows in enumerate(examples)))
            out = Path(folder)/"out.txt"
            self.assertEqual(import_slates(path,out),1)
            self.assertEqual(json.loads(out.read_text(encoding="utf8"))[0],0)
            try:
                from training.train import preferences
            except ModuleNotFoundError as e:
                if e.name != "numpy":
                    raise
            else:
                self.assertEqual(len(preferences([out])[0]),1)

    def test_ci_failure(self):
        with tempfile.TemporaryDirectory() as folder:
            f = Path(folder)/"input.jsonl"
            for command, row in [
                (["-m","sodeyomi.replay",str(f),"--expect","1","0","0"],
                 dict(stream="s",packet=dict(comments=[dict(text="音が出ない")]),expected=None)),
                (["training/evaluate.py",str(f),"--expect","1"],
                 dict(state={},comments=[dict(text="音が出ない")],expected=None))]:
                f.write_text(json.dumps(row),encoding="utf8")
                result = subprocess.run([sys.executable,*command],capture_output=True)
                self.assertNotEqual(result.returncode,0)
                self.assertEqual(json.loads(result.stdout)["disagree"],1)

    def test_split(self):
        from training.slates import calibrate
        with tempfile.TemporaryDirectory() as folder:
            paths = [Path(folder)/name for name in ("validation","test","train")]
            for path, stream in zip(paths, ("A","B","A")):
                path.write_text(json.dumps(dict(stream=stream,packet={},expected=None)))
            with self.assertRaisesRegex(ValueError,"training stream"):
                calibrate(*paths)

    def test_overload(self):
        from sodeyomi.server import LocalServer, Handler
        from http.client import HTTPConnection
        from threading import Thread
        with LocalServer(("127.0.0.1",0),Handler) as server:
            worker = Thread(target=server.serve_forever, args=(.01,))
            worker.start()
            try:
                for _ in range(8):
                    self.assertTrue(server.slots.acquire(blocking=False))
                for status in (503,200):
                    conn = HTTPConnection("127.0.0.1",server.server_port,timeout=3)
                    try:
                        conn.request("GET","/")
                        self.assertEqual(conn.getresponse().status,status)
                    finally:
                        conn.close()
                    server.slots.release()
            finally:
                server.shutdown()
                worker.join()

    def test_overload_reads_request_before_reply(self):
        from unittest.mock import Mock
        from sodeyomi.server import LocalServer, Handler
        request = Mock()
        request.recv.side_effect = [b"GET / HTTP/1.0\r\n\r\n", b""]
        with LocalServer(("127.0.0.1", 0), Handler) as server:
            for _ in range(8):
                self.assertTrue(server.slots.acquire(blocking=False))
            server.process_request(request, ("127.0.0.1", 1))
        traffic = [name for name, _, _ in request.method_calls if name in ("recv", "sendall")]
        self.assertEqual(traffic[:2], ["recv", "sendall"])
        request.sendall.assert_called_once_with(b"HTTP/1.0 503 Busy\r\nContent-Length: 0\r\n\r\n")
