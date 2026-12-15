"""Simuliert den Feld-Modus, um die Gewichte in beachturnier/feld.py zu prüfen.

    python3 tools/simulate_feld.py                 # 16 Spieler (2 gehen nach 90 min), 2 Courts
    python3 tools/simulate_feld.py 14 2            # 14 Spieler, 2 Courts

Jeweils für beide Vorschlags-Arten: similar (Spielstärke) und random (Zufall).

Pro Durchlauf: 3 Stunden, Spieldauer 12–22 min, Resultate nach zufälliger Spielstärke.
Ausgabe (Mittel über 20 Durchläufe):
  games       gestartete Spiele
  end_spread  Unterschied der Spielzahlen am Schluss (max - min)
  max_spread  grösster Unterschied an fertigen Spielen während des Turniers
  swiss       Stärke-Streuung (Punkte pro Spiel) innerhalb eines Spiels – kleiner = ausgeglichener
  partner_rep wiederholte Partnerschaften pro Turnier
  meet_max    wie oft sich die zwei häufigsten "Bekannten" im selben Spiel trafen
  same_group  wie oft exakt dieselben vier nochmals zusammen spielten
  same_match  identische Partie (gleiche zwei Teams) nochmals gespielt – soll immer 0 sein
  not_mixed   Teams, die nicht mixed waren (bei 8 m / 8 w)
"""

import itertools
import random
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from collections import Counter  # noqa: E402

from beachturnier.tournament import Tournament  # noqa: E402

def run(N=16, F=2, seed=0, minutes=180, leave=(2, 90), mode="similar"):
    rng = random.Random(seed)
    t = Tournament(); t.rng.seed(seed)
    skill = {}
    for i in range(N):
        p = t.add_player(f"P{i}"); t.set_gender(p.id, "w" if i % 2 else "m"); skill[p.id] = rng.gauss(0, 1)
    t.set_mode("feld"); t.set_courts([f"C{i}" for i in range(F)])
    t.start_games()
    ends = {m.court_name: rng.uniform(12, 22) for m in t.open_games()}
    spreads = []; maxsp = 0
    while ends:
        c = min(ends, key=ends.get); now = ends.pop(c)
        m = next(g for g in t.open_games() if g.court_name == c)
        diff = sum(skill[x] for x in m.team_a) - sum(skill[x] for x in m.team_b) + rng.gauss(0, 1.2)
        res = ("21:15 21:17" if diff > 1 else "21:18 18:21 15:12" if diff > 0 else "18:21 21:18 12:15" if diff > -1 else "15:21 17:21")
        if now > minutes: t.closed = True
        if now > leave[1]:
            for i in range(leave[0]): t.players[f"p{i+1}"].active = False
        st = {s.player_id: s for s in t.standings()}
        t.record_result(m.id, res)
        if not t.closed and len(t.waiting_players()) >= 4:
            t.next_game(c, mode)
            g = t.games[-1]; ends[c] = now + rng.uniform(12, 22)
            v = [(st[x].points + 1.5) / (st[x].matches + 1) for x in g.team_a + g.team_b]
            spreads.append(max(v) - min(v))
        fins = Counter()
        for g in t.games:
            if g.finished:
                for x in g.team_a + g.team_b: fins[x] += 1
        act = [p.id for p in t.active_players()]
        maxsp = max(maxsp, max(fins[x] for x in act) - min(fins[x] for x in act))
    # Wiederholungen
    part = Counter(); meet = Counter(); groups = Counter(); matchups = Counter(); not_mixed = 0
    gender = {p.id: p.gender for p in t.players.values()}
    for g in t.games:
        matchups[frozenset((frozenset(g.team_a), frozenset(g.team_b)))] += 1
        not_mixed += sum(gender[a] == gender[b] for a, b in (g.team_a, g.team_b))
        for team in (g.team_a, g.team_b): part[frozenset(team)] += 1
        for x, y in itertools.combinations(g.team_a + g.team_b, 2): meet[frozenset((x, y))] += 1
        groups[frozenset(g.team_a + g.team_b)] += 1
    act = [p.id for p in t.active_players()]
    end = Counter(x for g in t.games for x in g.team_a + g.team_b)
    return dict(games=len(t.games), end_spread=max(end[x] for x in act) - min(end[x] for x in act), max_spread=maxsp,
                swiss=statistics.mean(spreads[4:]), partner_rep=sum(v - 1 for v in part.values()),
                meet_max=max(meet.values()), same_group=sum(v - 1 for v in groups.values()),
                same_match=sum(v - 1 for v in matchups.values()), not_mixed=not_mixed)

def report(label, N=16, F=2, leave=(2, 90), mode="similar"):
    rs = [run(N=N, F=F, seed=s, leave=leave, mode=mode) for s in range(20)]
    print(f"{label:22}", {k: round(statistics.mean(r[k] for r in rs), 2) for k in rs[0]}, "endmax", max(r["end_spread"] for r in rs))

if __name__ == "__main__":
    n, f = (int(x) for x in sys.argv[1:3]) if len(sys.argv) >= 3 else (16, 2)
    for mode in ("similar", "random"):
        report(f"{n}/{f} {mode}", N=n, F=f, leave=(2, 90) if len(sys.argv) < 3 else (0, 10**9), mode=mode)
