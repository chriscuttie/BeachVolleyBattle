"""Court-Liste: weniger Courts als Partien -> Partien teilen sich zufällig einen Court."""

import io
import json
import sys
import tempfile
import unittest
from collections import Counter
from pathlib import Path

from beachturnier import load
from beachturnier.cli import Shell
from beachturnier.textformat import TextFormatError, dumps, loads
from beachturnier.tournament import Tournament, TournamentError

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "web"))
import bridge  # noqa: E402


def tournament(players=12, courts=("Court A", "Court B"), seed=1):
    t = Tournament()
    t.rng.seed(seed)
    for i in range(players):
        t.add_player(f"P{i}")
    t.set_courts(courts)
    return t


def teams(t):
    ids = [p.id for p in t.active_players()]
    return [ids[i:i + 2] for i in range(0, len(ids), 2)]


class CourtTest(unittest.TestCase):
    def test_fewer_courts_than_matches_share_courts_evenly(self):
        for seed in range(20):
            t = tournament(players=12, seed=seed)  # 6 Teams -> 3 Partien auf 2 Courts
            rnd = t.start_round(teams(t))
            load = Counter(m.court_name for m in rnd.matches)
            self.assertEqual(sorted(load.values()), [1, 2], seed)
            self.assertTrue(set(load) <= {"Court A", "Court B"})
            # die ersten zwei Partien laufen gleichzeitig (verschiedene Courts)
            self.assertNotEqual(rnd.matches[0].court_name, rnd.matches[1].court_name)

    def test_assignment_is_random(self):
        firsts = {tournament(seed=s).start_round(teams(tournament(seed=s))).matches[0].court_name
                  for s in range(30)}
        self.assertEqual(firsts, {"Court A", "Court B"})

    def test_enough_courts_in_list_order(self):
        t = tournament(players=8, courts=["Nord", "Süd", "Mitte"])
        rnd = t.start_round(teams(t))
        self.assertEqual([m.court_name for m in rnd.matches], ["Nord", "Süd"])

    def test_without_list_every_match_has_own_court(self):
        t = tournament(courts=[])
        rnd = t.start_round(teams(t))
        self.assertEqual([m.court_name for m in rnd.matches], [None, None, None])
        self.assertIn("court 3:", dumps(t))

    def test_court_turns(self):
        t = tournament(players=16, courts=["A", "B"])  # 4 Partien auf 2 Courts
        rnd = t.start_round(teams(t))
        turns = t.court_turns(rnd)
        self.assertEqual(sorted(turns.values()), [(1, 2), (1, 2), (2, 2), (2, 2)])

    def test_textformat_roundtrip(self):
        t = tournament()
        t.start_round(teams(t))
        text = dumps(t)
        self.assertIn("courts: Court A, Court B", text)
        self.assertRegex(text, r"spiel 3 \(Court [AB]\):")
        t2 = loads(text)
        self.assertEqual(dumps(t2), text)
        self.assertEqual([m.court_name for m in t2.rounds[0].matches],
                         [m.court_name for m in t.rounds[0].matches])

    def test_old_files_still_readable(self):
        t = loads("spieler:\n A, B, C, D\nrunde 1:\n court 1: A / B vs C / D 21:18 21:15\n")
        self.assertEqual(t.courts, [])
        self.assertIsNone(t.rounds[0].matches[0].court_name)

    def test_hand_edited_file(self):
        text = ("courts: Hauptfeld, Nebenfeld\nspieler:\n A, B, C, D, E, F, G, H\nrunde 1:\n"
                " spiel 1 (hauptfeld): A / B vs C / D -\n spiel 2 (Altes Feld): E / F vs G / H -\n")
        t = loads(text)
        self.assertEqual([m.court_name for m in t.rounds[0].matches], ["Hauptfeld", "Altes Feld"])
        with self.assertRaises(TextFormatError):
            loads("courts: A, a\n")
        with self.assertRaises(TextFormatError):
            loads(text.replace("spiel 2", "spiel 1"))

    def test_bad_court_names(self):
        t = Tournament()
        for bad in (["A", "a"], ["A (1)"], ["A:B"]):
            with self.assertRaises(TournamentError):
                t.set_courts(bad)
        t.set_courts([" Court  1 ", "", "Court 2"])
        self.assertEqual(t.courts, ["Court 1", "Court 2"])

    def test_set_courts_reassigns_only_removed_courts(self):
        t = tournament(players=12, courts=["A", "B", "C"])
        rnd = t.start_round(teams(t))
        self.assertEqual([m.court_name for m in rnd.matches], ["A", "B", "C"])
        t.set_courts(["A", "B"])
        self.assertEqual([m.court_name for m in rnd.matches][:2], ["A", "B"])
        self.assertIn(rnd.matches[2].court_name, ("A", "B"))
        t.set_courts([])
        self.assertEqual([m.court_name for m in rnd.matches], [None, None, None])

    def test_swap_keeps_courts(self):
        t = tournament()
        rnd = t.start_round(teams(t))
        before = [m.court_name for m in rnd.matches]
        rnd = t.swap_teams("R1-C1", "a", "R1-C2", "b")
        self.assertEqual([m.court_name for m in rnd.matches], before)

    def test_set_match_court(self):
        t = tournament()
        t.start_round(teams(t))
        self.assertEqual(t.set_match_court("R1-C1", "court b").court_name, "Court B")
        with self.assertRaises(TournamentError):
            t.set_match_court("R1-C1", "Court X")


class CourtBridgeTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        bridge.PATH = Path(self.dir.name) / "turnier.txt"
        bridge.start(None)

    def tearDown(self):
        self.dir.cleanup()

    def api(self, action, **kwargs):
        return json.loads(bridge.api(action, json.dumps(kwargs)))

    def test_state_contains_courts(self):
        self.api("add_players", names=list("ABCDEFGHIJKL"))
        self.assertTrue(self.api("set_courts", names=["Court 1", "Court 2"])["ok"])
        self.api("start_round", teams=[[f"p{i}", f"p{i + 1}"] for i in range(1, 13, 2)])
        s = json.loads(bridge.state())
        self.assertEqual(s["courts"], ["Court 1", "Court 2"])
        ms = s["rounds"][0]["matches"]
        self.assertEqual(sorted(m["court_turns"] for m in ms), [1, 2, 2])
        self.assertTrue(self.api("set_match_court", match_id="R1-C1", court_name="Court 2")["ok"])
        self.assertFalse(self.api("set_courts", names=["X", "x"])["ok"])

    def test_without_courts_label_is_old_court_number(self):
        self.api("add_players", names=list("ABCD"))
        self.api("start_round", teams=[["p1", "p2"], ["p3", "p4"]])
        m = json.loads(bridge.state())["rounds"][0]["matches"][0]
        self.assertEqual((m["court_name"], m["court_turn"], m["court_turns"]), ("Court 1", 1, 1))


class CourtCliTest(unittest.TestCase):
    def test_commands(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "turnier.txt"
            out = io.StringIO()
            shell = Shell(path, stdout=out, ask=lambda q: "j")
            shell.preloop()
            for line in ("spieler A, B, C, D, E, F, G, H, I, J, K, L", "courts Nord, Süd",
                         "runde A+B C+D E+F G+H I+J K+L", "court 1 Süd"):
                shell.onecmd(line)
            t = load(path)
            self.assertEqual(t.courts, ["Nord", "Süd"])
            self.assertEqual(t.rounds[0].matches[0].court_name, "Süd")
            self.assertRegex(out.getvalue(), r"Spiel 3 \((Nord|Süd)\):")
            self.assertIn("R1-C1 spielt auf Süd.", out.getvalue())
            shell.onecmd("courts -")
            self.assertEqual(load(path).courts, [])


if __name__ == "__main__":
    unittest.main()
