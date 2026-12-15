"""Feld-Modus: Wer spielt als Nächstes auf dem frei gewordenen Court?

Es gibt keine Runden. Sobald ein Court frei ist, werden aus den wartenden Spielern
vier ausgewählt und in zwei Teams aufgeteilt. Reihenfolge der Ziele:

1. Fairness (hart): Nach dem Start des Spiels hat niemand mehr als `tolerance` Spiele mehr
   als ein wartender Spieler (Spiele = fertige + laufende). Toleranz 1 = Spielzahlen liegen
   höchstens 1 auseinander; Toleranz 2 lässt mehr Spielraum für die anderen Ziele.
2. Fairness (weich): Wer weniger Spiele hat bzw. länger wartet, kommt bevorzugt dran.
3. Möglichst Mixed-Teams (m+w), sofern Geschlechter erfasst sind.
4. Schweizer Idee: die vier sollen ähnlich stark sein (Punkte pro Spiel).
5. Ausgeglichene Teams, möglichst keine wiederholten Partner bzw. Gegner.

Die Gewichte sind per Simulation abgestimmt (16 bzw. 14 Spieler auf 2 Courts, 3 Stunden):
Die Spielzahlen liegen am Schluss fast immer höchstens 1 auseinander, die Stärke-Streuung
innerhalb eines Spiels sinkt gegenüber reinem "wer am längsten wartet" auf etwa die Hälfte,
wiederholte Partner kommen kaum vor (Simulation: tools/simulate_feld.py).
"""

from __future__ import annotations

import itertools
import random
from dataclasses import dataclass
from typing import Optional, Sequence

# Gewichte der Kostenfunktion (kleiner = besser)
W_EXTRA_GAME = 10.0  # pro ausgewähltem Spieler, der schon 1 Spiel mehr hat (Toleranz)
W_SAME_GENDER = 50.0  # pro Team, das nicht mixed ist, obwohl beide Geschlechter erfasst sind
W_SPREAD = 4.0  # (Stärke des stärksten - Stärke des schwächsten der vier)²
W_BALANCE = 1.0  # (Teamstärke A - Teamstärke B)²
W_PARTNER = 10.0  # pro früherem gemeinsamen Spiel als Partner
W_OPPONENT = 2.0  # pro früherer Begegnung zweier Spieler als Gegner
W_RANDOM = 8.0  # mode="random": Zufallsanteil (kleiner als Mixed, ähnlich wie eine Wiederholung)
MAX_CANDIDATES = 14  # C(14, 4) = 1001 Vierergruppen × 3 Aufteilungen – auch im Browser schnell
PRIOR_POINTS = 1.5  # Stärke = (Punkte + 1.5) / (Spiele + 1): wer wenig gespielt hat, gilt als Mittelfeld


@dataclass
class Candidate:
    player_id: str
    games: int  # fertige + laufende Spiele
    points: int  # Punkte aus fertigen Spielen
    finished: int  # fertige Spiele
    last_game: int  # Nummer des zuletzt begonnenen Spiels (0 = noch keins)
    gender: Optional[str]

    @property
    def strength(self) -> float:
        return (self.points + PRIOR_POINTS) / (self.finished + 1)


def pick_game(
    candidates: Sequence[Candidate],
    tolerance: int,
    partners: dict,
    opponents: dict,
    rng: random.Random,
    mode: str = "similar",
) -> tuple[tuple[str, str], tuple[str, str]]:
    """Zwei Teams aus den wartenden Spielern. partners/opponents: frozenset({p, q}) -> Anzahl.

    mode="similar": wie oben beschrieben (ähnlich starke Spieler, ausgeglichene Teams).
    mode="random":  Spielstärke egal – Zufall innerhalb der Fairness-Regeln; Mixed und das
                    Vermeiden wiederholter Partner/Gegner gelten weiterhin.
    """
    if mode not in ("similar", "random"):
        raise ValueError("mode muss 'similar' oder 'random' sein")
    w_spread, w_balance, noise = (W_SPREAD, W_BALANCE, 1e-6) if mode == "similar" else (0.0, 0.0, W_RANDOM)
    if len(candidates) < 4:
        raise ValueError("Mindestens 4 wartende Spieler nötig")
    least = min(c.games for c in candidates)
    # Fairness-Reihenfolge: wenigste Spiele, dann am längsten nicht gespielt, dann Zufall
    tie = {c.player_id: rng.random() for c in candidates}
    order = sorted(candidates, key=lambda c: (c.games, c.last_game, tie[c.player_id]))
    # Nach diesem Spiel hat niemand mehr als `tolerance` Spiele mehr als ein Wartender
    limit = least + max(tolerance, 1) - 1
    fixed: list[Candidate] = []
    if sum(c.games <= limit for c in order) < 4:
        # Zu wenige: die nächste Stufe dazunehmen. Wer darunter liegt, ist fest dabei,
        # der Rest wird aus der neuen Stufe gewählt (nach Stärke, Mixed usw.).
        while sum(c.games <= limit for c in order) < 4:
            limit += 1
        fixed = [c for c in order if c.games < limit]
    optional = [c for c in order if c.games <= limit and c not in fixed]
    optional = optional[:max(MAX_CANDIDATES - len(fixed), 4 - len(fixed))]

    best: Optional[tuple[float, tuple, tuple]] = None
    for rest in itertools.combinations(optional, 4 - len(fixed)):
        group = (*fixed, *rest)
        strengths = [c.strength for c in group]
        base = (W_EXTRA_GAME * sum(c.games - least for c in group)
                + w_spread * (max(strengths) - min(strengths)) ** 2)
        first = group[0]
        for mate in group[1:]:
            team_a = (first, mate)
            team_b = tuple(c for c in group if c is not first and c is not mate)
            same = sum(1 for x, y in (team_a, team_b) if x.gender and x.gender == y.gender)
            balance = (sum(c.strength for c in team_a) - sum(c.strength for c in team_b)) ** 2
            repeats = (partners.get(frozenset((team_a[0].player_id, team_a[1].player_id)), 0)
                       + partners.get(frozenset((team_b[0].player_id, team_b[1].player_id)), 0))
            met = sum(opponents.get(frozenset((x.player_id, y.player_id)), 0) for x in team_a for y in team_b)
            cost = (base + W_SAME_GENDER * same + w_balance * balance + W_PARTNER * repeats
                    + W_OPPONENT * met + rng.random() * noise)
            if best is None or cost < best[0]:
                best = (cost, team_a, team_b)
    _, team_a, team_b = best
    return ((team_a[0].player_id, team_a[1].player_id), (team_b[0].player_id, team_b[1].player_id))
