"""Auswertung von Partien: Validierung nach Beachvolleyball-Regeln und Punktevergabe.

Eine Partie wird immer mit den Satzresultaten erfasst, z.B. "21:18 19:21 15:12"
(aus Sicht des ersten Teams). Regeln:

- Best of 3: wer zuerst 2 Sätze gewinnt, gewinnt die Partie.
- Satz 1 und 2 gehen auf 21, Satz 3 auf 15 Punkte.
- Ein Satz endet erst mit 2 Punkten Abstand: 21:19 ist fertig, 21:20 nicht;
  bei 20:20 geht es weiter bis 22:20, 23:21 usw.

Ein Zwischenstand einer laufenden Partie wird mit dem Wort "läuft" markiert,
z.B. "21:18 läuft" (Satz 1 fertig, Satz 2 läuft noch). Auch dabei wird jeder
eingetragene Satz geprüft; Punkte für die Rangliste gibt es erst am Schluss.
"""

from __future__ import annotations

import re
from typing import Iterable, Sequence

from .models import Result

# (Sätze A, Sätze B) -> (Punkte A, Punkte B)
# 1 Punkt pro Sieg, egal wie viele Sätze (Gleichstand entscheidet die Satzquote)
MATCH_POINTS: dict[tuple[int, int], tuple[int, int]] = {
    (2, 0): (1, 0),
    (2, 1): (1, 0),
    (1, 2): (0, 1),
    (0, 2): (0, 1),
}
SET_TARGETS = (21, 21, 15)  # Siegpunkte pro Satz
EXAMPLE = "21:18 19:21 15:12"
LIVE_WORD = "läuft"


class ScoringError(ValueError):
    pass


def check_set(number: int, a: int, b: int) -> None:
    """Prüft einen Satz (number = 1, 2 oder 3); wirft ScoringError mit verständlicher Meldung."""
    target = SET_TARGETS[number - 1]
    label = f"Satz {number} ({a}:{b})"
    if a == b:
        raise ScoringError(f"{label}: unentschieden geht nicht – ein Team braucht 2 Punkte Vorsprung")
    win, lose = max(a, b), min(a, b)
    if win < target:
        raise ScoringError(f"{label}: der Satz geht bis {target} – der Sieger braucht mindestens {target} Punkte")
    if win - lose < 2:
        raise ScoringError(f"{label}: es braucht 2 Punkte Abstand (z.B. {lose + 2}:{lose} statt {win}:{lose})")
    if win > target and win - lose != 2:
        raise ScoringError(
            f"{label}: der Satz ist schon bei {target}:{lose} vorbei – "
            f"über {target} hinaus geht es nur bei knappem Stand (z.B. {target + 1}:{target - 1})"
        )


def _check_sets(set_scores: Iterable[Sequence[int]]) -> tuple[int, int, list[tuple[int, int]]]:
    """Prüft die eingetragenen Sätze einzeln; verlangt nicht, dass die Partie fertig ist."""
    scores: list[tuple[int, int]] = []
    sets_a = sets_b = 0
    for number, raw in enumerate(set_scores, start=1):
        if len(raw) != 2:
            raise ScoringError(f"Satz {number}: braucht genau zwei Zahlen, z.B. 21:18")
        a, b = raw
        if not (isinstance(a, int) and isinstance(b, int)) or a < 0 or b < 0:
            raise ScoringError(f"Satz {number}: Punkte müssen ganze Zahlen ab 0 sein")
        if sets_a == 2 or sets_b == 2:
            raise ScoringError(f"Nach {sets_a}:{sets_b} Sätzen ist die Partie entschieden – es gibt keinen Satz {number}")
        check_set(number, a, b)
        if a > b:
            sets_a += 1
        else:
            sets_b += 1
        scores.append((a, b))
    return sets_a, sets_b, scores


def result_from_set_scores(set_scores: Iterable[Sequence[int]]) -> Result:
    """Ergebnis aus Punkten pro Satz, z.B. [(21, 18), (19, 21), (15, 12)]."""
    sets_a, sets_b, scores = _check_sets(set_scores)
    if not scores:
        raise ScoringError(f"Bitte die Satzresultate eingeben, z.B. {EXAMPLE}")
    if max(sets_a, sets_b) != 2:
        raise ScoringError(f"Nach {sets_a}:{sets_b} Sätzen ist die Partie nicht fertig – es fehlt Satz {len(scores) + 1}")
    return Result(sets_a, sets_b, scores)


def split_live(text: str) -> tuple[str, bool]:
    """Trennt das Wort "läuft" am Ende ab: ("21:18 läuft") -> ("21:18", True)."""
    m = re.fullmatch(rf"(.*?)\s*\b{LIVE_WORD}\s*", text.strip(), re.IGNORECASE)
    return (m.group(1), True) if m else (text.strip(), False)


def live_sets_from_text(text: str) -> list[tuple[int, int]]:
    """Zwischenstand prüfen, z.B. "21:18" oder "21:18 18:21" (ohne das Wort "läuft")."""
    sets_a, sets_b, scores = _check_sets(_parse_pairs(text))
    if max(sets_a, sets_b, 0) == 2:
        raise ScoringError(f"Nach {sets_a}:{sets_b} Sätzen ist die Partie entschieden – als Resultat speichern, nicht als Zwischenstand")
    return scores


def _parse_pairs(text: str) -> list[tuple[int, int]]:
    parts = [p for p in re.split(r"[,;\s]+", text.strip()) if p]
    pairs = []
    for p in parts:
        m = re.fullmatch(r"(\d+)[:\-](\d+)", p)
        if not m:
            raise ScoringError(f"Kann {p!r} nicht lesen – Format z.B. {EXAMPLE}")
        pairs.append((int(m.group(1)), int(m.group(2))))
    return pairs


def parse_result(text: str) -> Result:
    """Text-Eingabe parsen, z.B. "21:18 19:21 15:12" oder "21-18, 21-15"."""
    parts = [p for p in re.split(r"[,;\s]+", text.strip()) if p]
    pairs = []
    for p in parts:
        m = re.fullmatch(r"(\d+)[:\-](\d+)", p)
        if not m:
            raise ScoringError(f"Kann {p!r} nicht lesen – Format z.B. {EXAMPLE}")
        pairs.append((int(m.group(1)), int(m.group(2))))
    if len(pairs) == 1 and max(pairs[0]) <= 2:
        raise ScoringError(f"Bitte die Punkte jedes Satzes eingeben statt nur {parts[0]}, z.B. {EXAMPLE}")
    return result_from_set_scores(pairs)


def match_points(result: Result) -> tuple[int, int]:
    return MATCH_POINTS[(result.sets_a, result.sets_b)]
