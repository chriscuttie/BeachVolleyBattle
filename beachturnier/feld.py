"""Feld-Modus: Wer spielt als Nächstes auf dem frei gewordenen Court?

Es gibt keine Runden. Sobald ein Court frei ist, werden aus den wartenden Spielern
vier ausgewählt und in zwei Teams aufgeteilt. Reihenfolge der Ziele (gilt für beide Arten,
"similar" = Spielstärke und "random" = Zufall), so mit der Turnierleitung abgemacht:

0. Fairness (hart): Nach dem Start des Spiels hat niemand mehr als `tolerance` Spiele mehr
   als der Spieler mit den wenigsten (Spiele = fertige + laufende). Standard 2 – der
   Spielraum ist nötig, damit sich Teams (bei 16 Spielern auf 2 Courts) nicht wiederholen.
1. Kein Team zweimal, solange es anders geht (je öfter, desto teurer). Damit gibt es auch
   praktisch nie dieselbe Partie (gleiche zwei Teams) zweimal.
2. Möglichst Mixed-Teams (m+w), sofern Geschlechter erfasst sind. Männerteam gegen
   Frauenteam ist besonders teuer (aber nicht so teuer wie ein wiederholtes Team).
3. Fairness (weich): Wer weniger Spiele hat bzw. länger wartet, kommt bevorzugt dran.
4. Nur "similar": Schweizer System – die vier sollen ähnlich stark sein (Punkte pro Spiel),
   die Teams ausgeglichen; so spielen starke Teams gegen starke. "random": stattdessen Zufall.
5. Möglichst keine wiederholten Gegner.

Endphase (finale=True, Knopf "Ausgleichen"): Ausgleich vor allem anderen – es spielen die,
die am wenigsten Spiele haben, bis alle höchstens 1 Spiel auseinander liegen.

Die Gewichte sind so gewählt, dass jede Stufe die tieferen überwiegt (W_PARTNER >
W_SAME_GENDER * 2 + W_MEN_VS_WOMEN > W_SAME_GENDER > Summe der übrigen Kosten innerhalb
der Fairness-Grenze). Per Simulation geprüft (16 bzw. 14 Spieler auf 2 Courts, 3 Stunden):
keine wiederholten Teams, kaum Teams ohne Mixed, Spielzahlen nach der Endphase höchstens
1 auseinander (Simulation: tools/simulate_feld.py).
"""

from __future__ import annotations

import itertools
import random
from dataclasses import dataclass
from typing import Collection, Optional, Sequence

# Gewichte der Kostenfunktion (kleiner = besser)
W_PARTNER = 1000.0  # pro früherem gemeinsamen Spiel als Team
W_SAME_MATCH = 3000.0  # zusätzlich, wenn es genau diese Partie schon gab
W_SAME_GENDER = 200.0  # pro Team, das nicht mixed ist, obwohl beide Geschlechter erfasst sind
W_MEN_VS_WOMEN = 400.0  # zusätzlich, wenn ein Männerteam gegen ein Frauenteam spielt (total 800)
W_EXTRA_GAME = 10.0  # pro Spiel, das ein ausgewählter Spieler mehr hat als der mit den wenigsten
W_EXTRA_GAME_FINALE = 100000.0  # dasselbe in der Endphase: Ausgleich geht allem vor
W_SPREAD = 4.0  # (Stärke des stärksten - Stärke des schwächsten der vier)²
W_BALANCE = 1.0  # (Teamstärke A - Teamstärke B)²
W_OPPONENT = 2.0  # pro früherer Begegnung zweier Spieler als Gegner
W_RANDOM = 8.0  # mode="random": Zufallsanteil (kleiner als Mixed und Team-Wiederholung)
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
    played: Collection[frozenset] = (),
    least: Optional[int] = None,
    finale: bool = False,
) -> tuple[tuple[str, str], tuple[str, str]]:
    """Zwei Teams aus den wartenden Spielern. partners/opponents: frozenset({p, q}) -> Anzahl,
    played: schon gespielte Partien (matchup_key). least: wenigste Spiele aller anwesenden
    Spieler (auch der gerade spielenden) – Bezug für die Fairness-Grenze. finale: Endphase,
    nur noch Ausgleich (Toleranz 1, Ausgleich vor allen anderen Zielen).

    mode="similar": wie oben beschrieben (ähnlich starke Spieler, ausgeglichene Teams).
    mode="random":  Spielstärke egal – Zufall innerhalb der Fairness-Regeln; keine
                    wiederholten Teams und Mixed gelten weiterhin.
    """
    if mode not in ("similar", "random"):
        raise ValueError("mode muss 'similar' oder 'random' sein")
    if len(candidates) < 4:
        raise ValueError("Mindestens 4 wartende Spieler nötig")
    w_spread, w_balance, noise = (W_SPREAD, W_BALANCE, 1e-6) if mode == "similar" else (0.0, 0.0, W_RANDOM)
    lowest = min(c.games for c in candidates)
    least = lowest if least is None else min(least, lowest)
    if finale:
        tolerance = 1
    # Fairness-Reihenfolge: wenigste Spiele, dann am längsten nicht gespielt, dann Zufall
    tie = {c.player_id: rng.random() for c in candidates}
    order = sorted(candidates, key=lambda c: (c.games, c.last_game, tie[c.player_id]))
    # Nach diesem Spiel hat niemand mehr als `tolerance` Spiele mehr als der mit den wenigsten
    fixed, optional = _pool(order, least + max(tolerance, 1) - 1)
    weights = (w_spread, w_balance, noise, lowest, W_EXTRA_GAME_FINALE if finale else W_EXTRA_GAME)
    return _best(fixed, optional, partners, opponents, played, rng, weights)


