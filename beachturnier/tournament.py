"""Turnierlogik: Spieler, Runden, Ergebnisse, Rangliste, Paarungen.

Der Punktestand wird nie gespeichert, sondern immer aus den Runden neu
berechnet. Korrekturen alter Ergebnisse wirken sich deshalb sofort auf die
Rangliste aus (bereits erstellte Paarungen bleiben aber unverändert).
"""

from __future__ import annotations

import random
from collections import Counter
from dataclasses import dataclass, field
from typing import Iterable, Optional, Sequence, Union

from . import feld, pairing
from .models import Match, Player, Result, Round, TeamIds
from .scoring import live_sets_from_text, match_points, parse_result, result_from_set_scores, split_live

ResultInput = Union[Result, str, Sequence[Sequence[int]]]


# Diese Zeichen braucht das Textformat als Trennzeichen (siehe textformat.py)
_NAME_FORBIDDEN = "/+:,#()"
_COURT_FORBIDDEN = ":,#()"
GENDER_ALIASES = {"m": "m", "mann": "m", "männlich": "m", "w": "w", "f": "w", "frau": "w", "weiblich": "w"}
# Gleichgeschlechtliches Team kostet so viel, dass möglichst viele Mixed-Teams immer
# Vorrang haben – vor Rang-Nähe und vor dem Vermeiden wiederholter Partner.
MIXED_PENALTY = 1e9
# Vorrang vor Mixed (Wunsch der Turnierleitung): kein Team zweimal, solange es anders geht,
# und nie dieselbe Partie (gleiche zwei Teams) nochmals.
REPEAT_PARTNER_PENALTY = 1e12
REPEAT_MATCH_PENALTY = 1e15
# Paarung im Runden-Modus: Männerteam gegen Frauenteam vermeiden (vor der Punktnähe)
MEN_VS_WOMEN_PENALTY = 1e6
MODES = ("runden", "feld")


class TournamentError(ValueError):
    pass


@dataclass
class Standing:
    rank: Optional[int]  # None = abwesend (steht ohne Rang am Ende der Liste)
    player_id: str
    name: str
    active: bool
    points: int = 0  # Siege (1 Punkt pro Sieg)
    matches: int = 0
    wins: int = 0
    losses: int = 0
    sets_won: int = 0
    sets_lost: int = 0
    balls_won: int = 0
    balls_lost: int = 0
    byes: int = 0  # Runden ohne Spiel (Freilos-Team oder pausiert) – zählen nicht
    buchholz: int = 0  # Summe der Siege aller bisherigen Gegner (nur Info)
    points_per_game: float = 0.0  # Siegquote = Siege / Spiele ("SCHNITT")
    buchholz_per_game: float = 0.0  # Ø Siegquote der bisherigen Gegner

    @property
    def set_diff(self) -> int:
        return self.sets_won - self.sets_lost

    @property
    def set_ratio(self) -> float:
        """Satzquote: Anteil gewonnener Sätze."""
        total = self.sets_won + self.sets_lost
        return self.sets_won / total if total else 0.0

    @property
    def ball_diff(self) -> int:
        return self.balls_won - self.balls_lost

    def sort_key(self) -> tuple:
        """Siegquote -> Satzquote -> Buchholz (Ø Siegquote der Gegner) -> Balldifferenz.
        Quoten statt Summen: nicht alle haben gleich viele Spiele (Feld-Modus, Freilos,
        Abwesenheit) – wer aussetzt, wird weder belohnt noch bestraft."""
        return (-round(self.points_per_game, 9), -round(self.set_ratio, 9),
                -round(self.buchholz_per_game, 9), -self.ball_diff, self.name.lower())

    def to_dict(self) -> dict:
        return {
            "rank": self.rank,
            "player_id": self.player_id,
            "name": self.name,
            "active": self.active,
            "points": self.points,
            "matches": self.matches,
            "wins": self.wins,
            "losses": self.losses,
            "sets_won": self.sets_won,
            "sets_lost": self.sets_lost,
            "set_diff": self.set_diff,
            "set_ratio": round(self.set_ratio, 3),
            "balls_won": self.balls_won,
            "balls_lost": self.balls_lost,
            "ball_diff": self.ball_diff,
            "byes": self.byes,
            "buchholz": self.buchholz,
            "points_per_game": round(self.points_per_game, 3),
            "buchholz_per_game": round(self.buchholz_per_game, 3),
        }


@dataclass
class TeamStanding:
    """Wertung einer Team-Kombination: nur Partien, die genau diese zwei Spieler
    zusammen gespielt haben. Wie bei den Spielern: Siegquote -> Satzquote -> Balldifferenz."""

    rank: int
    player_ids: TeamIds
    name: str
    points: int = 0
    matches: int = 0
    wins: int = 0
    losses: int = 0
    sets_won: int = 0
    sets_lost: int = 0
    balls_won: int = 0
    balls_lost: int = 0

    @property
    def set_diff(self) -> int:
        return self.sets_won - self.sets_lost

    @property
    def ball_diff(self) -> int:
        return self.balls_won - self.balls_lost

    @property
    def points_per_game(self) -> float:
        return self.points / self.matches if self.matches else 0.0

    @property
    def set_ratio(self) -> float:
        total = self.sets_won + self.sets_lost
        return self.sets_won / total if total else 0.0

    def sort_key(self) -> tuple:
        return (-round(self.points_per_game, 9), -round(self.set_ratio, 9), -self.ball_diff,
                -self.matches, self.name.lower())

    def to_dict(self) -> dict:
        return {
            "rank": self.rank,
            "player_ids": list(self.player_ids),
            "name": self.name,
            "points": self.points,
            "points_per_game": round(self.points_per_game, 3),
            "set_ratio": round(self.set_ratio, 3),
            "matches": self.matches,
            "wins": self.wins,
            "losses": self.losses,
            "sets_won": self.sets_won,
            "sets_lost": self.sets_lost,
            "set_diff": self.set_diff,
            "balls_won": self.balls_won,
            "balls_lost": self.balls_lost,
            "ball_diff": self.ball_diff,
        }


