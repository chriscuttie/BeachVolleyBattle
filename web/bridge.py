"""Brücke zwischen Browser-Oberfläche (app.js) und dem Turnier-Backend.

Läuft in Pyodide. Die Turnierdatei liegt im virtuellen Dateisystem des Browsers
und bleibt die einzige Quelle der Wahrheit: jede Aktion liest sie neu ein und
speichert sie danach; app.js sichert sie zusätzlich im localStorage.

app.js ruft api(name, json_args) auf und bekommt JSON zurück:
{"ok": true, "message": "..."} oder {"ok": false, "error": "..."}.
"""

import json
import re
from pathlib import Path

from beachturnier.scoring import ScoringError, match_points
from beachturnier.storage import write_text_atomic
from beachturnier.textformat import dumps, loads
from beachturnier.tournament import GENDER_ALIASES, Tournament, TournamentError

PATH = Path("/home/pyodide/turnier.txt")
_undo: list[tuple[str, str]] = []  # (Datei vorher, Datei nachher)


# ---------------------------------------------------------------------- Datei


def start(text=None):
    """Mit gespeicherter Datei (oder neuem Turnier) starten."""
    _undo.clear()
    write_text_atomic(PATH, text or dumps(Tournament()))


def read_file():
    return PATH.read_text(encoding="utf-8")


def write_file(text):
    """Von Hand bearbeitete Datei übernehmen. Gibt Fehlermeldung zurück ("" = ok)."""
    write_text_atomic(PATH, text)
    try:
        loads(text)
        return ""
    except TournamentError as e:
        return str(e)


# ---------------------------------------------------------------------- Zustand


def state():
    """Alles, was die Oberfläche anzeigt, als JSON."""
    try:
        t = loads(read_file())
    except TournamentError as e:
        return json.dumps({"error": str(e)})
    standings = t.standings()
    by_id = {s.player_id: s for s in standings}
    played = {p for r in t.rounds for p in _players_in(r)}
    rounds = []
    for rnd in t.rounds:
        before = {s.player_id: s.points for s in t.standings(before_round=rnd.number)}
        turns = t.court_turns(rnd)
        rounds.append({
            "number": rnd.number,
            "manual": rnd.manual,
            "finished": rnd.finished,
            "matches": [_match_json(m, before, turns) for m in rnd.matches],
            "bye_team": list(rnd.bye_team) if rnd.bye_team else None,
            "resting": rnd.resting,
        })
    games_played = t.games_played()
    now = {s.player_id: s.points for s in standings}
    open_ids = {m.id for m in t.open_games()}
    return json.dumps({
        "name": t.name,
        "mode": t.mode,  # "runden" oder "feld"
        "closed": t.closed,  # Feld-Modus: Schluss, keine neuen Spiele
        # Feld-Modus: Endphase (Ausgleichen) – {active, done, min, max, games}
        "finale": t.finale_status() if t.mode == "feld" else None,
        "no_new_games": t.mode == "feld" and t.no_new_games,
        "bye_points": t.bye_points,
        "courts": t.courts,
        # Feld-Modus: alle Spiele in Startreihenfolge, Courts mit laufendem Spiel, Warteschlange
        "games": [dict(_match_json(m, now, {}), running=m.id in open_ids) for m in t.games],
        "court_status": [
            {"name": c, "game": next((m.id for m in t.open_games() if m.court_name == c), None)}
            for c in t.courts
        ] if t.mode == "feld" else [],
        "waiting": [p.id for p in t.waiting_players()] if t.mode == "feld" else [],
        "players": [
            {
                "id": p.id,
                "name": p.name,
                "active": p.active,
                "gender": p.gender,
                "points": by_id[p.id].points,
                "rank": by_id[p.id].rank,
                "played": p.id in played or games_played.get(p.id, 0) > 0,
                "games": games_played.get(p.id, 0),  # Feld-Modus: fertige + laufende Spiele
            }
            for p in t.players.values()
        ],
        "rounds": rounds,
        "standings": [s.to_dict() for s in standings if s.active or s.matches or s.byes],
        "team_standings": [ts.to_dict() for ts in t.team_standings()],
        "can_undo": bool(_undo),
    })


def _players_in(rnd):
    ids = set(rnd.sitting_out)
    for m in rnd.matches:
        ids.update(m.team_a + m.team_b)
    return ids


def _match_json(m, before, turns):
    r = m.result
    turn, turns_on_court = turns.get(m.id, (1, 1))
    return {
        "id": m.id,
        "court": m.court,  # Spielnummer in der Runde
        # Anzeigename des Courts; ohne Court-Liste wie früher "Court <Spielnummer>"
        "court_name": m.court_name or f"Court {m.court}",
        "court_turn": turn,  # 2 = zweite Partie auf diesem Court in dieser Runde
        "court_turns": turns_on_court,
        "team_a": list(m.team_a),
        "team_b": list(m.team_b),
        "strength_a": before[m.team_a[0]] + before[m.team_a[1]],
        "strength_b": before[m.team_b[0]] + before[m.team_b[1]],
        "live": m.live,
        "result": None if r is None else {
            "sets_a": r.sets_a,
            "sets_b": r.sets_b,
            "set_scores": r.set_scores,
            "points": match_points(r),
        },
    }


