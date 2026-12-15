"""Feld-Modus: keine Runden, jeder frei gewordene Court bekommt sofort das nächste Spiel."""

import io
import json
import random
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

NAMES = "Anna Ben Carla David Eva Felix Gina Hugo Ida Jan Kim Leo Mia Nico Olga Paul".split()
WIN, LOSS = "21:15 21:18", "15:21 18:21"


def tournament(players=16, courts=("Court A", "Court B"), seed=1):
    t = Tournament()
    t.rng.seed(seed)
    for i, name in enumerate(NAMES[:players]):
        p = t.add_player(name)
        t.set_gender(p.id, "w" if i % 2 == 0 else "m")
    t.set_mode("feld")
    t.set_courts(courts)
    return t


def simulate(t, seed=0, minutes=180, skill=None, mode="similar"):
    """Spiele mit Spieldauer 12–22 min durchspielen; Resultat nach Spielstärke."""
    rng = random.Random(seed)
    skill = skill or {pid: rng.gauss(0, 1) for pid in t.players}
    t.start_games(mode)
    ends = {m.court_name: rng.uniform(12, 22) for m in t.open_games()}
    while ends:
        court = min(ends, key=ends.get)
        now = ends.pop(court)
        if now > minutes:
            t.set_closed(True)
        m = next(g for g in t.open_games() if g.court_name == court)
        diff = sum(skill[p] for p in m.team_a) - sum(skill[p] for p in m.team_b) + rng.gauss(0, 1)
        t.record_result(m.id, WIN if diff > 0 else LOSS)
        if not t.closed and len(t.waiting_players()) >= 4:
            t.next_game(court, mode)
            ends[court] = now + rng.uniform(12, 22)
    return t


