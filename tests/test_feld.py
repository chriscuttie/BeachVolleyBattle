"""Feld-Modus: keine Runden; jeder frei gewordene Court bekommt einen Vorschlag fürs nächste Spiel."""

import io
import itertools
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


def simulate(t, seed=0, minutes=180, skill=None, mode="similar", finale_before=15, spreads=None):
    """Spiele mit Spieldauer 12–22 min durchspielen; Resultat nach Spielstärke.
    finale_before Minuten vor Schluss: Endphase (Ausgleichen); spreads: sammelt den
    Unterschied der Spielzahlen nach jedem Spielstart."""
    rng = random.Random(seed)
    skill = skill or {pid: rng.gauss(0, 1) for pid in t.players}
    t.start_games(mode)
    ends = {m.court_name: rng.uniform(12, 22) for m in t.open_games()}
    while ends:
        court = min(ends, key=ends.get)
        now = ends.pop(court)
        if now > minutes - finale_before:
            t.set_finale(True)
        if now > minutes + 60:
            t.set_closed(True)  # Notbremse, falls der Ausgleich nicht klappt
        m = next(g for g in t.open_games() if g.court_name == court)
        diff = sum(skill[p] for p in m.team_a) - sum(skill[p] for p in m.team_b) + rng.gauss(0, 1)
        t.record_result(m.id, WIN if diff > 0 else LOSS)
        # alle freien Courts gemeinsam (auch solche, die in der Endphase warten mussten)
        if t.free_courts() and not t.no_new_games and len(t.waiting_players()) >= 4:
            try:
                started = t.start_games(mode)
            except TournamentError:
                started = []
            for g in started:
                ends[g.court_name] = now + rng.uniform(12, 22)
            if started and spreads is not None:
                counts = t.effective_games().values()
                spreads.append(max(counts) - min(counts))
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
            self.assertNoRepeats(t)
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
            spreads = []
            t = simulate(tournament(seed=seed), seed=seed, spreads=spreads)
            self.assertLessEqual(max(spreads), 2, seed)  # unterwegs höchstens 2 Spiele Unterschied
            counts = t.games_played().values()
            self.assertLessEqual(max(counts) - min(counts), 1, seed)  # nach der Endphase höchstens 1
            self.assertTrue(t.finale_status()["done"])
            self.assertFalse(t.closed, seed)  # ohne Notbremse
            self.assertGreater(len(t.games), 15)

    def assertNoRepeats(self, t, max_not_mixed=6):
        """Nie dieselbe Partie, kein Team zweimal, fast immer mixed."""
        matchups = Counter(frozenset((frozenset(g.team_a), frozenset(g.team_b))) for g in t.games)
        self.assertEqual(max(matchups.values()), 1)
        teams = [team for g in t.games for team in (g.team_a, g.team_b)]
        self.assertEqual(max(Counter(frozenset(team) for team in teams).values()), 1)
        not_mixed = sum(t.players[a].gender == t.players[b].gender for a, b in teams)
        self.assertLessEqual(not_mixed, max_not_mixed)

    def test_swiss_effect_and_mixed(self):
        for seed in range(6):
            for mode in ("similar", "random"):
                self.assertNoRepeats(simulate(tournament(seed=seed), seed=seed, mode=mode))

    def test_priorities_repeat_team_before_mixed(self):
        """Lieber ein nicht gemischtes Team als ein Team, das schon zusammen gespielt hat."""
        t = tournament(players=4)
        anna, ben, carla, david = (p.id for p in t.players.values())  # w m w m
        for a, b in [((anna, ben), (carla, david)), ((anna, david), (carla, ben))]:
            g = t.start_game("Court A", a, b)
            t.record_result(g.id, WIN)
        for mode in ("similar", "random"):
            team_a, team_b = t.suggest_game(mode)
            self.assertEqual({frozenset(team_a), frozenset(team_b)},
                             {frozenset((anna, carla)), frozenset((ben, david))})

    def test_identical_match_never(self):
        """Gibt es nur noch schon gespielte Partien, wird die Fairness-Grenze gelockert."""
        t = tournament(players=5, courts=("Court A",))
        ids = [p.id for p in t.players.values()]
        four, fifth = ids[:4], ids[4]
        a, b, c, d = four
        t.set_active(fifth, False)
        for x, y in [((a, b), (c, d)), ((a, c), (b, d)), ((a, d), (b, c))]:
            t.record_result(t.start_game("Court A", x, y).id, WIN)
        # nur noch 4 Spieler: dann geht es nicht anders als mit Wiederholung
        self.assertEqual(len(t.suggest_game()[0]), 2)
        t.set_active(fifth, True)  # hat 0 Spiele, die anderen 3 – alle mit 3 sind gleichauf
        for _ in range(5):
            team_a, team_b = t.suggest_game(random.choice(["similar", "random"]))
            self.assertNotIn(frozenset((frozenset(team_a), frozenset(team_b))),
                             {frozenset((frozenset(x), frozenset(y))) for x, y in
                              [((a, b), (c, d)), ((a, c), (b, d)), ((a, d), (b, c))]})

    def test_tolerance_two_avoids_repeated_teams(self):
        """Spielraum 2: lieber jemand mit einem Spiel mehr als ein Team zweimal."""
        from beachturnier import feld
        cands = [feld.Candidate(f"p{i}", 0 if i < 4 else 1, 0, 0, 0, None) for i in range(5)]
        partners = {frozenset(team): 1 for team in
                    [("p0", "p1"), ("p2", "p3"), ("p0", "p2"), ("p1", "p3"), ("p0", "p3"), ("p1", "p2")]}
        for mode in ("similar", "random"):
            team_a, team_b = feld.pick_game(cands, 2, partners, {}, random.Random(1), mode)
            self.assertIn("p4", team_a + team_b)
            # Toleranz 1: p4 hätte danach 2 Spiele mehr als ein anderer -> nicht erlaubt
            team_a, team_b = feld.pick_game(cands, 1, partners, {}, random.Random(1), mode)
            self.assertNotIn("p4", team_a + team_b)
        # ohne Vorgeschichte bleibt es bei den vier mit den wenigsten Spielen
        team_a, team_b = feld.pick_game(cands, 2, {}, {}, random.Random(1))
        self.assertNotIn("p4", team_a + team_b)
        # least: jemand, der gerade spielt, hat erst 0 Spiele -> p0..p3 mit 1 Spiel, p4 mit 2: nicht erlaubt
        cands = [feld.Candidate(f"p{i}", 1 if i < 4 else 2, 0, 0, 0, None) for i in range(5)]
        team_a, team_b = feld.pick_game(cands, 2, partners, {}, random.Random(1), least=0)
        self.assertNotIn("p4", team_a + team_b)

    def test_joint_games_for_free_courts(self):
        """Zwei freie Courts werden gemeinsam belegt: Court für Court würde zuerst p0–p3
        nehmen (das billigste Einzelspiel) und p4–p7 übrig lassen, die nur noch Teams
        bilden können, die es schon gab."""
        from beachturnier import feld
        cands = [feld.Candidate(f"p{i}", 0, 0, 0, 0, None) for i in range(8)]
        rest = ["p4", "p5", "p6", "p7"]
        partners = {frozenset(pair): 1 for pair in itertools.combinations(rest, 2)}
        opponents = {frozenset(pair): 1 for pair in itertools.product(["p0", "p1", "p2", "p3"], rest)}
        greedy_first = feld.pick_game(cands, 2, partners, opponents, random.Random(1))
        self.assertEqual(set(greedy_first[0] + greedy_first[1]), {"p0", "p1", "p2", "p3"})
        games = feld.pick_games(cands, 2, 2, partners, opponents, random.Random(1))
        self.assertEqual(len(games), 2)
        self.assertEqual(len({p for g in games for team in g for p in team}), 8)
        for team in (team for g in games for team in g):
            self.assertNotIn(frozenset(team), partners)
        # Wer fest dabei sein muss (wenigste Spiele), landet in einem der Spiele
        cands = [feld.Candidate(f"p{i}", 0 if i < 5 else 1, 0, 0, 0, None) for i in range(12)]
        games = feld.pick_games(cands, 2, 1, {}, {}, random.Random(3))
        self.assertTrue({"p0", "p1", "p2", "p3", "p4"} <= {p for g in games for team in g for p in team})

    def test_suggest_games_tournament(self):
        t = tournament()
        games = t.suggest_games(2, "random")
        self.assertEqual(len({p for g in games for team in g for p in team}), 8)
        self.assertEqual(t.games, [])  # ändert nichts
        self.assertEqual(len(t.suggest_games(5)), 4)  # 16 Spieler: höchstens 4 Spiele
        started = t.start_games()
        self.assertEqual(len(started), 2)

    def test_men_vs_women_avoided(self):
        """Männerteam gegen Frauenteam ist teurer als zwei Spiele mit je einem Team ohne Mixed,
        aber billiger als ein wiederholtes Team."""
        from beachturnier import feld
        g = "m m w w m".split()
        cands = [feld.Candidate(f"p{i}", 0, 0, 0, 0, g[i]) for i in range(5)]
        # p0+p2, p0+p3, p1+p2, p1+p3 schon zusammen -> mit p0..p3 nur noch MM gegen WW
        partners = {frozenset(team): 1 for team in [("p0", "p2"), ("p0", "p3"), ("p1", "p2"), ("p1", "p3")]}
        team_a, team_b = feld.pick_game(cands, 1, partners, {}, random.Random(1))
        self.assertIn("p4", team_a + team_b)  # 3 Männer + 1 Frau statt MM gegen WW
        cands = cands[:4]
        team_a, team_b = feld.pick_game(cands, 1, partners, {}, random.Random(1))
        self.assertEqual({frozenset(team_a), frozenset(team_b)},  # lieber MM/WW als ein Team zweimal
                         {frozenset(("p0", "p1")), frozenset(("p2", "p3"))})

    def test_finale(self):
        t = tournament()
        a, b = t.start_games()
        t.record_result(a.id, WIN)
        t.start_game("Court A", (a.team_a[0], a.team_b[0]), (a.team_a[1], a.team_b[1]))
        # 4 Spieler mit 2 Spielen, 4 mit 1 (S2 läuft), 8 noch ohne Spiel
        status = t.finale_status()
        self.assertEqual((status["min"], status["max"], status["done"], status["games"]), (0, 2, False, 2))
        t.set_finale(True)
        self.assertFalse(t.no_new_games)
        for match, court in ((b, "Court B"), (t.games[-1], "Court A")):
            t.record_result(match.id, WIN)
            g = t.next_game(court)
            counts = t.games_played()
            self.assertTrue(all(counts[pid] == 1 for pid in g.team_a + g.team_b))  # nur wer keins hatte
        self.assertTrue(t.finale_status()["done"])  # jetzt alle 1–2 Spiele
        self.assertTrue(t.no_new_games)
        with self.assertRaises(TournamentError):
            t.suggest_game()
        self.assertIn("endphase: ja", dumps(t))
        self.assertTrue(loads(dumps(t)).finale)
        t.set_finale(False)
        self.assertNotIn("endphase", dumps(t))
        self.assertFalse(t.no_new_games)

    def test_finale_waits_for_players_who_need_games(self):
        t = tournament(players=10)
        p = [x.id for x in t.players.values()]
        for court, ta, tb in [("Court A", (p[0], p[1]), (p[2], p[3])), ("Court B", (p[4], p[5]), (p[6], p[7])),
                              ("Court A", (p[0], p[2]), (p[1], p[3]))]:
            t.record_result(t.start_game(court, ta, tb).id, WIN)
        s4 = t.start_game("Court B", (p[0], p[4]), (p[1], p[5]))
        t.start_game("Court A", (p[8], p[6]), (p[9], p[7]))
        t.record_result(s4.id, WIN)
        t.set_finale(True)
        # Court B ist frei, aber wer noch ein Spiel braucht (p8, p9: 1 Spiel, max 3), spielt gerade
        self.assertEqual({k: t.finale_status()[k] for k in ("min", "max", "done")}, {"min": 1, "max": 3, "done": False})
        self.assertFalse(t.no_new_games)
        with self.assertRaisesRegex(TournamentError, "spielt gerade"):
            t.suggest_game()

    def test_check_and_start_identical_match(self):
        t = tournament()
        a, b = t.start_games()
        hint = t.check_game(a.team_b, a.team_a)  # läuft noch: zählt schon
        self.assertEqual(hint["same_match"], a.id)
        self.assertEqual([x[2] for x in hint["repeated_teams"]], [1, 1])
        self.assertEqual(hint["not_mixed"], [])
        t.record_result(a.id, WIN)
        with self.assertRaises(TournamentError):
            t.start_game("Court A", a.team_b, a.team_a)
        g = t.start_game("Court A", a.team_b, a.team_a, force=True)
        self.assertEqual(g.court_name, "Court A")
        w = [p.id for p in t.waiting_players()]
        women = [x for x in w if t.players[x].gender == "w"]
        men = [x for x in w if t.players[x].gender == "m"]
        hint = t.check_game(women[:2], men[:2])
        self.assertEqual((hint["same_match"], hint["repeated_teams"], len(hint["not_mixed"])), (None, [], 2))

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

    def test_absent_players_do_not_catch_up(self):
        """Wer später kommt, holt verpasste Spiele nicht nach – auch nicht in der Endphase."""
        for seed in range(4):
            t = tournament(players=16, seed=seed)
            rng = random.Random(seed)
            t.set_active("p1", False)
            t.set_active("p2", False)  # p2 kommt nie
            t.start_games()
            ends = {m.court_name: rng.uniform(12, 22) for m in t.open_games()}
            back = None
            while ends:
                court = min(ends, key=ends.get)
                now = ends.pop(court)
                if now > 90 and back is None:
                    t.set_active("p1", True)
                    back = len(t.games)
                    self.assertGreater(t.players["p1"].missed, 0)
                if now > 165:
                    t.set_finale(True)
                m = next(g for g in t.open_games() if g.court_name == court)
                t.record_result(m.id, WIN if rng.random() < .5 else LOSS)
                if not t.no_new_games and len(t.waiting_players()) >= 4:
                    try:
                        for g in t.start_games():
                            ends[g.court_name] = now + rng.uniform(12, 22)
                    except TournamentError:
                        pass
            count = t.games_played()
            others = [count[p.id] for p in t.active_players() if p.id != "p1"]
            self.assertLessEqual(max(others) - min(others), 1)
            # p1 spielt nach der Rückkehr etwa so oft wie die anderen, nicht mehr
            after = t.games[back:]
            share = sum("p1" in g.team_a + g.team_b for g in after) / len(after)
            self.assertLess(share, 0.45)
            self.assertLess(count["p1"], min(others))
            self.assertEqual(count["p2"], 0)
        # bleibt beim Speichern erhalten
        again = loads(dumps(t))
        self.assertEqual(again.players["p1"].missed, t.players["p1"].missed)
        self.assertIn(f"verpasst {t.players['p1'].missed}", dumps(t))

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
        t.set_finale(False)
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
        both = self.api("suggest_games", mode="similar", count=2)
        self.assertEqual(len(both["games"]), 1)  # nur 6 warten -> ein Spiel
        prop = self.api("suggest_game", mode="random")
        self.assertTrue(prop["ok"])
        self.assertEqual(len(json.loads(bridge.state())["games"]), 2)  # Vorschlag ändert nichts
        a, b = prop["teams"]
        self.assertFalse(self.api("start_game", court_name="B", team_a=a, team_b=b)["ok"])  # B besetzt
        self.assertEqual(self.api("check_game", team_a=a, team_b=b)["warnings"], [])
        self.assertTrue(self.api("start_game", court_name="A", team_a=b, team_b=a)["ok"])
        s1 = next(g for g in json.loads(bridge.state())["games"] if g["id"] == "S1")
        hint = self.api("check_game", team_a=s1["team_b"], team_b=s1["team_a"])
        self.assertEqual(hint["same_match"], "Spiel 1")
        self.assertIn("Diese Partie gab es schon (Spiel 1)", hint["warnings"])
        self.assertTrue(any("spielten schon zusammen" in w for w in hint["warnings"]))
        s = json.loads(bridge.state())
        self.assertEqual([g["id"] for g in s["games"]], ["S1", "S2", "S3"])
        self.assertIn("points_per_game", s["standings"][0])
        self.assertEqual(sum(p["games"] for p in s["players"]), 12)  # 3 Spiele à 4 Spieler
        s = json.loads(bridge.state())
        self.assertEqual(s["finale"]["active"], False)
        self.assertFalse(s["no_new_games"])
        res = self.api("set_finale", finale=True)
        self.assertTrue(res["ok"])
        self.assertIn("Endphase", res["message"])
        self.assertTrue(json.loads(bridge.state())["finale"]["active"])
        self.assertTrue(self.api("set_finale", finale=False)["ok"])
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
            shell.onecmd("ausgleich")
            shell.onecmd("spiele")
            shell.onecmd("ausgleich aus")
            shell.onecmd("schluss")
            text = out.getvalue()
            self.assertRegex(text, r"Endphase|Schon ausgeglichen")
            self.assertIn("Endphase aus", text)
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