# ---------------------------------------------------------------------- Aktionen


def _mutate(fn):
    raw = read_file()
    try:
        t = loads(raw)
    except TournamentError as e:
        return {"ok": False, "error": f"Turnierdatei fehlerhaft (Tab DATEI): {e}"}
    before = dumps(t)
    try:
        message = fn(t)
        if not isinstance(message, str):  # z.B. Match/Round aus dem Backend
            message = ""
    except (TournamentError, ScoringError) as e:
        return {"ok": False, "error": str(e)}
    after = dumps(t)
    if after != before:
        write_text_atomic(PATH, after)
        _undo.append((raw, after))
    return {"ok": True, "message": message}


def add_players(names):
    """Namen, optional mit Geschlecht: "Anna (w)", "Ben (m)"."""
    def fn(t):
        added = []
        for raw in names:
            name, gender = raw.strip(), None
            m = re.fullmatch(r"(.*?)\s*\(\s*([^()]*?)\s*\)", name)
            if m and m.group(2).lower() in GENDER_ALIASES:
                name, gender = m.group(1), m.group(2)
            if name:
                player = t.add_player(name)
                t.set_gender(player.id, gender)
                added.append(player.name)
        return f"{len(added)} Spieler hinzugefügt"
    return _mutate(fn)


def set_gender(player_id, gender):
    return _mutate(lambda t: t.set_gender(player_id, gender))


def set_active(player_id, active):
    return _mutate(lambda t: t.set_active(player_id, active))


def rename_player(player_id, name):
    return _mutate(lambda t: t.rename_player(player_id, name))


def remove_player(player_id):
    return _mutate(lambda t: t.remove_player(player_id))


def set_name(name):
    def fn(t):
        if not name.strip():
            raise TournamentError("Name darf nicht leer sein")
        t.name = name.strip()
    return _mutate(fn)


def set_courts(names):
    def fn(t):
        t.set_courts(names)
        return f"{len(t.courts)} Courts" if t.courts else "Keine Court-Liste – jede Partie hat ihren eigenen Court"
    return _mutate(fn)


def set_match_court(match_id, court_name):
    return _mutate(lambda t: t.set_match_court(match_id, court_name))


def suggest(mode):
    """Team-Vorschlag (ändert nichts an der Datei)."""
    try:
        t = loads(read_file())
        if len(t.active_players()) < 4:
            raise TournamentError("Mindestens 4 aktive Spieler nötig")
        teams, resting = t.suggest_teams(mode=mode)
    except TournamentError as e:
        return {"ok": False, "error": str(e)}
    return {"ok": True, "teams": [list(x) for x in teams], "resting": resting}


def start_round(teams):
    def fn(t):
        rnd = t.start_round([tuple(x) for x in teams])
        return f"Runde {rnd.number} gestartet"
    return _mutate(fn)


def _names(t, team):
    return " / ".join(t.players[p].name for p in team)


def _game_text(t, m):
    return f"{m.court_name}: {_names(t, m.team_a)} vs {_names(t, m.team_b)}"


def record_result(match_id, result):
    def fn(t):
        m = t.record_result(match_id, result)
        if m.result is None:
            return "Zwischenstand gespeichert" if m.live else "Zwischenstand gelöscht"
        pa, pb = match_points(m.result)
        winner = m.team_a if pa > pb else m.team_b
        text = f"{_names(t, winner)} gewinnen {max(m.result.sets_a, m.result.sets_b)}:{min(m.result.sets_a, m.result.sets_b)}"
        if m in t.games and t.finale and t.finale_status()["done"]:
            text += " · Ausgeglichen – keine neuen Spiele mehr"
        elif m in t.games and not t.no_new_games:  # Feld-Modus: Court ist frei, Vorschlag fürs nächste Spiel
            text += f" · {m.court_name} ist frei – Vorschlag prüfen und starten"
        return text
    return _mutate(fn)


# ---- Feld-Modus

def set_mode(mode):
    def fn(t):
        t.set_mode(mode)
        return "Feld-Modus: keine Runden, jeder freie Court bekommt sofort das nächste Spiel" if mode == "feld" \
            else "Runden-Modus"
    return _mutate(fn)


def start_games():
    def fn(t):
        started = t.start_games()
        return f"{len(started)} Spiele gestartet"
    return _mutate(fn)


def next_game(court_name, mode="similar"):
    return _mutate(lambda t: "Nächstes Spiel auf " + _game_text(t, t.next_game(court_name, mode)))