def _pool(order: Sequence[Candidate], limit: int) -> tuple[list[Candidate], list[Candidate]]:
    """(fest dabei, Auswahl) für eine Fairness-Grenze. Gibt es zu wenige Spieler bis zur
    Grenze, wird die nächste Stufe dazugenommen: wer darunter liegt, ist fest dabei, der
    Rest wird aus der neuen Stufe gewählt."""
    fixed: list[Candidate] = []
    if sum(c.games <= limit for c in order) < 4:
        while sum(c.games <= limit for c in order) < 4:
            limit += 1
        fixed = [c for c in order if c.games < limit]
    optional = [c for c in order if c.games <= limit and c not in fixed]
    return fixed, optional[:max(MAX_CANDIDATES - len(fixed), 4 - len(fixed))]


def _best(fixed, optional, partners, opponents, played, rng, weights):
    """Günstigste Vierergruppe samt Aufteilung in zwei Teams."""
    w_spread, w_balance, noise, lowest, w_extra = weights
    best: Optional[tuple[float, tuple, tuple]] = None
    for rest in itertools.combinations(optional, 4 - len(fixed)):
        group = (*fixed, *rest)
        strengths = [c.strength for c in group]
        base = (w_extra * sum(c.games - lowest for c in group)
                + w_spread * (max(strengths) - min(strengths)) ** 2)
        first = group[0]
        for mate in group[1:]:
            team_a = (first, mate)
            team_b = tuple(c for c in group if c is not first and c is not mate)
            same = [x.gender if x.gender and x.gender == y.gender else None for x, y in (team_a, team_b)]
            gender_cost = W_SAME_GENDER * sum(g is not None for g in same)
            if same[0] and same[1] and same[0] != same[1]:
                gender_cost += W_MEN_VS_WOMEN
            balance = (sum(c.strength for c in team_a) - sum(c.strength for c in team_b)) ** 2
            repeats = (partners.get(frozenset((team_a[0].player_id, team_a[1].player_id)), 0)
                       + partners.get(frozenset((team_b[0].player_id, team_b[1].player_id)), 0))
            same_match = matchup_key([c.player_id for c in team_a], [c.player_id for c in team_b]) in played
            met = sum(opponents.get(frozenset((x.player_id, y.player_id)), 0) for x in team_a for y in team_b)
            cost = (base + gender_cost + w_balance * balance + W_PARTNER * repeats
                    + W_SAME_MATCH * same_match + W_OPPONENT * met + rng.random() * noise)
            if best is None or cost < best[0]:
                best = (cost, team_a, team_b)
    _, team_a, team_b = best
    return ((team_a[0].player_id, team_a[1].player_id), (team_b[0].player_id, team_b[1].player_id))


def matchup_key(team_a: Sequence[str], team_b: Sequence[str]) -> frozenset:
    """Partie unabhängig von Seite und Reihenfolge: {{a, b}, {c, d}}."""
    return frozenset((frozenset(team_a), frozenset(team_b)))