@dataclass
class _History:
    """Wer hat mit/gegen wen gespielt (über alle abgeschlossenen Partien)."""

    opponents: Counter = field(default_factory=Counter)  # frozenset({p, q}) -> Anzahl
    partners: Counter = field(default_factory=Counter)  # frozenset({p, q}) -> Anzahl
    matchups: Counter = field(default_factory=Counter)  # {{a, b}, {c, d}} -> Anzahl

    def times_opposed(self, team_a: Iterable[str], team_b: Iterable[str]) -> int:
        return sum(self.opponents[frozenset((p, q))] for p in team_a for q in team_b)


class Tournament:
    def __init__(
        self,
        name: str = "Beachturnier",
        bye_points: int = 2,
        rematch_penalty: float = 10.0,
        partner_penalty: float = 100.0,
        game_tolerance: int = 2,
    ):
        """
        bye_points: veraltet (Freilos zählt nicht mehr), nur noch für alte Dateien akzeptiert
            (Freilos-Team bei ungerader Teamzahl oder aktiver Spieler ohne Team).
        rematch_penalty: Strafkosten pro früherer Begegnung zweier Spieler als
            Gegner. Zum Vergleich: Punktdifferenz d zwischen zwei Teams kostet d².
        partner_penalty: Strafkosten für wiederholte Partner (nur Team-Vorschlag).
        game_tolerance: Feld-Modus – wie viele Spiele jemand nach dem Start eines Spiels
            höchstens mehr haben darf als der Spieler mit den wenigsten (Standard 2).
        """
        self.name = name
        self.bye_points = bye_points
        self.rematch_penalty = rematch_penalty
        self.partner_penalty = partner_penalty
        self.players: dict[str, Player] = {}
        self.rounds: list[Round] = []
        self._next_player_no = 1
        # Vorhandene Courts (Namen). Leer = jede Partie bekommt ihren eigenen Court.
        # Gibt es weniger Courts als Partien, teilen sich Partien einen Court (Zuteilung zufällig).
        self.courts: list[str] = []
        self.rng = random.Random()
        # Turniermodus: "runden" (Schweizer System in Runden) oder "feld" (keine Runden:
        # jeder frei gewordene Court bekommt sofort das nächste Spiel, siehe feld.py)
        self.mode = "runden"
        self.games: list[Match] = []  # Feld-Modus: alle Spiele in Startreihenfolge
        self.game_tolerance = game_tolerance
        self.closed = False  # Feld-Modus: Schluss – keine neuen Spiele mehr
        # Feld-Modus: Endphase – nur noch Ausgleichsspiele, bis alle höchstens 1 Spiel
        # auseinander liegen; danach keine neuen Spiele mehr
        self.finale = False

    # ------------------------------------------------------------------ Spieler

    def add_player(self, name: str) -> Player:
        name = self._check_name(name)
        player = Player(id=f"p{self._next_player_no}", name=name)
        self._next_player_no += 1
        self.players[player.id] = player
        return player

    def rename_player(self, player_id: str, name: str) -> None:
        player = self._player(player_id)
        player.name = self._check_name(name, ignore=player_id)

    def _check_name(self, name: str, ignore: Optional[str] = None) -> str:
        name = " ".join(name.split())
        if not name:
            raise TournamentError("Name darf nicht leer sein")
        bad = set(name) & set(_NAME_FORBIDDEN)
        if bad or "vs" in name.lower().split():
            shown = "".join(sorted(bad)) or "vs"
            raise TournamentError(f"Name {name!r} enthält unerlaubte Zeichen ({shown})")
        if any(p.name.lower() == name.lower() for pid, p in self.players.items() if pid != ignore):
            raise TournamentError(f"Spieler {name!r} existiert bereits")
        return name

    def set_gender(self, player_id: str, gender: Optional[str]) -> None:
        """Geschlecht für Mixed-Teams: "m", "w" oder None (unbekannt)."""
        gender = (gender or "").strip().lower() or None
        gender = GENDER_ALIASES.get(gender, gender) if gender else None
        if gender not in (None, "m", "w"):
            raise TournamentError("Geschlecht muss 'm' oder 'w' sein")
        self._player(player_id).gender = gender

    def set_active(self, player_id: str, active: bool) -> None:
        """Abwesende Spieler deaktivieren: sie bekommen kein Freilos und keine Punkte."""
        self._player(player_id).active = active

    # ------------------------------------------------------------------ Courts

    def set_courts(self, names: Sequence[str]) -> None:
        """Court-Liste festlegen. Offene Partien der aktuellen Runde auf einem
        nicht (mehr) vorhandenen Court werden neu zugeteilt."""
        courts: list[str] = []
        for raw in names:
            name = " ".join(str(raw).split())
            if not name:
                continue
            bad = set(name) & set(_COURT_FORBIDDEN)
            if bad:
                shown = " ".join(sorted(bad))
                raise TournamentError(f"Court-Name {name!r} enthält unerlaubte Zeichen ({shown})")
            if any(c.lower() == name.lower() for c in courts):
                raise TournamentError(f"Court {name!r} ist doppelt aufgeführt")
            courts.append(name)
        self.courts = courts
        rnd = self.current_round
        if rnd and not rnd.finished:
            self._assign_courts(rnd.matches)

    def set_match_court(self, match_id: str, court_name: str) -> Match:
        """Eine Partie von Hand auf einen bestimmten Court legen."""
        match = self.match(match_id)
        court = self._court(court_name)
        if match in self.games and not match.finished and court not in self.free_courts() and court != match.court_name:
            raise TournamentError(f"Auf {court} läuft schon ein Spiel")
        match.court_name = court
        return match

    def court_turns(self, rnd: Round) -> dict[str, tuple[int, int]]:
        """Partie-ID -> (Reihenfolge auf ihrem Court, Anzahl Partien auf dem Court)."""
        out: dict[str, tuple[int, int]] = {}
        by_court: dict[str, list[Match]] = {}
        for m in sorted(rnd.matches, key=lambda m: m.court):
            if m.court_name:
                by_court.setdefault(m.court_name.lower(), []).append(m)
        for ms in by_court.values():
            for i, m in enumerate(ms, start=1):
                out[m.id] = (i, len(ms))
        return out

    def _assign_courts(self, matches: Sequence[Match]) -> None:
        """Partien ohne (gültigen) Court gleichmässig auf die Courts verteilen.

        Reichen die Courts, bekommt die stärkste Partie den ersten Court usw.
        Sonst wird zufällig verteilt – jede Partie kommt auf einen der Courts
        mit den wenigsten Partien, so dass sich die Last gleichmässig verteilt.
        """
        if not self.courts:
            for m in matches:
                m.court_name = None
            return
        known = {c.lower(): c for c in self.courts}
        load = {c: 0 for c in self.courts}
        todo = []
        for m in sorted(matches, key=lambda m: m.court):
            c = known.get((m.court_name or "").lower())
            if c:
                m.court_name = c
                load[c] += 1
            else:
                todo.append(m)
        shuffle = len(matches) > len(self.courts)
        for m in todo:
            least = min(load.values())
            choices = [c for c in self.courts if load[c] == least]
            c = self.rng.choice(choices) if shuffle else choices[0]
            m.court_name = c
            load[c] += 1

    def remove_player(self, player_id: str) -> None:
        """Nur möglich, solange der Spieler in keiner Runde vorkommt (sonst deaktivieren)."""
        self._player(player_id)
        if any(player_id in self._players_in_round(r) for r in self.rounds) or any(
                player_id in m.team_a + m.team_b for m in self.games):
            raise TournamentError("Spieler hat bereits gespielt – bitte deaktivieren statt löschen")
        del self.players[player_id]

    def active_players(self) -> list[Player]:
        return [p for p in self.players.values() if p.active]

    # ------------------------------------------------------------------ Runden

    @property
    def current_round(self) -> Optional[Round]:
        return self.rounds[-1] if self.rounds else None

    def start_round(self, teams: Sequence[Sequence[str]]) -> Round:
        """Neue Runde mit den vom Turnierleiter festgelegten Teams starten.

        Das System paart die Teams nach Schweizer System (Teams mit ähnlicher
        Punktzahl gegeneinander, Wiederholungsbegegnungen werden vermieden, eine
        identische Partie – gleiche zwei Teams – nur, wenn es gar nicht anders geht,
        Männerteam gegen Frauenteam nur, wenn es nicht anders geht)
        und weist die Courts zu (Court 1 = stärkste Partie).
        """
        if self.mode == "feld":
            raise TournamentError("Im Feld-Modus gibt es keine Runden – Spiele über die Courts starten")
        if self.current_round and not self.current_round.finished:
            raise TournamentError(f"Runde {self.current_round.number} ist noch nicht abgeschlossen")
        team_list = self._validate_teams(teams)
        if len(team_list) < 2:
            raise TournamentError("Mindestens zwei Teams nötig")

        standings = {s.player_id: s for s in self.standings()}
        history = self._history()

        # Teamstärke für die Paarung: Siegquoten auf der Skala "Punkte nach N Runden"
        # (0–3 pro Runde wie früher), damit Abstände und Strafen im gleichen Verhältnis bleiben.
        # Wer noch nie gespielt hat, zählt als Mittelfeld (0.5).
        scale = 3 * sum(1 for r in self.rounds if r.finished)

        def quote(s: Standing) -> float:
            return (s.points + 0.5) / (s.matches + 1)

        def strength(team: TeamIds) -> tuple:
            a, b = standings[team[0]], standings[team[1]]
            return (
                scale * (quote(a) + quote(b)) if scale else 0.0,
                a.set_ratio + b.set_ratio,
                a.buchholz_per_game + b.buchholz_per_game,
                a.ball_diff + b.ball_diff,
            )

        # Stabile Sortierung: bei Gleichstand (z.B. Runde 1) bleibt die Eingabereihenfolge
        ranked = sorted(team_list, key=strength, reverse=True)

        bye_team: Optional[TeamIds] = None
        if len(ranked) % 2:
            idx = pairing.pick_sit_out(ranked, lambda t: standings[t[0]].byes + standings[t[1]].byes)
            bye_team = ranked.pop(idx)

        points = [strength(t)[0] for t in ranked]
        team_gender = [self._team_gender(t) for t in ranked]

        def cost(i: int, j: int) -> float:
            men_vs_women = {team_gender[i], team_gender[j]} == {"m", "w"}
            return (
                (points[i] - points[j]) ** 2
                + MEN_VS_WOMEN_PENALTY * men_vs_women
                + self.rematch_penalty * history.times_opposed(ranked[i], ranked[j])
                + REPEAT_MATCH_PENALTY * history.matchups[frozenset((frozenset(ranked[i]), frozenset(ranked[j])))]
                + 1e-4 * abs(i - j)  # Tie-Break: in der Rangliste benachbarte Teams bevorzugen
            )

        pairs = pairing.min_cost_matching(len(ranked), cost)  # nach bestem Team sortiert
        number = len(self.rounds) + 1
        rnd = self._build_round(number, [(ranked[i], ranked[j]) for i, j in pairs], bye_team)
        self.rounds.append(rnd)
        return rnd

    def set_pairings(
        self,
        pairings: Sequence[Sequence[Sequence[str]]],
        bye_team: Optional[Sequence[str]] = None,
        force: bool = False,
    ) -> Round:
        """Paarungen der aktuellen Runde von Hand übersteuern.

        pairings: Liste von (team_a, team_b) in Court-Reihenfolge, z.B.
            [(("p1", "p2"), ("p3", "p4")), (("p5", "p6"), ("p7", "p8"))].
            Die Teams dürfen dabei auch neu zusammengesetzt werden.
        bye_team: optional ein Team mit Freilos.

        Partien, die unverändert bleiben (gleiche zwei Teams), behalten ihr
        Ergebnis – auch wenn sie den Court wechseln. Würde ein bereits
        eingetragenes Ergebnis wegfallen, ist force=True nötig.
        """
        rnd = self.current_round
        if rnd is None:
            raise TournamentError("Es gibt keine Runde")
        for pair in pairings:
            if len(pair) != 2:
                raise TournamentError(f"Paarung {pair!r} muss genau zwei Teams haben")
        flat = [team for pair in pairings for team in pair] + ([bye_team] if bye_team else [])
        teams = self._validate_teams(flat)
        if not pairings:
            raise TournamentError("Mindestens eine Partie nötig")
        new_pairs = [(teams[2 * k], teams[2 * k + 1]) for k in range(len(pairings))]
        new = self._build_round(rnd.number, new_pairs, teams[-1] if bye_team else None, rnd.matches)

        old_results = {_matchup_key(m): m for m in rnd.matches if m.result or m.live}
        for m in new.matches:
            old = old_results.pop(_matchup_key(m), None)
            if old:
                same_side = frozenset(old.team_a) == frozenset(m.team_a)
                r = old.result
                if r:
                    m.result = r if same_side else Result(r.sets_b, r.sets_a, _flip(r.set_scores))
                if old.live:
                    m.live = old.live if same_side else _flip(old.live)
        if old_results and not force:
            lost = ", ".join(m.id for m in old_results.values())
            raise TournamentError(f"Ergebnisse von {lost} würden verloren gehen – force=True verwenden")

        new.manual = True
        self.rounds[-1] = new
        return new

    def swap_teams(self, match_a: str, side_a: str, match_b: str, side_b: str, force: bool = False) -> Round:
        """Zwei Teams der aktuellen Runde tauschen (z.B. für Drag & Drop im UI).

        match_*: Partie-ID oder "bye" für das Freilos-Team; side_*: "a" oder "b"
        (bei "bye" ignoriert).
        """
        rnd = self.current_round
        if rnd is None:
            raise TournamentError("Es gibt keine Runde")
        slots = [[m.team_a, m.team_b] for m in rnd.matches]
        bye = [rnd.bye_team]
        ids = [m.id for m in rnd.matches]

        def ref(match_id: str, side: str) -> tuple[list, int]:
            if match_id == "bye":
                if rnd.bye_team is None:
                    raise TournamentError("Diese Runde hat kein Freilos-Team")
                return bye, 0
            if side not in ("a", "b"):
                raise TournamentError("side muss 'a' oder 'b' sein")
            if match_id not in ids:
                raise TournamentError(f"Partie {match_id!r} gehört nicht zur aktuellen Runde")
            return slots[ids.index(match_id)], 0 if side == "a" else 1

        (la, ia), (lb, ib) = ref(match_a, side_a), ref(match_b, side_b)
        la[ia], lb[ib] = lb[ib], la[ia]
        for a, b in slots:
            if frozenset(a) == frozenset(b):
                raise TournamentError("Ein Team kann nicht gegen sich selbst spielen")
        return self.set_pairings([tuple(s) for s in slots], bye[0], force=force)

    def cancel_round(self, force: bool = False) -> Round:
        """Letzte Runde verwerfen (z.B. um die Teams neu festzulegen)."""
        rnd = self.current_round
        if rnd is None:
            raise TournamentError("Es gibt keine Runde")
        if not force and any(m.finished for m in rnd.matches):
            raise TournamentError("Runde hat bereits Ergebnisse – mit force=True trotzdem verwerfen")
        return self.rounds.pop()

    # ------------------------------------------------------------------ Feld-Modus

    def set_mode(self, mode: str) -> None:
        """Turniermodus wechseln – nur solange noch nichts gespielt wurde."""
        if mode not in MODES:
            raise TournamentError(f"Modus muss {' oder '.join(MODES)} sein")
        if mode != self.mode and (self.rounds or self.games):
            raise TournamentError("Der Modus kann nur vor dem ersten Spiel bzw. der ersten Runde geändert werden")
        self.mode = mode

    def open_games(self) -> list[Match]:
        """Feld-Modus: laufende Spiele (ohne Endresultat)."""
        return [m for m in self.games if not m.finished]

    def free_courts(self) -> list[str]:
        busy = {(m.court_name or "").lower() for m in self.open_games()}
        return [c for c in self.courts if c.lower() not in busy]

    def games_played(self) -> dict[str, int]:
        """Feld-Modus: Spiele pro Spieler (fertige + laufende)."""
        count = {pid: 0 for pid in self.players}
        for m in self.games:
            for pid in m.team_a + m.team_b:
                count[pid] = count.get(pid, 0) + 1
        return count

    def waiting_players(self) -> list[Player]:
        """Feld-Modus: aktive Spieler, die gerade nicht spielen – in der Reihenfolge, in der
        sie (ohne Stärke-Überlegungen) drankämen: wenigste Spiele, am längsten nicht gespielt."""
        playing = {pid for m in self.open_games() for pid in m.team_a + m.team_b}
        count, last = self.games_played(), self._last_game()
        waiting = [p for p in self.active_players() if p.id not in playing]
        return sorted(waiting, key=lambda p: (count[p.id], last.get(p.id, 0)))

    def suggest_game(self, mode: str = "similar", exclude: Sequence[str] = ()) -> tuple[TeamIds, TeamIds]:
        """Feld-Modus: Vorschlag für das nächste Spiel (wird noch nicht angesetzt).

        mode="similar": ähnlich starke Spieler (Schweizer System), "random": Zufall – beides
        innerhalb der Fairness-Regeln (siehe feld.py). exclude: Spieler, die schon in einem
        anderen Vorschlag stehen (z.B. von Hand für einen zweiten freien Court).
        """
        return self.suggest_games(1, mode, exclude)[0]

    def suggest_games(self, count: int, mode: str = "similar",
                      exclude: Sequence[str] = ()) -> list[tuple[TeamIds, TeamIds]]:
        """Feld-Modus: Vorschläge für `count` gleichzeitig freie Courts, gemeinsam berechnet
        (die beste Kombination statt Court für Court). Ändert nichts. Bei zu
        wenigen Wartenden bzw. in der Endphase kann es weniger Vorschläge geben."""
        if self.mode != "feld":
            raise TournamentError("Nur im Feld-Modus")
        if mode not in ("similar", "random"):
            raise TournamentError("mode muss 'similar' oder 'random' sein")
        exclude = set(exclude)
        waiting = [p for p in self.waiting_players() if p.id not in exclude]
        if len(waiting) < 4:
            raise TournamentError(f"Zu wenige wartende Spieler ({len(waiting)} von 4)")
        counts, last = self.effective_games(), self._last_game()
        if self.finale:
            status = self.finale_status()
            if status["done"]:
                raise TournamentError("Ausgeglichen – in der Endphase gibt es keine neuen Spiele mehr")
            if not any(counts[p.id] <= status["max"] - 2 for p in waiting):
                raise TournamentError("Ausgleich: Wer noch ein Spiel braucht, spielt gerade – "
                                      "warten, bis ein Court frei wird")
            count = min(count, max(1, status["games"]))
        standings = {s.player_id: s for s in self.standings()}

        def candidate(p: Player) -> feld.Candidate:
            return feld.Candidate(p.id, counts[p.id], standings[p.id].points, standings[p.id].matches,
                                  last.get(p.id, 0), p.gender)

        history = self._history(include_open=True)
        return feld.pick_games([candidate(p) for p in waiting], count, self.game_tolerance,
                               history.partners, history.opponents, self.rng, mode=mode,
                               played=history.matchups, least=min(counts.values()),
                               finale=self.finale)

    def effective_games(self) -> dict[str, int]:
        """Feld-Modus: Spielzahl (fertige + laufende) der anwesenden Spieler, wie sie für die
        Fairness zählt. Wer später kommt (oder lange abwesend war), zählt mit mindestens
        Median - Spielraum (game_tolerance): Er bekommt Vorrang, aber keine Spiele
        "nachgeliefert" – sonst müsste er pausenlos durchspielen. Für alle anderen ändert
        das nichts (sie liegen nie mehr als den Spielraum unter dem Median)."""
        count = self.games_played()
        active = [p.id for p in self.active_players()]
        if not active:
            return {}
        ordered = sorted(count[pid] for pid in active)
        floor = ordered[len(ordered) // 2] - max(self.game_tolerance, 1)
        return {pid: max(count[pid], floor) for pid in active}

    def finale_status(self) -> dict:
        """Feld-Modus: Stand des Ausgleichs. min/max: wenigste/meiste Spiele (inkl. laufender,
        nur Anwesende), done: höchstens 1 Spiel Unterschied, games: grob geschätzt, wie viele
        Spiele es noch braucht, bis alle höchstens 1 Spiel auseinander liegen."""
        counts = self.effective_games()
        if not counts:
            return {"active": self.finale, "done": True, "min": 0, "max": 0, "games": 0}
        low, high = min(counts.values()), max(counts.values())
        missing = sum(max(0, high - 1 - c) for c in counts.values())
        return {"active": self.finale, "done": high - low <= 1, "min": low, "max": high,
                "games": -(-missing // 4)}

    @property
    def no_new_games(self) -> bool:
        """Feld-Modus: Schluss gedrückt oder Endphase abgeschlossen."""
        return self.closed or (self.finale and self.finale_status()["done"])

    def set_finale(self, finale: bool) -> None:
        """Feld-Modus: Endphase ein/aus (Knopf "Ausgleichen & Schluss")."""
        if self.mode != "feld":
            raise TournamentError("Nur im Feld-Modus")
        self.finale = bool(finale)

    def check_game(self, team_a: Sequence[str], team_b: Sequence[str]) -> dict:
        """Feld-Modus: Hinweise zu einem (evtl. von Hand geänderten) Spiel, ändert nichts.

        Rückgabe {"same_match": "S3" oder None, "repeated_teams": [[p, q, Anzahl], ...],
        "not_mixed": [[p, q], ...]}.
        """
        key = feld.matchup_key(team_a, team_b)
        same = next((m.id for r in [*self.rounds, Round(number=0, matches=self.games)]
                     for m in r.matches if _matchup_key(m) == key), None)
        repeated = self.repeated_partners([team_a, team_b], include_open=True)
        gender = {pid: self._player(pid).gender for pid in [*team_a, *team_b]}
        not_mixed = [list(team) for team in (team_a, team_b)
                     if gender[team[0]] and gender[team[0]] == gender[team[1]]]
        return {"same_match": same, "repeated_teams": repeated, "not_mixed": not_mixed}

    def repeated_partners(self, teams: Sequence[Sequence[str]], include_open: bool = False) -> list[list]:
        """Teams, die schon zusammen gespielt haben: [[p, q, Anzahl], ...] (ändert nichts)."""
        partners = self._history(include_open=include_open).partners
        return [[*team, partners[frozenset(team)]] for team in teams if partners[frozenset(team)]]

    def start_game(self, court_name: str, team_a: Sequence[str], team_b: Sequence[str],
                   force: bool = False) -> Match:
        """Feld-Modus: Spiel mit diesen Teams auf einem freien Court ansetzen (Vorschlag
        übernommen oder von Hand zusammengestellt). Eine schon gespielte Partie (gleiche zwei
        Teams) wird abgelehnt, ausser mit force=True."""
        if self.mode != "feld":
            raise TournamentError("Nur im Feld-Modus")
        court = self._court(court_name)
        if court not in self.free_courts():
            raise TournamentError(f"Auf {court} läuft noch ein Spiel")
        a, b = self._validate_teams([team_a, team_b])
        playing = {pid: m for m in self.open_games() for pid in m.team_a + m.team_b}
        for pid in a + b:
            if pid in playing:
                raise TournamentError(f"{self.players[pid].name} spielt gerade (Spiel {playing[pid].court})")
        same = self.check_game(a, b)["same_match"]
        if same and not force:
            label = f"Spiel {same[1:]}" if same.startswith("S") else same
            raise TournamentError(f"Diese Partie gab es schon ({label}) – andere Teams wählen")
        number = max((m.court for m in self.games), default=0) + 1
        match = Match(id=f"S{number}", court=number, team_a=a, team_b=b, court_name=court)
        self.games.append(match)
        return match

    def next_game(self, court_name: str, mode: str = "similar") -> Match:
        """Feld-Modus: nächstes Spiel für einen freien Court vorschlagen und gleich ansetzen."""
        if self.mode != "feld":
            raise TournamentError("Nur im Feld-Modus")
        court = self._court(court_name)
        if court not in self.free_courts():
            raise TournamentError(f"Auf {court} läuft noch ein Spiel")
        return self.start_game(court, *self.suggest_game(mode))

    def start_games(self, mode: str = "similar") -> list[Match]:
        """Feld-Modus: alle freien Courts belegen (z.B. zu Beginn), ohne Vorschau."""
        if not self.courts:
            raise TournamentError("Bitte zuerst die Courts eintragen")
        free = self.free_courts()
        if not free:
            raise TournamentError("Kein freier Court")
        games = self.suggest_games(len(free), mode)  # gemeinsam berechnet
        started = [self.start_game(court, a, b) for court, (a, b) in zip(free, games)]
        if not started:
            raise TournamentError("Kein freier Court oder zu wenige wartende Spieler")
        return started

    def cancel_game(self, match_id: str, force: bool = False) -> Match:
        """Feld-Modus: ein noch nicht beendetes Spiel streichen (z.B. jemand fehlt)."""
        match = self.match(match_id)
        if match not in self.games:
            raise TournamentError(f"{match_id} ist kein Spiel im Feld-Modus")
        if match.result:
            raise TournamentError("Spiel hat schon ein Resultat – zuerst das Resultat löschen")
        if match.live and not force:
            raise TournamentError("Spiel hat einen Zwischenstand – mit force=True trotzdem streichen")
        self.games.remove(match)
        return match

    def set_closed(self, closed: bool) -> None:
        """Feld-Modus: Schluss – nach einem Resultat wird kein neues Spiel mehr angesetzt."""
        self.closed = bool(closed)

    def _team_gender(self, team: Sequence[str]) -> Optional[str]:
        """"m" bzw. "w", wenn beide Spieler dieses Geschlecht haben (kein Mixed-Team), sonst None."""
        a, b = (self.players[pid].gender for pid in team)
        return a if a and a == b else None

    def _court(self, name: str) -> str:
        for c in self.courts:
            if c.lower() == " ".join(name.split()).lower():
                return c
        raise TournamentError(f"Court {name!r} gibt es nicht")

    def _last_game(self) -> dict[str, int]:
        last: dict[str, int] = {}
        for m in self.games:
            for pid in m.team_a + m.team_b:
                last[pid] = max(last.get(pid, 0), m.court)
        return last

    def record_result(self, match_id: str, result: ResultInput) -> Match:
        """Ergebnis eintragen oder korrigieren (aus Sicht von team_a).

        Immer mit Satzresultaten: "21:18 17:21 15:12" oder [(21, 18), (17, 21), (15, 12)].
        Geprüft wird nach Beachvolleyball-Regeln (siehe scoring.py).
        Feld-Modus: Damit ist der Court frei; das nächste Spiel setzt next_game() bzw.
        start_game() an (das Admin-Tool zeigt vorher einen Vorschlag).
        """
        match = self.match(match_id)
        if isinstance(result, str):
            text, live = split_live(result)
            if live:  # Zwischenstand, z.B. "21:18 läuft"
                match.result = None
                match.live = live_sets_from_text(text) or None
                return match
        match.result = _to_result(result)
        match.live = None
        return match

    def clear_result(self, match_id: str) -> Match:
        match = self.match(match_id)
        match.result = None
        match.live = None
        return match

    def match(self, match_id: str) -> Match:
        for rnd in self.rounds:
            for m in rnd.matches:
                if m.id == match_id:
                    return m
        for m in self.games:
            if m.id == match_id:
                return m
        raise TournamentError(f"Partie {match_id!r} existiert nicht")

    # ------------------------------------------------------------------ Auswertung

    def standings(self, before_round: Optional[int] = None) -> list[Standing]:
        """Rangliste. before_round=N: Stand vor Runde N (nur Runden 1..N-1).

        Beide Modi: Siegquote -> Satzquote -> Buchholz (Ø Siegquote der Gegner) ->
        Balldifferenz. Freilos/Pause zählen nicht (weder Sieg noch Spiel).
        """
        rounds = self.rounds if before_round is None else self.rounds[: max(before_round - 1, 0)]
        stats = {
            pid: Standing(rank=0, player_id=pid, name=p.name, active=p.active)
            for pid, p in self.players.items()
        }
        opponents_of: dict[str, list[str]] = {pid: [] for pid in self.players}

        def add_match(m: Match) -> None:
            r = m.result
            pts_a, pts_b = match_points(r)
            for team, opp, pts, s_won, s_lost, b_won, b_lost in (
                (m.team_a, m.team_b, pts_a, r.sets_a, r.sets_b, r.balls_a, r.balls_b),
                (m.team_b, m.team_a, pts_b, r.sets_b, r.sets_a, r.balls_b, r.balls_a),
            ):
                for pid in team:
                    s = stats[pid]
                    s.points += pts
                    s.matches += 1
                    s.wins += s_won > s_lost
                    s.losses += s_won < s_lost
                    s.sets_won += s_won
                    s.sets_lost += s_lost
                    s.balls_won += b_won
                    s.balls_lost += b_lost
                    opponents_of[pid].extend(opp)

        for rnd in rounds:
            for pid in rnd.sitting_out:
                if pid in stats:
                    stats[pid].byes += 1
            for m in rnd.matches:
                if m.result:
                    add_match(m)
        for m in self.games:
            if m.result:
                add_match(m)

        for s in stats.values():
            s.points_per_game = s.points / s.matches if s.matches else 0.0
        for pid, opps in opponents_of.items():
            stats[pid].buchholz = sum(stats[o].points for o in opps if o in stats)
            known = [stats[o].points_per_game for o in opps if o in stats]
            stats[pid].buchholz_per_game = sum(known) / len(known) if known else 0.0

        key = Standing.sort_key
        # Anwesende mit Rang, Abwesende ohne Rang (None) am Ende – unter sich gleich sortiert
        ordered = sorted((s for s in stats.values() if s.active), key=key)
        for i, s in enumerate(ordered):
            # Gleicher Rang bei komplett identischen Wertungen
            same = i > 0 and key(s)[:-1] == key(ordered[i - 1])[:-1]
            s.rank = ordered[i - 1].rank if same else i + 1
        absent = sorted((s for s in stats.values() if not s.active), key=key)
        for s in absent:
            s.rank = None
        return ordered + absent

    def team_standings(self) -> list[TeamStanding]:
        """Rangliste der Team-Kombinationen, die mindestens eine Partie mit
        Resultat zusammen gespielt haben (Reihenfolge der Spieler egal)."""
        teams: dict[frozenset, TeamStanding] = {}
        for rnd in [*self.rounds, Round(number=0, matches=self.games)]:
            for m in rnd.matches:
                if not m.result:
                    continue
                r = m.result
                pts_a, pts_b = match_points(r)
                for team, pts, s_won, s_lost, b_won, b_lost in (
                    (m.team_a, pts_a, r.sets_a, r.sets_b, r.balls_a, r.balls_b),
                    (m.team_b, pts_b, r.sets_b, r.sets_a, r.balls_b, r.balls_a),
                ):
                    key = frozenset(team)
                    if key not in teams:
                        ids = tuple(sorted(team, key=lambda pid: self.players[pid].name.lower()))
                        name = " / ".join(self.players[pid].name for pid in ids)
                        teams[key] = TeamStanding(rank=0, player_ids=ids, name=name)
                    ts = teams[key]
                    ts.points += pts
                    ts.matches += 1
                    ts.wins += s_won > s_lost
                    ts.losses += s_won < s_lost
                    ts.sets_won += s_won
                    ts.sets_lost += s_lost
                    ts.balls_won += b_won
                    ts.balls_lost += b_lost

        ordered = sorted(teams.values(), key=TeamStanding.sort_key)
        for i, ts in enumerate(ordered):
            same = i > 0 and ts.sort_key()[:-1] == ordered[i - 1].sort_key()[:-1]
            ts.rank = ordered[i - 1].rank if same else i + 1
        return ordered

    def suggest_teams(
        self,
        player_ids: Optional[Sequence[str]] = None,
        mode: str = "similar",
        seed: Optional[int] = None,
    ) -> tuple[list[TeamIds], list[str]]:
        """Optionaler Vorschlag für die Teams der nächsten Runde.

        mode="similar":  Spieler mit ähnlichem Rang zusammen (1+2, 3+4, ...)
        mode="balanced": Stark mit schwach (1+n, 2+(n-1), ...)
        mode="random":   Zufällig (z.B. für Runde 1), optional mit seed
        Zuerst keine wiederholten Teams (solange es geht), dann Mixed: Sind Geschlechter
        erfasst, entstehen so viele Mixed-Teams (m+w) wie möglich; erst danach zählt der
        Rang. Spieler ohne Angabe passen zu allen. Bei ungerader Anzahl pausiert
        der Spieler, der bisher am seltensten ausgesetzt hat; bei Gleichstand bevorzugt
        aus dem Geschlecht, das in der Überzahl ist (damit kein Mixed-Team verloren geht),
        dann der Rangletzte.
        Rückgabe: (teams, pausierende Spieler).
        """
        if mode not in ("similar", "balanced", "random"):
            raise TournamentError("mode muss 'similar', 'balanced' oder 'random' sein")
        ids = set(player_ids) if player_ids is not None else {p.id for p in self.active_players()}
        for pid in ids:
            self._player(pid)
        ranked = [s for s in self.standings() if s.player_id in ids]
        resting: list[str] = []
        gender = {pid: self.players[pid].gender for pid in ids}
        if len(ranked) % 2:
            males = sum(gender[x.player_id] == "m" for x in ranked)
            females = sum(gender[x.player_id] == "w" for x in ranked)
            surplus = "m" if males > females else "w" if females > males else None
            idx = pairing.pick_sit_out(
                ranked, lambda s: (s.byes, 0 if surplus and gender[s.player_id] == surplus else 1))
            resting.append(ranked.pop(idx).player_id)
        if mode == "random":
            random.Random(seed).shuffle(ranked)

        history = self._history()
        n = len(ranked)

        def cost(i: int, j: int) -> float:
            rank_cost = (i + j - (n - 1)) ** 2 if mode == "balanced" else (i - j) ** 2
            a, b = ranked[i].player_id, ranked[j].player_id
            repeats = history.partners[frozenset((a, b))]
            same = gender[a] is not None and gender[a] == gender[b]
            return (rank_cost + (self.partner_penalty + REPEAT_PARTNER_PENALTY) * repeats
                    + (MIXED_PENALTY if same else 0))

        teams = [
            (ranked[i].player_id, ranked[j].player_id) for i, j in pairing.min_cost_matching(n, cost)
        ]
        return teams, resting

    # ------------------------------------------------------------------ Serialisierung

    def to_dict(self) -> dict:
        return {
            "version": 1,
            "name": self.name,
            "settings": {
                "rematch_penalty": self.rematch_penalty,
                "partner_penalty": self.partner_penalty,
                "game_tolerance": self.game_tolerance,
            },
            "mode": self.mode,
            "courts": self.courts,
            "closed": self.closed,
            "finale": self.finale,
            "next_player_no": self._next_player_no,
            "players": [p.to_dict() for p in self.players.values()],
            "rounds": [r.to_dict() for r in self.rounds],
            "games": [m.to_dict() for m in self.games],
        }

    @classmethod
    def from_dict(cls, d: dict) -> "Tournament":
        t = cls(name=d["name"], **d.get("settings", {}))
        t.players = {p["id"]: Player.from_dict(p) for p in d["players"]}
        t.rounds = [Round.from_dict(r) for r in d["rounds"]]
        t.mode = d.get("mode", "runden")
        t.courts = list(d.get("courts", []))
        t.closed = d.get("closed", False)
        t.finale = d.get("finale", False)
        t.games = [Match.from_dict(m) for m in d.get("games", [])]
        t._next_player_no = d.get("next_player_no", len(t.players) + 1)
        return t

    # ------------------------------------------------------------------ intern

    def _player(self, player_id: str) -> Player:
        try:
            return self.players[player_id]
        except KeyError:
            raise TournamentError(f"Spieler {player_id!r} existiert nicht") from None

    def _validate_teams(self, teams: Sequence[Sequence[str]]) -> list[TeamIds]:
        seen: set[str] = set()
        result: list[TeamIds] = []
        for team in teams:
            if len(team) != 2:
                raise TournamentError(f"Team {list(team)} muss genau 2 Spieler haben")
            for pid in team:
                player = self._player(pid)
                if not player.active:
                    raise TournamentError(f"{player.name} ist nicht aktiv")
                if pid in seen:
                    raise TournamentError(f"{player.name} ist in mehreren Teams")
                seen.add(pid)
            result.append((team[0], team[1]))
        return result

    def _history(self, include_open: bool = False) -> _History:
        """include_open: auch laufende Spiele zählen (Feld-Modus – sie werden gespielt)."""
        h = _History()
        for rnd in [*self.rounds, Round(number=0, matches=self.games)]:
            for m in rnd.matches:
                if not m.result and not include_open:
                    continue
                h.matchups[_matchup_key(m)] += 1
                for team in (m.team_a, m.team_b):
                    h.partners[frozenset(team)] += 1
                for p in m.team_a:
                    for q in m.team_b:
                        h.opponents[frozenset((p, q))] += 1
        return h

    def _build_round(
        self,
        number: int,
        pairs: Sequence[tuple[TeamIds, TeamIds]],
        bye_team: Optional[TeamIds],
        previous: Sequence[Match] = (),
    ) -> Round:
        """previous: bisherige Partien der Runde – Partie N behält ihren Court."""
        old_courts = {m.court: m.court_name for m in previous}
        matches = [
            Match(id=f"R{number}-C{court}", court=court, team_a=a, team_b=b, court_name=old_courts.get(court))
            for court, (a, b) in enumerate(pairs, start=1)
        ]
        self._assign_courts(matches)
        in_teams = {p for a, b in pairs for p in a + b} | set(bye_team or ())
        resting = [p.id for p in self.active_players() if p.id not in in_teams]
        return Round(number=number, matches=matches, bye_team=bye_team, resting=resting)

    @staticmethod
    def _players_in_round(rnd: Round) -> set[str]:
        ids = set(rnd.sitting_out)
        for m in rnd.matches:
            ids.update(m.team_a)
            ids.update(m.team_b)
        return ids


def _matchup_key(m: Match) -> frozenset:
    return frozenset((frozenset(m.team_a), frozenset(m.team_b)))


def _flip(set_scores: Optional[list[tuple[int, int]]]) -> Optional[list[tuple[int, int]]]:
    return [(b, a) for a, b in set_scores] if set_scores else None


def _to_result(value: ResultInput) -> Result:
    if isinstance(value, Result):
        return result_from_set_scores(value.set_scores or [])
    if isinstance(value, str):
        return parse_result(value)
    return result_from_set_scores(list(value))
