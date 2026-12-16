"""Simuliert den Feld-Modus, um die Gewichte in beachturnier/feld.py zu prüfen.

    python3 tools/simulate_feld.py                 # 16 Spieler (2 gehen nach 90 min), 2 Courts
    python3 tools/simulate_feld.py 14 2            # 14 Spieler, 2 Courts

Jeweils für beide Vorschlags-Arten: similar (Spielstärke) und random (Zufall).

Pro Durchlauf: 3 Stunden, Spieldauer 12–22 min, Resultate nach zufälliger Spielstärke;
15 Minuten vor Schluss wird die Endphase ("Ausgleichen") eingeschaltet.
Ausgabe (Mittel über 20 Durchläufe):
  games       gestartete Spiele
  end_spread  Unterschied der Spielzahlen am Schluss (max - min) – soll höchstens 1 sein
  max_spread  grösster Unterschied (inkl. laufender Spiele) während des Turniers – max. 2
  overtime    Minuten, die das letzte Spiel nach der geplanten Schlusszeit endet
  idle        Court-Minuten in der Endphase, in denen ein Court auf Ausgleich warten musste
  swiss       Stärke-Streuung (Punkte pro Spiel) innerhalb eines Spiels – kleiner = ausgeglichener
  partner_rep wiederholte Partnerschaften pro Turnier
  meet_max    wie oft sich die zwei häufigsten "Bekannten" im selben Spiel trafen
  same_group  wie oft exakt dieselben vier nochmals zusammen spielten
  same_match  identische Partie (gleiche zwei Teams) nochmals gespielt – soll immer 0 sein
  not_mixed   Teams, die nicht mixed waren (bei gleich vielen m und w)
  mm_vs_ww    Spiele Männerteam gegen Frauenteam
"""

import itertools
import random
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from collections import Counter  # noqa: E402

from beachturnier.tournament import Tournament, TournamentError  # noqa: E402

def run(N=16, F=2, seed=0, minutes=180, leave=(2, 90), mode="similar", finale_before=15):
    rng = random.Random(seed)
    t = Tournament(); t.rng.seed(seed)
    skill = {}
    for i in range(N):
        p = t.add_player(f"P{i}"); t.set_gender(p.id, "w" if i % 2 else "m"); skill[p.id] = rng.gauss(0, 1)
    t.set_mode("feld"); t.set_courts([f"C{i}" for i in range(F)])
    t.start_games(mode)
    ends = {m.court_name: rng.uniform(12, 22) for m in t.open_games()}
    spreads = []; maxsp = 0; last_end = 0; idle = 0; idle_since = {}
    while ends:
        c = min(ends, key=ends.get); now = ends.pop(c); last_end = now
        m = next(g for g in t.open_games() if g.court_name == c)
        diff = sum(skill[x] for x in m.team_a) - sum(skill[x] for x in m.team_b) + rng.gauss(0, 1.2)
        res = ("21:15 21:17" if diff > 1 else "21:18 18:21 15:12" if diff > 0 else "18:21 21:18 12:15" if diff > -1 else "15:21 17:21")
        if now > minutes - finale_before: t.finale = True
        if now > minutes + 60: t.closed = True  # Notbremse
        if now > leave[1]:
            for i in range(leave[0]): t.players[f"p{i+1}"].active = False
        st = {s.player_id: s for s in t.standings()}
        t.record_result(m.id, res)
        free = t.free_courts()
        started = []
        if free and not t.no_new_games and len(t.waiting_players()) >= 4:
            try:
                started = t.start_games(mode)  # alle freien Courts gemeinsam
            except TournamentError:
                pass
        for court in free:
            if court not in [g.court_name for g in started]:
                idle_since.setdefault(court, now)
        for g in started:
            idle += now - idle_since.pop(g.court_name, now)
            ends[g.court_name] = now + rng.uniform(12, 22)
            v = [(st[x].points + 1.5) / (st[x].matches + 1) for x in g.team_a + g.team_b]
            spreads.append(max(v) - min(v))
        if started:
            counts = t.effective_games().values()
            maxsp = max(maxsp, max(counts) - min(counts))
    # Wiederholungen
    part = Counter(); meet = Counter(); groups = Counter(); matchups = Counter(); not_mixed = 0; mm_ww = 0
    gender = {p.id: p.gender for p in t.players.values()}
    for g in t.games:
        matchups[frozenset((frozenset(g.team_a), frozenset(g.team_b)))] += 1
        not_mixed += sum(gender[a] == gender[b] for a, b in (g.team_a, g.team_b))
        mm_ww += {gender[x] for x in g.team_a} == {"m"} and {gender[x] for x in g.team_b} == {"w"} \
            or {gender[x] for x in g.team_a} == {"w"} and {gender[x] for x in g.team_b} == {"m"}
        for team in (g.team_a, g.team_b): part[frozenset(team)] += 1
        for x, y in itertools.combinations(g.team_a + g.team_b, 2): meet[frozenset((x, y))] += 1
        groups[frozenset(g.team_a + g.team_b)] += 1
    act = [p.id for p in t.active_players()]
    end = Counter(x for g in t.games for x in g.team_a + g.team_b)
    return dict(games=len(t.games), end_spread=max(end[x] for x in act) - min(end[x] for x in act), max_spread=maxsp,
                overtime=max(0, last_end - minutes), idle=idle,
                swiss=statistics.mean(spreads[4:]), partner_rep=sum(v - 1 for v in part.values()),
                meet_max=max(meet.values()), same_group=sum(v - 1 for v in groups.values()),
                same_match=sum(v - 1 for v in matchups.values()), not_mixed=not_mixed, mm_vs_ww=mm_ww)

def report(label, N=16, F=2, leave=(2, 90), mode="similar", finale_before=15):
    rs = [run(N=N, F=F, seed=s, leave=leave, mode=mode, finale_before=finale_before) for s in range(20)]
    print(f"{label:22}", {k: round(statistics.mean(r[k] for r in rs), 2) for k in rs[0]},
          "max:", {k: round(max(r[k] for r in rs), 1) for k in ("end_spread", "max_spread", "overtime", "partner_rep", "mm_vs_ww")})

if __name__ == "__main__":
    n, f = (int(x) for x in sys.argv[1:3]) if len(sys.argv) >= 3 else (16, 2)
    for mode in ("similar", "random"):
        report(f"{n}/{f} {mode}", N=n, F=f, leave=(2, 90) if len(sys.argv) < 3 else (0, 10**9), mode=mode)
