"""Textformat der Turnierdatei – die einzige Quelle der Wahrheit.

Die Datei ist so aufgebaut, dass man sie im Notfall von Hand lesen, korrigieren
oder sogar ganz ohne Programm weiterführen kann:

    turnier: Sommer-Beachturnier
    freilos-punkte: 2
    courts: Court A, Court B

    spieler:
      Anna (w)
      Ben (m)
      Hugo (m, abwesend)

    runde 1:
      spiel 1 (Court A):  Anna / Ben     vs  Carla / David    21:18 17:21 15:12
      spiel 2 (Court B):  Eva / Felix    vs  Gina / Hugo      21:15 21:19
      spiel 3 (Court A):  Kim / Lea      vs  Max / Nina       -
      freilos:  Ida / Jan
      pause:    Kurt

- Resultat aus Sicht des ersten Teams: Punkte pro Satz. Satz 1 und 2 bis 21,
  Satz 3 bis 15, immer 2 Punkte Abstand. "-" oder nichts = noch offen.
- Teams mit "/" oder "+" trennen, Gegner mit "vs".
- "freilos" = Team ohne Gegner, "pause" = Spieler ohne Team. Beide bekommen die
  Freilos-Punkte; wer hier nicht steht, bekommt für die Runde nichts.
- Hinter dem Spielernamen in Klammern optional: m/w (für Mixed-Teams) und/oder
  "abwesend", z.B. "Hugo (m, abwesend)". Feld-Modus: "verpasst 3" = so viele Spiele
  verpasst (später gekommen/abwesend gewesen) – zählen für die Fairness wie gespielt.
- "courts" listet die vorhandenen Courts. Gibt es weniger Courts als Partien,
  teilen sich Partien einen Court (Reihenfolge = Spielnummer). Ohne "courts"
  hat jede Partie ihren eigenen Court; dann heisst die Zeile "court N:" (wie
  in älteren Dateien, die weiterhin gelesen werden).
- "#" leitet einen Kommentar ein. Einrückung und Gross-/Kleinschreibung der
  Schlüsselwörter sind egal.
"""

from __future__ import annotations

import re
from typing import Optional

from .models import Match, Round, TeamIds
from .scoring import ScoringError, live_sets_from_text, parse_result, split_live
from .tournament import GENDER_ALIASES, Tournament, TournamentError

HEADER = """\
# Beachturnier – diese Datei ist die einzige Quelle der Wahrheit.
# Sie darf von Hand bearbeitet werden; das Programm liest sie vor jeder Aktion neu.
# Achtung: eigene Kommentare (#) gehen beim nächsten Speichern durch das Programm verloren.
#
# Resultat aus Sicht des ersten Teams: "21:18 17:21 15:12"; "-" = offen;
# Zwischenstand einer laufenden Partie: "21:18 läuft" (nur fertige Sätze, zählt noch nicht).
# Regeln: Satz 1 und 2 bis 21, Satz 3 bis 15, immer 2 Punkte Abstand.
# freilos = Team ohne Gegner, pause = Spieler ohne Team (beide bekommen die Freilos-Punkte).
# Spieler: hinter dem Namen optional (m), (w), (abwesend) oder (m, abwesend) – m/w ergibt Mixed-Teams.
# Feld-Modus: (verpasst 3) = 3 Spiele verpasst (später gekommen), werden nicht nachgeholt.
# courts: vorhandene Courts mit Komma; "spiel 3 (Court A):" = dritte Partie, gespielt auf Court A.
"""

_SETTINGS = {
    "freilos-punkte": ("bye_points", int),
    "rematch-strafe": ("rematch_penalty", float),
    "partner-strafe": ("partner_penalty", float),
    "spiel-toleranz": ("game_tolerance", int),
}
_ROUND_RE = re.compile(r"runde\s+(\d+)\s*(\(\s*manuell\s*\))?\s*:", re.I)
_COURT_RE = re.compile(r"court\s+(\d+)\s*:(.*)", re.I)  # ältere/einfache Form: eigener Court pro Partie
_GAME_RE = re.compile(r"spiel\s+(\d+)\s*(?:\(([^()]*)\))?\s*:(.*)", re.I)
_KEY_RE = re.compile(r"([a-zäöü\-]+)\s*:(.*)", re.I)
_RESULT_TAIL_RE = re.compile(r"^(.*?)\s*((?:\d+\s*:\s*\d+[\s,;]*)+|-)?$")


