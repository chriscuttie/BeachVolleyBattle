"""Zwischenstand einer laufenden Partie ("21:18 läuft")."""

import json
import sys
import tempfile
import unittest
from pathlib import Path

from beachturnier import ScoringError, TextFormatError, Tournament, dumps, loads

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "web"))
import bridge  # noqa: E402


def setup():
    t = Tournament()
    p = [t.add_player(n).id for n in ["A", "B", "C", "D"]]
    rnd = t.start_round([(p[0], p[1]), (p[2], p[3])])
    return t, rnd.matches[0]


class LiveScoreTest(unittest.TestCase):
    def test_live_score_does_not_count(self):
        t, m = setup()
        t.record_result(m.id, "21:18 läuft")
        self.assertEqual(m.live, [(21, 18)])
        self.assertIsNone(m.result)
        self.assertFalse(t.current_round.finished)
        self.assertTrue(all(s.points == 0 for s in t.standings()))
        t.record_result(m.id, "21:18 18:21 läuft")
        self.assertEqual(m.live, [(21, 18), (18, 21)])

    def test_final_result_replaces_live(self):
        t, m = setup()
        t.record_result(m.id, "21:18 läuft")
        t.record_result(m.id, "21:18 21:15")
        self.assertIsNone(m.live)
        self.assertEqual((m.result.sets_a, m.result.sets_b), (2, 0))
        self.assertTrue(t.current_round.finished)

    def test_clear(self):
        t, m = setup()
        t.record_result(m.id, "21:18 läuft")
        t.clear_result(m.id)
        self.assertIsNone(m.live)
        t.record_result(m.id, "läuft")  # leerer Zwischenstand
        self.assertIsNone(m.live)

    def test_live_sets_are_validated(self):
        t, m = setup()
        for bad, msg in [("21:20 läuft", "2 Punkte Abstand"), ("21:18 21:15 läuft", "entschieden"), ("abc läuft", "Format")]:
            with self.subTest(bad=bad), self.assertRaises(ScoringError) as cm:
                t.record_result(m.id, bad)
            self.assertIn(msg, str(cm.exception))

    def test_textformat_roundtrip(self):
        t, m = setup()
        t.record_result(m.id, "21:18 läuft")
        text = dumps(t)
        self.assertIn("21:18 läuft", text)
        t2 = loads(text)
        self.assertEqual(t2.rounds[0].matches[0].live, [(21, 18)])
        self.assertEqual(dumps(t2), text)

    def test_textformat_errors(self):
        base = "spieler:\nA\nB\nC\nD\nrunde 1:\n"
        with self.assertRaises(TextFormatError) as cm:
            loads(base + "court 1: A / B vs C / D 21:20 läuft\n")
        self.assertIn("Zeile 7", str(cm.exception))
        t = loads(base + "court 1: A / B vs C / D 18:21 LÄUFT\n")
        self.assertEqual(t.rounds[0].matches[0].live, [(18, 21)])

    def test_swap_keeps_live_when_matchup_unchanged(self):
        t, m = setup()
        t.record_result(m.id, "21:18 läuft")
        t.swap_teams(m.id, "a", m.id, "b")
        self.assertEqual(t.current_round.matches[0].live, [(18, 21)])

    def test_bridge(self):
        with tempfile.TemporaryDirectory() as d:
            bridge.PATH = Path(d) / "turnier.txt"
            bridge.start(None)
            api = lambda name, **kw: json.loads(bridge.api(name, json.dumps(kw)))
            api("add_players", names=["A", "B", "C", "D"])
            api("start_round", teams=[["p1", "p2"], ["p3", "p4"]])
            res = api("record_result", match_id="R1-C1", result="21:18 läuft")
            self.assertEqual(res["message"], "Zwischenstand gespeichert")
            m = json.loads(bridge.state())["rounds"][0]["matches"][0]
            self.assertEqual((m["live"], m["result"]), ([[21, 18]], None))


if __name__ == "__main__":
    unittest.main()
