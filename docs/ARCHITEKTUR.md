# Architektur

Beach Volley Battle besteht aus drei Teilen, die sich **eine Turnierdatei** teilen:

1. **Turnierlogik in Python** (`beachturnier/`) – Paarungen, Punkte, Ranglisten, Textformat.
   Weiss nichts von Browsern oder Speicherorten.
2. **Admin-Tool** (`web/admin.*`) – lädt dieselbe Python-Logik im Browser (Pyodide) und
   bearbeitet damit die Turnierdatei.
3. **Anzeige** (`web/index.html`, `app.js`, `display.js`) – zeigt den Zustand im
   Street-Fighter-Look (Punktestand, Turnier, Preview, Anzeigemodus).

Dazu kommt das **Text-UI** (`beachturnier/cli.py`) für den Laptop, ganz ohne Browser.

## Datenfluss

```
                      ┌──────────────────────── Admin-Tool (admin.html) ─────────────────────────┐
                      │  Bedienung (admin.js) ──► bridge.py ──► beachturnier/  (Python, Pyodide) │
                      │                              │                                           │
                      │                     Turnierdatei (Text) + state (JSON, berechnet)        │
                      └──────────────────────────────┼───────────────────────────────────────────┘
                                                     │ save() nach jeder Änderung
                         ┌───────────────────────────┴───────────────────────────┐
                         ▼                                                       ▼
            storage/local.js (LocalStore)                          storage/online.js (OnlineStore)
            localStorage dieses Browsers                           Supabase, Tabelle "tournaments"
                         │                                                       │
                         ▼ storage-Event                                         ▼ alle 3 s nachfragen
            Anzeige  index.html?lokal                              Anzeige  index.html  (jedes Handy)
            lädt Python, rechnet selbst                            nimmt "state", KEIN Python
```

- **Die Turnierdatei ist die einzige Quelle der Wahrheit** (Format: `beachturnier/textformat.py`).
  Punkte und Ranglisten werden nie gespeichert, sondern immer daraus berechnet.
- **`state`** ist eine Ausnahme nur für den Online-Weg: das Admin-Tool lädt zusätzlich das fertig
  berechnete Ergebnis von `bridge.state()` hoch, damit Handys kein Python (~10 MB) brauchen.
  `state` wird bei jedem Speichern neu erzeugt und nie zurückgelesen, um daraus etwas zu ändern.

## Speicher-Module (`web/storage/`)

Beide haben dieselbe Schnittstelle; Admin-Tool und Anzeige wissen sonst nichts vom Speicherort.

| Methode | Bedeutung |
|---|---|
| `load()` | → `{file, state}` – `file` = Turnierdatei oder `null` (noch nichts gespeichert) |
| `save(file, state)` | → `{ok}` oder `{ok: false, conflict \| offline \| error}` |
| `subscribe(onChange)` | `onChange({file, state})` bei Änderungen von anderswo; `false` zurückgeben = nicht übernehmen |

`OnlineStore` zusätzlich: `signIn(email, pw)`, `signOut()`, `isAdmin()`, `session`, `version`,
`fields` (welche Spalten `load()` holt: Admin `file`, Anzeige `state`).

**Gleichzeitiges Bearbeiten** (zwei Admin-Geräte): Jede Zeile hat `version`. `save()` schreibt
nur `WHERE version = <zuletzt gelesen>`; trifft das nicht zu → `conflict`, und das Admin-Tool
fragt, welche Version gilt (`resolveConflict` in `admin.js`).

**Ohne Netz** (Admin): Änderungen bleiben in `beachturnier.online.cache` (localStorage) und
werden alle 5 s erneut gesendet (`persist` in `admin.js`).

**Wer welchen Speicher nimmt:**
- Admin-Tool: Schalter Lokal/Online (Tab Datei), gemerkt in `beachturnier.admin.mode`.
- Anzeige: online (falls `web/config.js` gefüllt), mit `?lokal` → lokal. Ohne Zusatz startet der
  Anzeigemodus als fester Bildschirm; die normale Anzeige mit Menü ist `index.html?menu`.

## Online-Speicher (Supabase)

- Verbindung: `web/config.js` (URL + publishable key – öffentlich, keine Geheimnisse).
- Tabellen und Zugriffsregeln: `supabase/schema.sql` (alle lesen, nur Einträge in `admins`
  schreiben). Einrichtung: `supabase/README.md`.
- Kein Supabase-SDK: `storage/online.js` spricht direkt die REST-Schnittstelle
  (`/rest/v1/…`, `/auth/v1/…`) an. Live-Updates per Nachfragen (Polling) statt Websocket –
  robuster bei wackligem Netz am Strand.

## Dateien