class TextFormatError(TournamentError):
    def __init__(self, line_no: int, line: str, message: str):
        super().__init__(f"Zeile {line_no}: {message}\n    {line.strip()}")
        self.line_no = line_no


# ---------------------------------------------------------------------- schreiben


def dumps(t: Tournament) -> str:
    name = lambda pid: t.players[pid].name
    team = lambda ids: f"{name(ids[0])} / {name(ids[1])}"

    out = [HEADER, f"turnier: {t.name}"]
    out.append(f"freilos-punkte: {t.bye_points}")
    out.append(f"rematch-strafe: {_num(t.rematch_penalty)}")
    out.append(f"partner-strafe: {_num(t.partner_penalty)}")
    if t.mode != "runden":
        out.append(f"modus: {t.mode}")
        out.append(f"spiel-toleranz: {t.game_tolerance}")
        if t.finale:
            out.append("endphase: ja")
        if t.closed:
            out.append("schluss: ja")
    if t.courts:
        out.append(f"courts: {', '.join(t.courts)}")

    out += ["", "spieler:"]
    for p in t.players.values():
        tags = [x for x in (p.gender, None if p.active else "abwesend",
                            f"verpasst {p.missed}" if p.missed else None) if x]
        out.append(f"  {p.name}" + (f" ({', '.join(tags)})" if tags else ""))

    for rnd in t.rounds:
        out += ["", f"runde {rnd.number}" + (" (manuell)" if rnd.manual else "") + ":"]
        width_a = max((len(team(m.team_a)) for m in rnd.matches), default=0)
        width_b = max((len(team(m.team_b)) for m in rnd.matches), default=0)
        heads = {m.id: f"spiel {m.court} ({m.court_name}):" if m.court_name else f"court {m.court}:" for m in rnd.matches}
        width_h = max(len(h) for h in heads.values()) if heads else 0
        for m in sorted(rnd.matches, key=lambda m: m.court):
            line = (
                f"  {heads[m.id]:<{width_h}}  {team(m.team_a):<{width_a}}  vs  "
                f"{team(m.team_b):<{width_b}}  {_result_text(m)}"
            )
            out.append(line)
        if rnd.bye_team:
            out.append(f"  freilos:  {team(rnd.bye_team)}")
        if rnd.resting:
            out.append(f"  pause:    {', '.join(name(p) for p in rnd.resting)}")

    if t.games:
        out += ["", "spiele:"]
        heads = {m.id: f"spiel {m.court}" + (f" ({m.court_name})" if m.court_name else "") + ":" for m in t.games}
        width_h = max(len(h) for h in heads.values())
        width_a = max(len(team(m.team_a)) for m in t.games)
        width_b = max(len(team(m.team_b)) for m in t.games)
        for m in t.games:
            out.append(f"  {heads[m.id]:<{width_h}}  {team(m.team_a):<{width_a}}  vs  "
                       f"{team(m.team_b):<{width_b}}  {_result_text(m)}")
    return "\n".join(out) + "\n"


def _result_text(m: Match) -> str:
    r = m.result
    if r is None:
        if m.live:
            return " ".join(f"{a}:{b}" for a, b in m.live) + " läuft"
        return "-"
    if r.set_scores:
        return " ".join(f"{a}:{b}" for a, b in r.set_scores)
    return f"{r.sets_a}:{r.sets_b}"


def _num(x: float) -> str:
    return str(int(x)) if float(x).is_integer() else str(x)


# ---------------------------------------------------------------------- lesen