class FeldTest(unittest.TestCase):
    def test_start_fills_all_courts(self):
        t = tournament()
        games = t.start_games()
        self.assertEqual([g.court_name for g in games], ["Court A", "Court B"])
        players = [p for g in games for p in g.team_a + g.team_b]
        self.assertEqual(len(set(players)), 8)
        self.assertEqual(len(t.waiting_players()), 8)
        self.assertEqual(t.free_courts(), [])

    def test_result_frees_court_then_next_game(self):
        t = tournament()
        a, _ = t.start_games()
        t.record_result(a.id, WIN)
        self.assertEqual(len(t.games), 2)  # kein automatisches Spiel: erst Vorschlag, dann Start
        self.assertEqual(t.free_courts(), ["Court A"])
        new = t.next_game("Court A")
        self.assertEqual((new.id, new.court_name), ("S3", "Court A"))
        # wer gewartet hat, kommt zuerst dran
        self.assertFalse(set(new.team_a + new.team_b) & set(a.team_a + a.team_b))

    def test_live_score_keeps_court_busy(self):
        t = tournament()
        a, _ = t.start_games()
        t.record_result(a.id, "21:18 läuft")
        self.assertEqual(t.free_courts(), [])

    def test_suggest_does_not_change_anything(self):
        t = tournament()
        a, b = t.start_games()
        t.record_result(a.id, WIN)
        team_a, team_b = t.suggest_game()
        self.assertEqual(len(t.games), 2)
        waiting = {p.id for p in t.waiting_players()}
        self.assertTrue(set(team_a + team_b) <= waiting)
        # zweiter Vorschlag ohne die Spieler des ersten
        t.record_result(b.id, LOSS)
        second = t.suggest_game("random", exclude=team_a + team_b)
        self.assertFalse(set(second[0] + second[1]) & set(team_a + team_b))

    def test_random_mode_ignores_strength_but_stays_fair(self):
        for seed in range(5):
            t = simulate(tournament(seed=seed), seed=seed, mode="random")
            counts = t.games_played().values()
            self.assertLessEqual(max(counts) - min(counts), 1, seed)
            self.assertEqual(sum(t.players[a].gender != t.players[b].gender
                                 for g in t.games for a, b in (g.team_a, g.team_b)), 2 * len(t.games))
        with self.assertRaises(TournamentError):
            t.suggest_game("balanced")

    def test_start_game_with_own_teams(self):
        t = tournament()
        a, b = t.start_games()
        t.record_result(a.id, WIN)
        free = [p.id for p in t.waiting_players()]
        g = t.start_game("Court A", free[:2], free[2:4])
        self.assertEqual((g.court_name, g.team_a, g.team_b), ("Court A", tuple(free[:2]), tuple(free[2:4])))
        with self.assertRaises(TournamentError):  # Court besetzt
            t.start_game("Court A", free[4:6], free[6:8])
        t.record_result(g.id, WIN)
        with self.assertRaises(TournamentError):  # spielt gerade auf Court B
            t.start_game("Court A", b.team_a, free[4:6])
        with self.assertRaises(TournamentError):  # doppelt
            t.start_game("Court A", [free[4], free[4]], free[5:7])
        t.set_active(free[4], False)
        with self.assertRaises(TournamentError):  # abwesend
            t.start_game("Court A", free[4:6], free[6:8])

    def test_fair_game_counts(self):
        for seed in range(10):
            t = simulate(tournament(seed=seed), seed=seed)
            counts = t.games_played().values()
            self.assertLessEqual(max(counts) - min(counts), 1, seed)
            self.assertGreater(len(t.games), 15)

    def test_swiss_effect_and_mixed(self):
        t = simulate(tournament(), seed=3)
        teams = [team for g in t.games for team in (g.team_a, g.team_b)]
        mixed = sum(t.players[a].gender != t.players[b].gender for a, b in teams)
        self.assertEqual(mixed, len(teams))
        partners = Counter(frozenset(team) for team in teams)
        self.assertLessEqual(sum(v - 1 for v in partners.values()), 3)

    def test_players_leaving_and_joining(self):
        t = tournament(players=16)
        t.start_games()
        for _ in range(6):
            g = t.open_games()[0]
            t.record_result(g.id, WIN)
            t.next_game(g.court_name)
        t.set_active("p1", False)
        late = t.add_player("Zoe")
        for _ in range(10):
            g = t.open_games()[0]
            t.record_result(g.id, LOSS)
            new = t.next_game(g.court_name)
            self.assertNotIn("p1", new.team_a + new.team_b)
        self.assertGreater(t.games_played()[late.id], 0)
        # der Späte spielt nicht pausenlos durch
        played = [late.id in g.team_a + g.team_b for g in t.games[-10:]]
        self.assertNotIn([True] * 4, [played[i:i + 4] for i in range(len(played) - 3)])

    def test_closed_flag(self):
        t = tournament()
        a, b = t.start_games()
        t.set_closed(True)
        t.record_result(a.id, WIN)
        self.assertEqual(len(t.games), 2)
        self.assertEqual(t.free_courts(), ["Court A"])

    def test_standings_per_game(self):
        t = tournament(players=8, courts=["A"])
        g1 = t.start_games()[0]
        t.record_result(g1.id, WIN)
        t.next_game("A")  # S2 mit den anderen vier
        t.record_result("S2", WIN)
        st = {s.player_id: s for s in t.standings()}
        winner = g1.team_a[0]
        self.assertEqual((st[winner].points, st[winner].matches, st[winner].points_per_game), (3, 1, 3.0))
        self.assertEqual(st[g1.team_b[0]].points_per_game, 0.0)
        self.assertEqual(t.standings()[0].points_per_game, 3.0)
        self.assertEqual(st[g1.team_b[0]].byes, 0)  # keine Freilos-Punkte im Feld-Modus

    def test_cancel_and_next_game(self):
        t = tournament()
        a, b = t.start_games()
        t.cancel_game(a.id)
        self.assertEqual(t.free_courts(), ["Court A"])
        g = t.next_game("court a")
        self.assertEqual(g.court_name, "Court A")
        with self.assertRaises(TournamentError):
            t.next_game("Court A")  # besetzt
        t.record_result(g.id, "21:18 läuft")
        with self.assertRaises(TournamentError):
            t.cancel_game(g.id)
        t.cancel_game(g.id, force=True)

    def test_errors(self):
        t = tournament(players=6)
        with self.assertRaises(TournamentError):
            t.start_round([("p1", "p2"), ("p3", "p4")])
        t.start_games()
        with self.assertRaises(TournamentError):
            t.next_game("Court B")  # nur 2 warten
        with self.assertRaises(TournamentError):
            t.set_mode("runden")  # schon gespielt
        with self.assertRaises(TournamentError):
            Tournament().start_games()

    def test_textformat_roundtrip(self):
        t = simulate(tournament(), minutes=60)
        t.next_game("Court A")
        text = dumps(t)
        self.assertIn("modus: feld", text)
        self.assertIn("spiele:", text)
        self.assertRegex(text, r"spiel 1 \(Court A\):")
        t2 = loads(text)
        self.assertEqual(dumps(t2), text)
        self.assertEqual(t2.to_dict(), t.to_dict() | {"next_player_no": t2._next_player_no})
        self.assertEqual([s.to_dict() for s in t2.standings()], [s.to_dict() for s in t.standings()])

    def test_round_mode_files_unchanged(self):
        text = "spieler:\n A, B, C, D\nrunde 1:\n court 1: A / B vs C / D 21:18 21:15\n"
        self.assertNotIn("modus", dumps(loads(text)))

    def test_hand_edited_file_errors(self):
        head = "modus: feld\ncourts: A, B\nspieler:\n Anna, Ben, Carla, David, Eva, Felix\nspiele:\n"
        ok = loads(head + " spiel 1 (A): Anna / Ben vs Carla / David 21:18 21:15\n"
                          " spiel 2 (B): Anna / Eva vs Ben / Felix -\n")
        self.assertEqual(len(ok.open_games()), 1)
        with self.assertRaises(TextFormatError):  # Anna in zwei laufenden Spielen
            loads(head + " spiel 1 (A): Anna / Ben vs Carla / David -\n spiel 2 (B): Anna / Eva vs Felix / ben -\n")
        with self.assertRaises(TextFormatError):
            loads(head.replace("modus: feld\n", "") + " spiel 1 (A): Anna / Ben vs Carla / David -\n")
        with self.assertRaises(TextFormatError):
            loads(head + " spiel 1 (A): Anna / Anna vs Carla / David -\n")
        self.assertTrue(loads("modus: feld\nschluss: ja\n").closed)


class FeldBridgeTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        bridge.PATH = Path(self.dir.name) / "turnier.txt"
        bridge.start(None)

    def tearDown(self):
        self.dir.cleanup()

    def api(self, action, **kwargs):
        return json.loads(bridge.api(action, json.dumps(kwargs)))

    def test_flow(self):
        self.api("add_players", names=NAMES[:10])
        self.assertTrue(self.api("set_mode", mode="feld")["ok"])
        self.assertFalse(self.api("start_games")["ok"])  # keine Courts
        self.api("set_courts", names=["A", "B"])
        self.assertTrue(self.api("start_games")["ok"])
        s = json.loads(bridge.state())
        self.assertEqual(s["mode"], "feld")
        self.assertEqual([c["game"] for c in s["court_status"]], ["S1", "S2"])
        self.assertEqual(len(s["waiting"]), 2)
        self.assertTrue(all(g["running"] for g in s["games"]))
        res = self.api("record_result", match_id="S1", result=WIN)
        self.assertIn("A ist frei", res["message"])
        prop = self.api("suggest_game", mode="random")
        self.assertTrue(prop["ok"])
        self.assertEqual(len(json.loads(bridge.state())["games"]), 2)  # Vorschlag ändert nichts
        a, b = prop["teams"]
        self.assertFalse(self.api("start_game", court_name="B", team_a=a, team_b=b)["ok"])  # B besetzt
        self.assertTrue(self.api("start_game", court_name="A", team_a=b, team_b=a)["ok"])
        s = json.loads(bridge.state())
        self.assertEqual([g["id"] for g in s["games"]], ["S1", "S2", "S3"])
        self.assertIn("points_per_game", s["standings"][0])
        self.assertEqual(sum(p["games"] for p in s["players"]), 12)  # 3 Spiele à 4 Spieler
        self.assertTrue(self.api("set_closed", closed=True)["ok"])
        self.assertTrue(self.api("cancel_game", match_id="S3")["ok"])
        self.assertTrue(json.loads(bridge.state())["closed"])
        self.assertTrue(self.api("undo")["ok"])
        self.assertEqual(len(json.loads(bridge.state())["games"]), 3)


class FeldCliTest(unittest.TestCase):
    def test_commands(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "turnier.txt"
            out = io.StringIO()
            shell = Shell(path, stdout=out, ask=lambda q: "j")
            shell.preloop()
            for line in ("spieler " + ", ".join(NAMES[:10]), "modus feld", "courts Court A, B", "start",
                         "res 1 21:18 21:15", "spiele", "tabelle", "res 3 21:18 läuft", "streichen 3"):
                shell.onecmd(line)
            free = [p.name for p in load(path).waiting_players()][:4]
            shell.onecmd(f"spiel court a {free[0]}+{free[1]} {free[2]}+{free[3]}")
            shell.onecmd("schluss")
            text = out.getvalue()
            self.assertNotIn("Fehler", text)
            self.assertIn("Nächstes Spiel:", text)
            self.assertIn("Pkt/Sp", text)
            self.assertIn("Wartend:", text)
            t = load(path)
            self.assertEqual((t.mode, t.closed, len(t.games)), ("feld", True, 3))
            self.assertEqual(t.games[-1].id, "S3")  # Nummer des gestrichenen Spiels wird wieder frei
            names = {t.players[pid].name for pid in t.games[-1].team_a + t.games[-1].team_b}
            self.assertEqual((t.games[-1].court_name, names), ("Court A", set(free)))


if __name__ == "__main__":
    unittest.main()
