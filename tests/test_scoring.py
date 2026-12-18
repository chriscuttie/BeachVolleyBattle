import unittest

from beachturnier.models import Result
from beachturnier.scoring import ScoringError, match_points, parse_result, result_from_set_scores


class ScoringTest(unittest.TestCase):
    def test_points(self):
        # 1 Punkt pro Sieg, egal wie viele Sätze
        self.assertEqual(match_points(Result(2, 0)), (1, 0))
        self.assertEqual(match_points(Result(2, 1)), (1, 0))
        self.assertEqual(match_points(Result(1, 2)), (0, 1))
        self.assertEqual(match_points(Result(0, 2)), (0, 1))

    def test_parse_set_scores(self):
        r = parse_result("21:18, 17:21, 15:12")
        self.assertEqual((r.sets_a, r.sets_b), (2, 1))
        self.assertEqual((r.balls_a, r.balls_b), (53, 51))
        self.assertEqual(parse_result("21-15 21-19").set_scores, [(21, 15), (21, 19)])

    def test_valid_sets(self):
        for text in (
            "21:0 21:19",          # Minimum 21, Abstand 2
            "22:20 21:19",         # Verlängerung
            "30:28 28:30 15:13",   # lange Verlängerung
            "19:21 21:17 15:0",    # 3. Satz auf 15
            "21:19 19:21 17:15",   # 3. Satz Verlängerung
        ):
            with self.subTest(text=text):
                parse_result(text)

    def test_invalid_sets(self):
        cases = {
            "21:20 21:15": "2 Punkte Abstand",           # zu knapp
            "20:18 21:15": "mindestens 21",              # zu wenig Punkte
            "23:19 21:15": "schon bei 21",               # Satz wäre bei 21:19 vorbei
            "21:21 21:15": "unentschieden",
            "21:15 15:21 14:12": "mindestens 15",        # 3. Satz zu kurz
            "21:15 15:21 16:13": "schon bei 15",         # 3. Satz zu lang
            "21:15 15:21 21:15": "schon bei 15",         # 3. Satz auf 21 gespielt
            "21:15 21:17 15:10": "keinen Satz 3",        # nach 2:0 kein 3. Satz
            "21:15 15:21": "es fehlt Satz 3",            # 1:1 unvollständig
            "21:15": "es fehlt Satz 2",
            "2:1": "Punkte jedes Satzes",                # Kurzform nicht mehr erlaubt
            "abc": "Format",
            "": "Satzresultate eingeben",
        }
        for text, message in cases.items():
            with self.subTest(text=text), self.assertRaises(ScoringError) as cm:
                parse_result(text)
            self.assertIn(message, str(cm.exception))

    def test_error_names_the_set(self):
        with self.assertRaises(ScoringError) as cm:
            parse_result("21:15 21:20")
        self.assertIn("Satz 2 (21:20)", str(cm.exception))

    def test_negative_or_non_int(self):
        with self.assertRaises(ScoringError):
            result_from_set_scores([(21, -1), (21, 10)])
        with self.assertRaises(ScoringError):
            result_from_set_scores([(21.0, 10), (21, 10)])


if __name__ == "__main__":
    unittest.main()