def loads(text: str) -> Tournament:
    name = "Beachturnier"
    settings: dict = {}
    courts: list[str] = []
    courts_line: Optional[tuple[int, str]] = None
    mode, closed, finale = "runden", False, False
    games: list[tuple] = []  # Feld-Modus: (nummer, court, text, zeile, rohtext)
    players: list[tuple[str, bool, Optional[str], int, str]] = []  # (name, aktiv, m/w, zeile, rohtext)
    rounds: list[dict] = []
    section: Optional[str] = None

    for line_no, raw in enumerate(text.splitlines(), start=1):
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        err = lambda msg: TextFormatError(line_no, raw, msg)

        if m := _ROUND_RE.fullmatch(line):
            number = int(m.group(1))
            if number != len(rounds) + 1:
                raise err(f"Runde {number} erwartet, aber Runde {len(rounds) + 1} wäre die nächste")
            rounds.append(
                {"number": number, "manual": bool(m.group(2)), "matches": [], "bye": None,
                 "resting": None, "line_no": line_no, "raw": raw}
            )
            section = "runde"
            continue
        if line.lower() == "spieler:":
            section = "spieler"
            continue
        if line.lower() == "spiele:":
            section = "spiele"
            continue
        if m := _COURT_RE.fullmatch(line):
            if section != "runde":
                raise err("'court' gehört unter eine 'runde N:'-Zeile")
            rounds[-1]["matches"].append((int(m.group(1)), None, m.group(2), line_no, raw))
            continue
        if m := _GAME_RE.fullmatch(line):
            court_name = " ".join((m.group(2) or "").split()) or None
            entry = (int(m.group(1)), court_name, m.group(3), line_no, raw)
            if section == "runde":
                rounds[-1]["matches"].append(entry)
            elif section == "spiele":
                games.append(entry)
            else:
                raise err("'spiel' gehört unter 'spiele:' (Feld-Modus) oder eine 'runde N:'-Zeile")
            continue
        if m := _KEY_RE.fullmatch(line):
            key, value = m.group(1).lower(), m.group(2).strip()
            if key == "turnier":
                name = value
                continue
            if key == "modus":
                mode = value.lower()
                if mode not in ("runden", "feld"):
                    raise err("modus: 'runden' oder 'feld'")
                continue
            if key == "schluss":
                closed = value.lower() in ("ja", "j", "1", "true")
                continue
            if key == "endphase":
                finale = value.lower() in ("ja", "j", "1", "true")
                continue
            if key == "courts":
                courts = [c for c in value.split(",") if c.strip()]
                courts_line = (line_no, raw)
                continue
            if key in _SETTINGS:
                attr, conv = _SETTINGS[key]
                try:
                    settings[attr] = conv(value)
                except ValueError:
                    raise err(f"'{value}' ist keine Zahl") from None
                continue
            if key in ("freilos", "pause"):
                if section != "runde":
                    raise err(f"'{key}' gehört unter eine 'runde N:'-Zeile")
                slot = "bye" if key == "freilos" else "resting"
                if rounds[-1][slot] is not None:
                    raise err(f"'{key}' kommt in dieser Runde doppelt vor")
                rounds[-1][slot] = (value, line_no, raw)
                continue
            raise err(f"Unbekanntes Schlüsselwort '{key}'")
        if section == "spieler":
            for entry in re.split(r",(?![^()]*\))", line):  # Kommas in Klammern gehören zum Eintrag
                entry = entry.strip()
                active, gender, missed = True, None, 0
                if m := re.fullmatch(r"(.*?)\s*\(([^()]*)\)", entry):
                    entry = m.group(1)
                    for tag in (x.strip().lower() for x in m.group(2).split(",")):
                        if tag == "abwesend":
                            active = False
                        elif tag in GENDER_ALIASES:
                            gender = GENDER_ALIASES[tag]
                        elif mm := re.fullmatch(r"verpasst\s+(\d+)", tag):
                            missed = int(mm.group(1))
                        elif tag:
                            raise err(f"Unbekannte Angabe '{tag}' – erlaubt: m, w, abwesend, verpasst N")
                if entry:
                    players.append((entry, active, gender, missed, line_no, raw))
            continue
        raise TextFormatError(line_no, raw, "Zeile nicht verstanden")

    t = Tournament(name=name, **settings)
    try:
        t.set_courts(courts)
    except TournamentError as e:
        raise TextFormatError(*courts_line, str(e)) from None
    by_name: dict[str, str] = {}
    for p_name, active, gender, missed, line_no, raw in players:
        try:
            player = t.add_player(p_name)
        except TournamentError as e:
            raise TextFormatError(line_no, raw, str(e)) from None
        player.active = active
        player.gender = gender
        player.missed = missed
        by_name[player.name.lower()] = player.id

    for r in rounds:
        t.rounds.append(_build_round(r, by_name, t.courts))
    t.mode, t.closed, t.finale = mode, closed, finale
    if games:
        if mode != "feld":
            raise TextFormatError(games[0][3], games[0][4], "'spiele:' gibt es nur mit 'modus: feld'")
        if rounds:
            raise TextFormatError(games[0][3], games[0][4], "Runden und Feld-Spiele mischen geht nicht")
        t.games = _build_games(games, by_name, t.courts)
    return t