| Datei | Inhalt |
|---|---|
| `beachturnier/models.py` | Datenklassen Player (inkl. m/w), Match, Result, Round |
| `beachturnier/scoring.py` | Ergebnis-Validierung, Text-Parser, Punkte (1 pro Sieg) |
| `beachturnier/pairing.py` | Minimum-Cost-Matching (exakt + Näherung), Pausen-Auswahl |
| `beachturnier/tournament.py` | `Tournament`: zentrale API (Runden, Feld-Modus, Resultate, Ranglisten, Team-Vorschläge) |
| `beachturnier/feld.py` | Feld-Modus: wer spielt als Nächstes auf dem freien Court (keine Partie zweimal, Fairness, kein Team zweimal, Mixed, Stärke) |
| `beachturnier/textformat.py` | Textformat der Turnierdatei (lesen/schreiben, Fehler mit Zeilennummer) |
| `beachturnier/storage.py` | Turnierdatei atomar speichern/laden (Text-UI) |
| `beachturnier/cli.py` | Text-UI (`python3 turnier.py`) |
| `web/bridge.py` | Schnittstelle Browser ↔ Python: `api(name, json)`, `state()` |
| `web/core.js` | gemeinsam: Pyodide laden, Helfer, Avatare/Fighter-Index |
| `web/config.js` | Online-Verbindung (öffentlich) |
| `web/storage/local.js`, `online.js` | Speicher-Module, siehe oben |
| `web/admin.html/.js/.css` | Admin-Tool (schlicht, funktional) |
| `web/index.html`, `app.js`, `display.js`, `style.css` | Anzeige (Street-Fighter-Look) |
| `web/avatars/` | Avatar-Bilder (Dateiname = Spielername) |
| `fighters-src/<spieler>/` | Rohmaterial der Charakter-Animationen (nicht veröffentlicht) |
| `web/fighters/<spieler>/` | aufbereitet: `intro.mp4`, `avatar.jpg` (von `tools/build_fighters.py`) |
| `tools/build_fighters.py` | `fighters-src/` → `web/fighters/` (Pillow + ffmpeg) |
| `tools/build_site.py` | baut die Website nach `_site/` (+ Bild-Indizes) |
| `tools/simulate_feld.py` | simuliert den Feld-Modus (prüft Fairness/Gewichte in `feld.py`) |
| `supabase/` | Datenbank-Schema und Einrichtungsanleitung |
| `tests/` | Python-Tests (`python3 -m unittest discover -s tests`) |
| `tests/fake_supabase.py` | nachgebaute Supabase für Tests |
| `tests/e2e/online.e2e.js` | Browser-Test Online-Modus (siehe unten) |
| `.github/workflows/pages.yml` | Tests, dann Website auf GitHub Pages veröffentlichen |

## Tests

- **Python** (Logik, Textformat, Text-UI, `bridge.py`): `python3 -m unittest discover -s tests`.
  Laufen auch auf GitHub bei jedem Push.
- **Browser, Online-Modus** (Admin + Handy gegen `tests/fake_supabase.py`: Anmeldung,
  Speichern, Handy ohne Python, fremde Änderung, Netzausfall, Konflikt):

      npm install pyodide@0.27.7   # einmalig, irgendwo
      PYODIDE_DIR=…/node_modules/pyodide node tests/e2e/online.e2e.js

  Braucht Node und Playwright mit Chromium.

## Python-Schnittstelle

```python
from beachturnier import Tournament, save, load

t = Tournament("Sommer-Beachturnier", bye_points=2)
anna = t.add_player("Anna"); ben = t.add_player("Ben")          # -> ids p1, p2, ...

# vor jeder Runde: Teams festlegen (oder t.suggest_teams() verwenden)
rnd = t.start_round([("p1", "p2"), ("p3", "p4"), ("p5", "p6"), ("p7", "p8")])
for m in rnd.matches:
    print(m.id, m.court, m.team_a, m.team_b)                      # z.B. "R1-C1"

# nach jeder Partie: Ergebnis aus Sicht von team_a
t.record_result("R1-C1", "21:18 17:21 15:12")     # Punkte pro Satz (Beachvolleyball-Regeln)
t.record_result("R1-C2", "21:15 21:19")
t.record_result("R1-C2", "19:21 15:21")           # Korrektur: einfach neu eintragen

t.standings()          # Rangliste (Liste von Standing, .to_dict() für JSON)
save(t, "turnier.txt"); t = load("turnier.txt")   # siehe "Turnierdatei"
```

Die nächste Runde kann erst gestartet werden, wenn alle Partien der aktuellen Runde ein Ergebnis haben.

**Feld-Modus** (keine Runden; Modus pro Turnier, festgelegt vor dem ersten Spiel):

```python
t.set_mode("feld"); t.set_courts(["Court A", "Court B"])
t.start_games()                          # alle freien Courts belegen -> Spiele "S1", "S2"
t.record_result("S1", "21:18 21:15")     # Endresultat: Court A ist frei (kein Auto-Start)
a, b = t.suggest_game("random")          # Vorschlag ("similar"/"random"), ändert nichts
t.start_game("Court A", a, b)            # (evtl. getauschte) Teams starten -> Spiel "S3"
t.waiting_players(); t.open_games()      # Warteschlange, laufende Spiele
t.cancel_game("S3"); t.next_game("Court A")   # next_game = suggest_game + start_game
t.finale_status()                        # {active, done, min, max, games}: Ausgleich nötig?
t.set_finale(True)                       # Endphase: nur noch Ausgleichsspiele, dann Schluss
t.set_closed(True)                       # Schluss: keine neuen Spiele mehr
t.standings()                            # Rang nach Schnitt = Siege/Spiele (points_per_game)
```

Die Auswahl der vier Spieler steht in `beachturnier/feld.py` (Kostenfunktion mit Gewichten);
Änderungen daran mit `python3 tools/simulate_feld.py` prüfen.
`python3 example.py` zeigt einen kompletten Durchlauf.