def suggest_game(mode="similar", exclude=()):
    """Feld-Modus: Vorschlag (noch nicht angesetzt), Rückgabe {ok, teams: [[a, b], [c, d]]}."""
    try:
        t = loads(read_file())
        team_a, team_b = t.suggest_game(mode, exclude)
    except TournamentError as e:
        return {"ok": False, "error": str(e)}
    return {"ok": True, "teams": [list(team_a), list(team_b)]}


def suggest_games(mode="similar", count=1, exclude=()):
    """Feld-Modus: Vorschläge für `count` freie Courts, gemeinsam berechnet (ändert nichts),
    Rückgabe {ok, games: [[[a, b], [c, d]], ...]} – evtl. weniger als count."""
    try:
        t = loads(read_file())
        games = t.suggest_games(count, mode, exclude)
    except TournamentError as e:
        return {"ok": False, "error": str(e)}
    return {"ok": True, "games": [[list(a), list(b)] for a, b in games]}


def check_game(team_a, team_b):
    """Feld-Modus: Hinweise zu einem Vorschlag (ändert nichts), Rückgabe {ok, same_match,
    warnings: [Text, ...]} – same_match: Nummer des Spiels mit genau diesen Teams oder None."""
    try:
        t = loads(read_file())
        hint = t.check_game(team_a, team_b)
    except TournamentError as e:
        return {"ok": False, "error": str(e)}
    name = lambda pid: t.players[pid].name  # noqa: E731
    same = hint["same_match"]
    label = (f"Spiel {same[1:]}" if same.startswith("S") else same) if same else None
    warnings = [f"Diese Partie gab es schon ({label})"] if same else []
    warnings += [f"{name(a)} + {name(b)} spielten schon zusammen" + (f" ({n}×)" if n > 1 else "")
                 for a, b, n in hint["repeated_teams"]]
    warnings += [f"{name(a)} + {name(b)} ist nicht mixed" for a, b in hint["not_mixed"]]
    return {"ok": True, "same_match": label, "warnings": warnings}


def check_teams(teams):
    """Runden-Entwurf: Hinweise zu Teams, die schon zusammen gespielt haben (ändert nichts)."""
    try:
        t = loads(read_file())
        repeated = t.repeated_partners(teams)
    except TournamentError as e:
        return {"ok": False, "error": str(e)}
    return {"ok": True, "warnings": [
        f"{t.players[a].name} + {t.players[b].name} spielten schon zusammen" + (f" ({n}×)" if n > 1 else "")
        for a, b, n in repeated]}


def start_game(court_name, team_a, team_b, force=False):
    return _mutate(lambda t: "Spiel gestartet: " + _game_text(t, t.start_game(court_name, team_a, team_b, force=force)))


def set_finale(finale):
    def fn(t):
        t.set_finale(finale)
        if not finale:
            return "Endphase beendet – normaler Spielbetrieb"
        status = t.finale_status()
        if status["done"]:
            return "Endphase: schon ausgeglichen – keine neuen Spiele mehr"
        return f"Endphase: nur noch Ausgleichsspiele (noch ca. {status['games']})"
    return _mutate(fn)


def cancel_game(match_id, force=False):
    return _mutate(lambda t: f"Spiel {t.cancel_game(match_id, force=force).court} gestrichen")


def set_closed(closed):
    def fn(t):
        t.set_closed(closed)
        return "Schluss: es werden keine neuen Spiele mehr angesetzt" if closed else "Spielbetrieb läuft weiter"
    return _mutate(fn)


def clear_result(match_id):
    return _mutate(lambda t: t.clear_result(match_id))


def swap_teams(match_a, side_a, match_b, side_b, force=False):
    return _mutate(lambda t: t.swap_teams(match_a, side_a, match_b, side_b, force=force))


def cancel_round():
    def fn(t):
        rnd = t.cancel_round(force=True)
        return f"Runde {rnd.number} gelöscht"
    return _mutate(fn)


def undo():
    if not _undo:
        return {"ok": False, "error": "Nichts rückgängig zu machen"}
    before, after = _undo[-1]
    if read_file() != after:
        _undo.clear()
        return {"ok": False, "error": "Die Datei wurde seither von Hand geändert – undo nicht möglich"}
    _undo.pop()
    write_text_atomic(PATH, before)
    return {"ok": True, "message": "Rückgängig gemacht"}


_API = {f.__name__: f for f in (
    add_players, set_active, set_gender, rename_player, remove_player, set_name, set_courts,
    set_match_court, suggest, set_mode, start_games, next_game, suggest_game, suggest_games, check_game, check_teams, start_game, cancel_game, set_finale,
    set_closed,
    start_round, record_result, clear_result, swap_teams, cancel_round, undo,
)}


def api(name, args_json="{}"):
    return json.dumps(_API[name](**json.loads(args_json)))