def _build_games(games: list[tuple], by_name: dict[str, str], courts: list[str]) -> list[Match]:
    """Feld-Modus: Spiele in Startreihenfolge. Niemand darf in zwei laufenden Spielen stehen."""
    rnd = _build_round({"number": 0, "matches": games, "bye": None, "resting": None, "manual": False,
                        "line_no": games[0][3], "raw": games[0][4]}, by_name, courts, unique_players=False)
    by_number = {m.court: m for m in rnd.matches}
    out = []
    busy: dict[str, int] = {}
    for number, _court, _body, line_no, raw in games:
        m = by_number[number]
        m.id = f"S{number}"
        for pid in m.team_a + m.team_b:
            if not m.finished and pid in busy:
                name = next(n for n, i in by_name.items() if i == pid)
                raise TextFormatError(line_no, raw, f"'{name}' spielt schon in Spiel {busy[pid]} (noch ohne Resultat)")
        if not m.finished:
            busy.update({pid: number for pid in m.team_a + m.team_b})
        out.append(m)
    return out


def _build_round(r: dict, by_name: dict[str, str], courts: list[str], unique_players: bool = True) -> Round:
    known_courts = {c.lower(): c for c in courts}
    used: set[str] = set()

    def player(text: str, line_no: int, raw: str) -> str:
        key = " ".join(text.split()).lower()
        if key not in by_name:
            raise TextFormatError(
                line_no, raw, f"Spieler '{text.strip()}' unbekannt (Tippfehler? sonst unter 'spieler:' eintragen)"
            )
        pid = by_name[key]
        if pid in used:
            where = f"Runde {r['number']}" if unique_players else "diesem Spiel"
            raise TextFormatError(line_no, raw, f"'{text.strip()}' kommt in {where} mehrfach vor")
        used.add(pid)
        return pid

    def team(text: str, line_no: int, raw: str) -> TeamIds:
        parts = re.split(r"[/+]", text)
        if len(parts) != 2 or not all(p.strip() for p in parts):
            raise TextFormatError(line_no, raw, f"Team '{text.strip()}' muss 'Name / Name' sein")
        return player(parts[0], line_no, raw), player(parts[1], line_no, raw)

    matches: list[Match] = []
    for court, court_name, body, line_no, raw in r["matches"]:
        if not unique_players:  # Feld-Modus: dieselben Spieler in vielen Spielen
            used.clear()
        sides = re.split(r"\s+vs\.?\s+", body.strip(), flags=re.I)
        if len(sides) != 2:
            raise TextFormatError(line_no, raw, "Erwartet: 'Name / Name  vs  Name / Name  Resultat'")
        side_b, live = split_live(sides[1])
        tail = _RESULT_TAIL_RE.match(side_b)
        team_b_text, result_text = tail.group(1), (tail.group(2) or "").strip()
        if any(m.court == court for m in matches):
            raise TextFormatError(line_no, raw, f"Spiel/Court {court} kommt in dieser Runde doppelt vor")
        match = Match(
            id=f"R{r['number']}-C{court}",
            court=court,
            team_a=team(sides[0], line_no, raw),
            team_b=team(team_b_text, line_no, raw),
            # unbekannte Namen bleiben stehen (z.B. Court, der später aus der Liste entfernt wurde)
            court_name=known_courts.get(court_name.lower(), court_name) if court_name else None,
        )
        try:
            if live:
                match.live = live_sets_from_text("" if result_text == "-" else result_text) or None
            elif result_text and result_text != "-":
                match.result = parse_result(result_text)
        except ScoringError as e:
            raise TextFormatError(line_no, raw, f"Resultat ungültig: {e}") from None
        matches.append(match)

    if not matches:
        raise TextFormatError(r["line_no"], r["raw"], f"Runde {r['number']} hat keine Partie")

    bye = team(*r["bye"]) if r["bye"] else None
    resting: list[str] = []
    if r["resting"]:
        value, line_no, raw = r["resting"]
        resting = [player(n, line_no, raw) for n in value.split(",") if n.strip()]

    return Round(
        number=r["number"],
        matches=sorted(matches, key=lambda m: m.court),
        bye_team=bye,
        resting=resting,
        manual=r["manual"],
    )
