# Hinweise für KI-Assistenten (und neue Mitwirkende)

Beachvolleyball-Turnier im Schweizer System mit wechselnden 2er-Teams. Sprache im Projekt:
**Deutsch** (Code-Kommentare, UI, Doku). Ausführlich: [docs/ARCHITEKTUR.md](docs/ARCHITEKTUR.md).

## Aufbau in einem Satz

Python-Logik (`beachturnier/`) bearbeitet eine **Turnierdatei im Textformat** (einzige Quelle
der Wahrheit); das Admin-Tool (`web/admin.*`) lädt diese Logik per Pyodide im Browser und
speichert die Datei über ein **Speicher-Modul** (`web/storage/local.js` oder `online.js`);
die Anzeige (`web/index.html`) zeigt den Zustand im Street-Fighter-Look.

Zwei Turniermodi pro Turnier: **Runden** (Schweizer System) und **Feld** (keine Runden, jeder
freie Court bekommt sofort einen Vorschlag fürs nächste Spiel; Auswahl in `beachturnier/feld.py`). Beide teilen
sich Spieler, Resultate, Ranglisten und Anzeige; UI-Code fragt `S.mode` ab.

## Regeln

- **Turnierlogik nur in `beachturnier/`.** Keine Regeln (Punkte, Paarung, Validierung) in
  JavaScript nachbauen. Die Anzeige bekommt alles Berechnete über `bridge.state()`.
- **Speicherort nur in `web/storage/`.** Admin-Tool und Anzeige sprechen ausschliesslich über
  `load()`, `save()`, `subscribe()` mit dem Speicher. Kein `localStorage`/`fetch` zur
  Turnierdatei ausserhalb dieser Module.
- **Textformat ändern = abwärtskompatibel bleiben.** Alte Dateien müssen weiter lesbar sein
  (`beachturnier/textformat.py`, Tests in `tests/test_textformat.py`).
- **Keine Geheimnisse ins Repo.** `web/config.js` enthält nur die öffentliche Supabase-URL und
  den *publishable key*. Nie `sb_secret_…`/`service_role` (ein Test prüft das).
  Datenbank-Änderungen gehören in `supabase/schema.sql` (idempotent, mehrfach ausführbar).
- **Admin-Tool schlicht und funktional**, die **Anzeige** im 16-Bit-Prügelspiel-Look.
  Das Admin-Tool wird von der Anzeige aus nicht verlinkt.
- **Spieler-Animationen:** Rohmaterial in `fighters-src/<spieler>/`, Ausgabe nur über
  `python3 tools/build_fighters.py` (nicht von Hand in `web/fighters/` legen).
- Keine Build-Kette/Frameworks: einfache `<script>`-Dateien, keine Abhängigkeiten in Python.

## Testen

```bash
python3 -m unittest discover -s tests          # muss immer grün sein (läuft auch auf GitHub)
PYODIDE_DIR=…/node_modules/pyodide node tests/e2e/online.e2e.js   # Browser-Test Online-Modus
```

UI-Änderungen zusätzlich im Browser ansehen (Fernseher ~1366×768 und Handy ~390×844).
Lokal ausprobieren: `python3 tools/build_site.py && cd _site && python3 -m http.server`,
dann `admin.html` und `index.html?menu&lokal` öffnen (ohne `menu` startet der feste Anzeigemodus).

## Veröffentlichen

Push auf `main` → GitHub Actions testet und veröffentlicht auf GitHub Pages
(`https://chriscuttie.github.io/BeachVolleyBattle/` = Anzeigemodus, Menü-Anzeige: `…/?menu`,
Admin: `…/admin.html`).
