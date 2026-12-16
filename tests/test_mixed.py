import unittest

from beachturnier.textformat import TextFormatError, dumps, loads
from beachturnier.tournament import Tournament, TournamentError


def make(spec: str) -> Tournament:
    """spec z.B. "m m w w ?" -> Spieler P1..Pn mit diesen Geschlechtern (? = unbekannt)."""
    t = Tournament()
    for i, g in enumerate(spec.split(), start=1):
        p = t.add_player(f"P{i}")
        t.set_gender(p.id, None if g == "?" else g)
    return t


def mixed_count(t: Tournament, teams) -> int:
    return sum({t.players[a].gender, t.players[b].gender} == {"m", "w"} for a, b in teams)


class MixedTeamsTest(unittest.TestCase):
    def test_all_teams_mixed_when_balanced(self):
        t = make("m m m m w w w w")
        for mode in ("similar", "balanced", "random"):
            teams, resting = t.suggest_teams(mode=mode, seed=1)
            self.assertEqual(resting, [])
            self.assertEqual(mixed_count(t, teams), 4, mode)

    def test_as_many_mixed_as_possible(self):
        t = make("m m m m m m w w")
        teams, _ = t.suggest_teams()
        self.assertEqual(mixed_count(t, teams), 2)

    def test_odd_count_rests_player_of_majority(self):
        t = make("m m m m m w w w w")
        teams, resting = t.suggest_teams()
        self.assertEqual(t.players[resting[0]].gender, "m")
        self.assertEqual(mixed_count(t, teams), 4)

    def test_bye_fairness_before_mixed(self):
        # P1 (w) hat noch nie pausiert, alle Männer schon -> P-w muss pausieren, obwohl Mixed leidet
        t = make("m m m w w")
        men = [p.id for p in t.players.values() if p.gender == "m"]
        women = [p.id for p in t.players.values() if p.gender == "w"]
        t.start_round([(men[0], women[0]), (men[1], women[1])])  # men[2] pausiert
        t.record_result(t.rounds[-1].matches[0].id, "21:10 21:10")
        teams, resting = t.suggest_teams()
        self.assertNotIn(resting[0], [men[2]])  # wer schon pausiert hat, kommt nicht wieder dran

    def test_mixed_and_new_partners(self):
        t = make("m m w w")
        m1, m2, w1, w2 = t.players
        t.start_round([(m1, w1), (m2, w2)])
        t.record_result(t.rounds[-1].matches[0].id, "21:10 21:10")
        teams, _ = t.suggest_teams()
        self.assertEqual(mixed_count(t, teams), 2)  # Partner wechseln, aber weiter mixed
        self.assertNotIn(frozenset((m1, w1)), {frozenset(x) for x in teams})

    def test_partner_repetition_beats_mixed(self):
        # Beide möglichen Mixed-Aufteilungen gab es schon -> lieber m+m / w+w als ein Team zweimal
        t = make("m m w w")
        m1, m2, w1, w2 = t.players
        for teams in ([(m1, w1), (m2, w2)], [(m1, w2), (m2, w1)]):
            t.start_round(teams)
            t.record_result(t.rounds[-1].matches[0].id, "21:10 21:10")
        for mode in ("similar", "balanced", "random"):
            teams, _ = t.suggest_teams(mode=mode, seed=2)
            self.assertEqual({frozenset(x) for x in teams}, {frozenset((m1, m2)), frozenset((w1, w2))}, mode)
        self.assertEqual(t.repeated_partners([(m1, w1), (m1, m2)]), [[m1, w1, 1]])

    def test_identical_match_avoided(self):
        # Die gleichen vier Teams wie in Runde 1: keine Partie darf sich wiederholen
        # (Absicherung; im Schweizer System kommt das ohnehin selten vor).
        t = make("m m m m w w w w")
        p = list(t.players)
        teams = [(p[0], p[4]), (p[1], p[5]), (p[2], p[6]), (p[3], p[7])]
        rnd = t.start_round(teams)
        for m in rnd.matches:
            t.record_result(m.id, "21:10 21:10")
        first = {frozenset((frozenset(m.team_a), frozenset(m.team_b))) for m in rnd.matches}
        rnd2 = t.start_round(teams)
        second = {frozenset((frozenset(m.team_a), frozenset(m.team_b))) for m in rnd2.matches}
        self.assertFalse(first & second)

    def test_pairing_avoids_men_vs_women(self):
        # Ohne Regel würden die benachbarten Teams 1 und 2 (MM gegen WW) gegeneinander spielen
        t = make("m m m m w w w w")
        m1, m2, m3, m4, w1, w2, w3, w4 = t.players
        rnd = t.start_round([(m1, m2), (w1, w2), (m3, w3), (m4, w4)])
        for m in rnd.matches:
            genders = {t._team_gender(m.team_a), t._team_gender(m.team_b)}
            self.assertNotEqual(genders, {"m", "w"})

    def test_unknown_gender_fits_anyone(self):
        t = make("m m ? ?")
        teams, _ = t.suggest_teams()
        for a, b in teams:  # die zwei Männer sollen nicht zusammen spielen
            self.assertFalse(t.players[a].gender == t.players[b].gender == "m")

    def test_no_genders_behaves_as_before(self):
        t = make("? ? ? ? ? ?")
        teams, _ = t.suggest_teams()
        self.assertEqual(len(teams), 3)

    def test_set_gender_validation(self):
        t = make("?")
        pid = next(iter(t.players))
        t.set_gender(pid, "Frau")
        self.assertEqual(t.players[pid].gender, "w")
        t.set_gender(pid, "")
        self.assertIsNone(t.players[pid].gender)
        with self.assertRaises(TournamentError):
            t.set_gender(pid, "x")


class GenderTextFormatTest(unittest.TestCase):
    def test_roundtrip(self):
        t = make("m w ?")
        t.set_active("p2", False)
        text = dumps(t)
        self.assertIn("  P1 (m)\n", text)
        self.assertIn("  P2 (w, abwesend)\n", text)
        self.assertIn("  P3\n", text)
        again = loads(text)
        self.assertEqual([(p.gender, p.active) for p in again.players.values()],
                         [("m", True), ("w", False), (None, True)])

    def test_parse_comma_list_with_tags(self):
        t = loads("spieler:\n  Anna (w), Hugo (m, abwesend), Ben\n  Carla (W)\n")
        got = {p.name: (p.gender, p.active) for p in t.players.values()}
        self.assertEqual(got, {"Anna": ("w", True), "Hugo": ("m", False), "Ben": (None, True), "Carla": ("w", True)})

    def test_unknown_tag_reports_line(self):
        with self.assertRaises(TextFormatError) as cm:
            loads("spieler:\n  Anna (x)\n")
        self.assertIn("Zeile 2", str(cm.exception))


if __name__ == "__main__":
    unittest.main()
