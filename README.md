# Beachturnier – Schweizer System mit wechselnden Teams

Backend (reines Python ≥ 3.10, keine Abhängigkeiten) für ein Beachvolleyball-Turnier:

- **Wertung**: 1 Punkt pro Sieg, egal ob 2:0 oder 2:1. Rangliste nach **Schnitt** (Siege ÷ Spiele),
  bei Gleichstand **Satzquote** (Anteil gewonnener Sätze), dann **Buchholz** (Ø Schnitt der
  bisherigen Gegner), zuletzt **Balldifferenz**. Gilt für beide Modi.
- **Resultate immer mit Punkten pro Satz**, geprüft nach Beachvolleyball-Regeln: Satz 1 und 2 bis 21,
  Satz 3 (nur bei 1:1) bis 15, immer 2 Punkte Abstand (z.B. 21:19, 22:20, 15:13).
  Beide Spieler eines Teams bekommen den Sieg bzw. die Niederlage des Teams.
- **Teams wechseln jede Runde** und werden vom Turnierleiter festgelegt
  (optional mit Vorschlag vom System).
- **Paarung nach Schweizer System**: Teamstärke = Summe der Schnitte der beiden Spieler.
  Starke Teams spielen gegen starke, schwache gegen schwache. Court 1 = stärkste Partie.
- **Beliebig viele Runden**: Es gibt kein festes Ende, man startet einfach die nächste Runde.

## Am Turniertag: Text-UI

```
python3 turnier.py sommer.txt        # Windows: py turnier.py sommer.txt
```

Ohne Dateinamen wird `turnier.txt` verwendet. Gibt es die Datei noch nicht, wird sie angelegt.
`hilfe` zeigt alle Befehle. Namen dürfen abgekürzt werden, solange sie eindeutig sind.

```
> spieler Anna, Ben, Carla, David, Eva, Felix, Gina, Hugo, Anna Lena
> geschlecht w Anna, Carla, Eva, Gina, Anna Lena   # optional: für Mixed-Teams
> geschlecht m Ben, David, Felix, Hugo
> courts Court A, Court B             # optional: nur so viele Courts wie vorhanden
> vorschlag zufall                   # Runde 1; danach: vorschlag / vorschlag gemischt
> runde                              # Vorschlag übernehmen – oder: runde Anna+Ben Carla+David ...
=== Runde 1 ===
Court 1:  Anna / Carla ( 0)  vs  Anna Lena / Ben ( 0)   offen
Court 2:  David / Gina ( 0)  vs  Eva / Felix     ( 0)   offen
Pause:    Hugo  (zählt nicht)
> res 1 21:18 17:21 15:12            # Punkte pro Satz, z.B. auch res 1 21:15 21:19
> res 2 0:2
> tabelle                            # -> Screenshot in den Chat
> tausch 1b 2a                       # Paarung übersteuern
> abwesend hugo / anwesend hugo
> res r1c2 21:17 21:19               # Korrektur einer früheren Runde
> undo                               # letzten Befehl rückgängig
```

- Vor **jedem** Befehl wird die Turnierdatei neu gelesen, nach jedem ändernden Befehl gespeichert.
  Handkorrekturen im Editor werden also sofort übernommen.
- Fehlerhafte Eingaben ändern nichts. Ist die Datei von Hand kaputt editiert, meldet das
  Programm die Zeile und arbeitet erst weiter, wenn sie korrigiert ist.
- `undo` funktioniert nur, solange die Datei seither nicht von Hand geändert wurde.
- Vor dem Überschreiben von Resultaten (`tausch`, `verwerfen`) fragt das Programm nach.

## Zwei Turniermodi: Runden oder Feld

Pro Turnier wählbar (Admin-Tool › Spieler › Turniermodus, Text-UI `modus feld`), solange noch
nichts gespielt wurde:

- **Runden** – klassisches Schweizer System: Teams für eine Runde einteilen, alle Partien
  spielen, dann die nächste Runde. Freilos/Pause zählen nicht (weder Sieg noch Spiel).
- **Feld** – keine Runden, **kein Leerlauf**: Sobald auf einem Court ein Endresultat
  eingetragen ist, zeigt das Admin-Tool für diesen Court den Vorschlag fürs nächste Spiel –
  wählbar nach **Spielstärke** oder **Zufall**. Sind mehrere Courts frei, werden ihre Spiele
  **gemeinsam** berechnet (die beste Kombination, nicht Court für Court); ein Klick auf
  Spielstärke, Zufall oder „Neu vorschlagen“ berechnet alle freien Courts neu. **Selbst**
  behält den angezeigten Vorschlag und lässt ihn einzeln ändern – jede Änderung von Hand
  schaltet auf Selbst, der Vorschlag bleibt dann stehen („Alle Plätze leeren“ = ganz von Hand). Spieler antippen und einen anderen (im Vorschlag oder bei den Wartenden) = tauschen;
  dann **▶ Spiel starten** (zu Beginn: „Alle N Spiele starten“). Im Text-UI wird das nächste
  Spiel direkt angesetzt (`weiter A zufall`, oder eigene Teams mit `spiel A Anna+Ben Cleo+Dan`).
  Der Vorschlag folgt diesen Regeln, in dieser Reihenfolge (gilt für Spielstärke und Zufall):
  - **Grenze**: Niemand hat je mehr als **2 Spiele** mehr als ein anderer
    (`spiel-toleranz: 2` in der Datei). Der Spielraum ist nötig, damit sich Teams nicht wiederholen.
  - **Kein Team zweimal**, solange es anders geht (sonst das Team, das am seltensten zusammen
    war). Damit gibt es auch nie dieselbe Partie zweimal.
  - **Möglichst Mixed-Teams**; **Männerteam gegen Frauenteam** wird besonders vermieden
    (ein wiederholtes Team wiegt aber noch schwerer).
  - **Fairness**: Wer weniger gespielt hat (bei Gleichstand: wer am längsten wartet), kommt
    bevorzugt dran – meist liegen die Spielzahlen nur 0–1 auseinander.
  - Nur bei **Spielstärke**: **Schweizer System** – ähnlich starke Spieler (Schnitt)
    auf einem Court, ausgeglichene Teams: starke Teams spielen gegen starke. Bei **Zufall**
    entscheidet hier das Los.
  - Zuletzt: möglichst keine wiederholten Gegner.
  - **Endphase „Ausgleichen & Schluss“** (etwa ein Spiel vor Schluss drücken; Text-UI
    `ausgleich`): Ab dann spielen nur noch die, die am wenigsten Spiele haben – Ausgleich geht
    jetzt vor Mixed und Team-Wiederholung –, bis alle höchstens **1 Spiel** auseinander liegen.
    Danach kommen keine neuen Spiele mehr. Das Admin-Tool zeigt vorher, wie viele
    Ausgleichsspiele es ungefähr braucht.
  - Ändert man den Vorschlag von Hand, zeigt das Admin-Tool Hinweise („spielten schon
    zusammen“, „nicht mixed“); eine schon gespielte Partie startet nur nach Rückfrage.
  - Simulation (16 bzw. 14 Spieler, 2 Courts, 3 Stunden, Endphase 15 min vor Schluss): kein
    Team zweimal, keine Teams ohne Mixed, am Schluss höchstens 1 Spiel Unterschied, das
    letzte Spiel endet im Schnitt ~1 min nach Schluss (`tools/simulate_feld.py`).
  - Rangliste wie im Runden-Modus nach **Schnitt** (Siege ÷ Spiele) – nicht alle haben gleich
    viele Spiele.
  - Wer geht: auf „abwesend“ setzen (wird nicht mehr eingeteilt, Rang bleibt). Wer später
    kommt, bekommt Vorrang, muss aber nicht pausenlos durchspielen.
  - Fehlt jemand beim Aufruf: abwesend setzen (der Vorschlag passt sich an) bzw. ein schon
    gestartetes Spiel streichen.
  - Sofortiges Ende: **Schluss** – laufende Spiele werden fertig gespielt, es kommen keine neuen.
  - Die Anzeige kündigt jedes neue Spiel im ANZEIGEMODUS automatisch mit den
    Fighter-Intros an.
  - Ideal: mindestens 4 × Courts + 2 Spieler (z.B. 10+ auf 2 Courts), sonst wechseln die Teams kaum.

## Anzeige im Browser (GitHub Pages)

`web/` enthält eine Webseite im Look eines 16-Bit-Prügelspiels (dunkel, Gold, Feuer, Blitz).
Im Admin-Tool läuft **derselbe Python-Code** via [Pyodide](https://pyodide.org) direkt im Browser.
Die Turnierdaten liegen wahlweise nur im Browser oder online (siehe „Speicherort“).

**Anzeige für alle Spielenden** (`https://chriscuttie.github.io/BeachVolleyBattle/?menu` – Menüleiste oben mit Symbolen: Pokal = Punktestand, Turnierbaum = Turnier, Pfeil = Preview, Fernseher = Anzeigemodus; Knopf VOLLBILD für den Bildschirm am Feldrand;
im Vollbild verschwindet die Leiste und kommt bei Mausbewegung/Antippen kurz zurück):

**Feste Bildschirme ohne Bedienung** (z.B. Fernseher, bei dem man nur eine URL hinterlegen kann):
startet von selbst (kein PRESS START), ohne Menüleiste und Mauszeiger, bleibt auf einer Ansicht
und aktualisiert sich bei jedem neuen Resultat selbst.

- Rangliste: `https://chriscuttie.github.io/BeachVolleyBattle/?rangliste` – PUNKTESTAND (20 s) und
  RESULTS (15 s, die neuesten Spiele, so viele aufs Bild passen) im Wechsel. Der Punktestand ist
  einspaltig; passt er nicht aufs Bild, wird seitenweise übergeblendet (16 Spieler passen auf eine Seite).
- Anzeigemodus: `https://chriscuttie.github.io/BeachVolleyBattle/` (ohne Zusatz; `?anzeigemodus` geht auch) – nur die Courts bzw.
  Partien im Wechsel, inkl. Fighter-Intros neuer Spiele im Feld-Modus (Punktestand und Resultate
  stehen ja auf dem Ranglisten-Bildschirm)


1. **PUNKTESTAND**: Rangliste mit Avataren (Schnitt, Spiele, Siege-Niederlagen, Sätze, Buchholz), umschaltbar **PLAYER** / **TEAM** (siehe „Team-Wertung“).
2. **TURNIER**: oben die nächste bzw. laufende Runde, darunter alle gespielten Runden mit Resultaten.
3. **PREVIEW**: kündigt die eingeteilte Runde an – „ROUND 2“, dann pro Spiel „GAME 1“: leerer
   Bildschirm mit Blitz in der Mitte, Spieler 1 · AND · Spieler 2 · VERSUS · Spieler 3 · AND ·
   Spieler 4, mit Sounds. Am Ende „FIGHT!“, danach geht es automatisch in den ANZEIGEMODUS.
4. **ANZEIGEMODUS**: läuft im Hintergrund. Zeigt die VS-Bilder aller Partien der Runde im
   10-Sekunden-Takt (entschiedene Partien mit WIN und Satzresultaten), danach 20 Sekunden den
   Punktestand – und wieder von vorn. Neue Resultate erscheinen beim nächsten Bild automatisch.
   Bei fertigen Spielen steht statt VS das Satzresultat (z.B. 2:0) gross in der Mitte,
   im Feld-Modus der Court gross oben.
   Im Feld-Modus ein Bild pro Court: ist ein Court frei (Spiel fertig, nächstes noch nicht
   gestartet), zeigt er das letzte Spiel dort mit Resultat – auch unter TURNIER.
   Danach im Feld-Modus ein Bild RESULTS mit den letzten fertigen Spielen, dann der Punktestand.

**Admin-Tool** – eigene Adresse, nicht von der Anzeige aus verlinkt:
`https://chriscuttie.github.io/BeachVolleyBattle/admin.html`. Schlicht und funktional:

- **Runde**: Teams vorschlagen lassen (Zufall / ähnlich stark / gemischt) oder **Selbst** bilden
  (zwei Spieler ohne Team antippen = neues Team, ✕ löst ein Team auf), Spieler antippen zum
  Tauschen, Runde starten (die Gegner bestimmt das System). Danach „▶ Preview auf Anzeige“.
  Resultate pro Court in einer kleinen Tabelle (Teams als Zeilen, Sätze als Spalten); Satz 3
  wird bei 2:0 gesperrt, ungültige Resultate werden mit Erklärung abgelehnt. Sind erst ein oder
  zwei Sätze eingetragen, wird ein **Zwischenstand** gespeichert: Er erscheint auf der Anzeige
  („LIVE 1:0 · 21:18“), die Partie bleibt offen und zählt erst mit dem Endresultat. „tauschen“ bei zwei
  Teams tauscht sie; „Runde verwerfen“.
- **Spieler**: hinzufügen (mehrere mit Komma, Geschlecht gleich mit: `Anna (w), Ben (m)`),
  m/w-Schalter pro Spieler, anwesend/abwesend, umbenennen, entfernen, Turniername,
  **Courts** (siehe unten).
- **Verlauf**: abgeschlossene Runden, Resultate ändern oder löschen.
- **Datei**: die Turnierdatei, direkt bearbeitbar, herunter-/hochladen, neues Turnier.
- Oben: Status, **Rückgängig**, **Anzeige öffnen**.

**Speicherort – Lokal oder Online** (Admin-Tool › Datei › Speicherort, oben im Kopf sichtbar):

| | **Online** (empfohlen am Turnier) | **Lokal** |
|---|---|---|
| Turnierdatei liegt | bei Supabase (Internet) | nur in diesem Browser |
| Anzeige | `…/BeachVolleyBattle/?menu` – auf **jedem Handy**, live, ohne Python (lädt in 1–2 s) | `…/BeachVolleyBattle/?menu&lokal` – nur **im selben Browser** wie das Admin-Tool |
| Admin | mit E-Mail + Passwort anmelden | ohne Konto |
| Ohne Netz | Admin arbeitet weiter, Änderungen werden nachgeholt; Handys zeigen „OFFLINE“ und den letzten Stand | geht, solange die Seite geladen ist |

- Wechsel zu Online: Ist online noch nichts gespeichert, bietet das Admin-Tool an, das aktuelle
  lokale Turnier hochzuladen. Lokale Daten bleiben im Modus Lokal erhalten.
- Ändert ein zweites Admin-Gerät gleichzeitig etwas, fragt das Admin-Tool, welche Version gilt.
- „Preview auf Anzeige“ / „Anzeigemodus starten“ steuern die Anzeige, die **im selben
  Browser** offen ist (z.B. Laptop am Fernseher) – in beiden Modi.
- Einrichtung (einmalig): [supabase/README.md](supabase/README.md).

**Avatare**: Bilder in den Ordner `web/avatars/` legen, Dateiname = Spielername wie im System,
z.B. `Anna.jpg` oder `Anna Lena.png` (Gross-/Kleinschreibung egal; jpg, png, webp, gif).
Ideal sind quadratische Porträts, mind. ca. 200×200 Pixel, Gesicht eher im oberen Teil.
Die Bilder werden bewusst leicht verpixelt angezeigt (Retro-Look). Wer kein Bild hat, bekommt
automatisch ein Pixel-Gesicht. Die mitgelieferten Bilder (Anna, Carla, Eva,
Gina) sind **Platzhalter** – einfach löschen oder ersetzen.

**Charakter-Vorstellung (Fighter)**: Jeder Spieler kann eine eigene Animation bekommen, die in
der PREVIEW vor dem VS-Bild abgespielt wird (fliegt herein, Blitz, Aura, Funken, Name in
Teamfarbe). Pro Spieler gibt es einen Ordner, **Ordnername = Spielername** (Gross-/Kleinschreibung
egal, `oe` passt auch zu `ö`, z.B. `doerte` → „Dörte“):

    fighters-src/jonas/original.gif     Rohmaterial (GIF, WebP, MP4 oder Bild) – wird nicht veröffentlicht
    fighters-src/jonas/settings.json    optional: Porträt-Ausschnitt
    web/fighters/jonas/intro.mp4        fertige Animation (erzeugt)
    web/fighters/jonas/avatar.jpg       Porträt für VS-Bild und Punktestand (erzeugt)

Neue oder geänderte Rohdateien aufbereiten (braucht Pillow und [ffmpeg](https://ffmpeg.org)):

    pip install pillow
    python3 tools/build_fighters.py          # alle geänderten
    python3 tools/build_fighters.py jonas    # nur einen

`settings.json` legt fest, welcher Ausschnitt zum Porträt wird, z.B.
`{"frame": 4, "focus": [0.6, 0.17], "zoom": 3}`: `frame` = welches Bild der Animation,
`focus` = Kopfposition X,Y (0..1 von links/oben), `zoom` = wie eng (1 = ganze Bildhöhe).
Spieler ohne Fighter-Ordner bekommen ihr Bild aus `web/avatars/` bzw. ein Pixel-Gesicht und
erscheinen ohne Intro direkt im VS-Bild.

Die Turnierdatei liegt im `localStorage` des Browsers, also **nur auf diesem Gerät**.
Backup über DATEI › DOWNLOAD; mit UPLOAD lässt sie sich auf einem anderen Gerät oder im
Text-UI auf dem Laptop weiterverwenden (gleiches Format).

Beim ersten Öffnen lädt der Browser Python (~10 MB, danach im Cache).

**Lokal ausprobieren:**

```
python3 tools/build_site.py
python3 -m http.server -d _site 8000     # dann http://localhost:8000 öffnen
```

**Veröffentlichen:** Der Workflow `.github/workflows/pages.yml` führt bei jedem Push auf `main`
die Tests aus und veröffentlicht danach die Seite. Einmalig im Repository auf GitHub:
*Settings › Pages › Build and deployment › Source: GitHub Actions*.

## Turnierdatei – die einzige Quelle der Wahrheit

Alles steht in **einer Textdatei** (z.B. `turnier.txt`): Spieler, Einstellungen, alle Runden
und Resultate. Punkte und Rangliste werden nie gespeichert, sondern immer daraus berechnet.
Die Datei kann jederzeit von Hand korrigiert werden – oder im Notfall ganz ohne Programm
weitergeführt werden (Stift-und-Papier-tauglich).

```
turnier: Sommer-Beachturnier
courts: Court A, Court B

spieler:
  Anna (w)
  Ben (m)
  Hugo (m, abwesend)
  ...

runde 1:
  spiel 1 (Court A):  Anna / Ben     vs  Carla / David    21:18 17:21 15:12
  spiel 2 (Court B):  Eva / Felix    vs  Gina / Hugo      21:15 21:19
  spiel 3 (Court A):  Ida / Jan      vs  Kurt / Lea       -
  freilos:  Mia / Nico
  pause:    Otto
```

- Resultat aus Sicht des **ersten** Teams: Punkte pro Satz, z.B. `21:18 17:21 15:12`. `-` = offen.
  Zwischenstand einer laufenden Partie: `21:18 läuft` (nur fertige Sätze; zählt noch nicht).
  Auch Handeinträge werden nach den Beachvolleyball-Regeln geprüft (Fehler mit Zeilennummer).
- Teams mit `/` oder `+`, Gegner mit `vs`. Spieler unter `spieler:` einzeln oder mit Komma.
- `freilos` = Team ohne Gegner, `pause` = Spieler ohne Team; beides zählt nicht für die Wertung.
  Die Zeile `freilos-punkte: N` aus älteren Dateien wird ignoriert.
  Wer in einer Runde nirgends steht, bekommt für diese Runde nichts.
- Sobald das Programm eine Runde paart, steht sie mit `-` (offen) in der Datei. Die Paarungen
  dürfen dort direkt geändert werden (Teams, Gegner, Courts, `freilos`, `pause`); das Programm
  verwendet beim nächsten Befehl die Datei-Version. Wer aktiv ist, aber in der aktuellen Runde
  nirgends steht, wird bei `zeigen` mit „Achtung“ gemeldet.
- `courts:` listet die vorhandenen Courts; `spiel 3 (Court A)` = dritte Partie, auf Court A.
  Ohne `courts:` hat jede Partie ihren eigenen Court und die Zeile heisst `court 3:` (so wie in
  älteren Dateien – die bleiben lesbar).
- `(manuell)` hinter `runde N` markiert von Hand übersteuerte Paarungen (nur Info).
- Gross-/Kleinschreibung und Einrückung sind egal, `#` leitet einen Kommentar ein.
  Eigene Kommentare gehen aber beim nächsten Speichern durch das Programm verloren.
- Namen dürfen Leerzeichen enthalten, aber keines von `/ + : , # ( )` und nicht das Wort `vs`.
- Tippfehler werden beim Laden mit Zeilennummer gemeldet, z.B.
  `Zeile 17: Spieler 'Dvid' unbekannt (Tippfehler? sonst unter 'spieler:' eintragen)`.
- Geschrieben wird atomar: die Datei ist auch bei Absturz oder leerem Akku nie halb geschrieben.

**Wichtig für das spätere Text-UI**: Das Programm liest die Datei vor jedem Befehl neu ein und
speichert danach. So gehen Handkorrekturen nicht verloren, auch wenn das Programm läuft
(nur nicht gleichzeitig im Editor und im Programm ändern).

## Regeln im Detail

**Team-Wertung** (PUNKTESTAND › TEAM, im Text-UI `tabelle teams`): nur Team-Kombinationen, die
wirklich zusammen gespielt haben, und nur die Partien, die sie zusammen gespielt haben
Reihenfolge: Schnitt (Siege ÷ Spiele) → Satzquote → Balldifferenz → mehr gemeinsame Spiele.

**Mixed-Teams**: Ist bei den Spielern m/w erfasst (Admin-Tool › Spieler, Text-UI
`geschlecht Anna w`, oder in der Datei `Anna (w)`), bilden die automatischen Team-Vorschläge
**so viele Mixed-Teams wie möglich**. Vorrang davor hat nur: **kein Team zweimal**, solange es
anders geht (und in beiden Modi nie dieselbe Partie zweimal). Erst danach zählt die Rang-Nähe
(bzw. stark+schwach). Spieler ohne Angabe passen zu allen. Teams im Entwurf, die schon
zusammen gespielt haben, zeigt das Admin-Tool als Hinweis an. Bei ungerader Anzahl pausiert weiterhin, wer am wenigsten pausiert hat;
bei Gleichstand jemand aus dem Geschlecht in der Überzahl. Das Admin-Tool zeigt im Entwurf
„x von y Teams mixed“ und warnt, wenn nach Handänderungen weniger möglich wären.

**Courts**: Ohne Court-Liste bekommt jede Partie ihren eigenen Court (Court 1 = stärkste
Partie). Mit Liste (Admin-Tool › Spieler › Courts, Text-UI `courts Court A, Court B`):
Reichen die Courts, werden sie der Reihe nach vergeben. Gibt es **weniger Courts als Partien**,
werden die Partien **zufällig** und gleichmässig verteilt – z.B. 3 Partien auf 2 Courts: ein
Court hat zwei Partien nacheinander. Die Reihenfolge auf einem Court folgt der Spielnummer
(Anzeige: `COURT A #2` = zweite Partie dort; Admin-Tool: „2. von 2“). Im Admin-Tool lässt sich
eine offene Partie per Auswahl auf einen anderen Court legen (Text-UI `court 3 B`). Wird ein
Court aus der Liste entfernt, werden nur dessen offene Partien neu verteilt.

**Rangliste** (in dieser Reihenfolge, beide Modi): Schnitt (Siege ÷ Spiele) → Satzquote
(gewonnene ÷ alle Sätze) → Buchholz (Ø Schnitt aller bisherigen Gegner) → Balldifferenz.
Quoten statt Summen: Wer aussetzt (Freilos, Pause, abwesend), wird weder belohnt noch bestraft.
Abwesende stehen ohne Rang ganz unten (Anzeige „ABW.“, Admin/Text-UI „abw.“).

**Paarung**: Gesucht wird die Paarung mit den geringsten Gesamtkosten, wobei pro Partie gilt:
`Kosten = (Stärkedifferenz der Teams)² + rematch_penalty × frühere Begegnungen als Gegner`,
wobei Teamstärke = Summe der Schnitte × 3 × gespielte Runden (gleiche Grössenordnung wie früher
die Punkte; wer noch nie gespielt hat, zählt als Mittelfeld),
dazu eine sehr hohe Strafe für eine identische Partie (dieselben zwei Teams wie früher) und
eine hohe für Männerteam gegen Frauenteam (wiegt mehr als die Punktnähe).
„Frühere Begegnungen“ zählt auf Spielerebene: Haben A und X schon gegeneinander gespielt,
kostet es Strafe, wenn das Team von A wieder auf das Team von X trifft. Bis 24 Teams
(48 Spieler) wird exakt optimiert, darüber mit einer schnellen Näherung.
Bei Gleichstand (z.B. in Runde 1) wird die Reihenfolge der eingegebenen Teams verwendet.

**Aussetzen**:
- Ungerade Anzahl Teams → ein Team bekommt ein Freilos (das Team, das bisher am wenigsten
  ausgesetzt hat; bei Gleichstand das schwächste).
- Aktive Spieler, die in keinem Team eingeteilt sind, setzen ebenfalls aus.
- Beide Fälle zählen nicht für die Wertung (weder Sieg noch Spiel, Schnitt bleibt gleich).
- Abwesende Spieler mit `t.set_active(pid, False)` deaktivieren – sie bekommen nichts.
  Spät ankommende Spieler können jederzeit mit `add_player` dazukommen.

**Team-Vorschlag** `t.suggest_teams(mode="similar" | "balanced")`:
`similar` = ähnliche Ränge zusammen (1+2, 3+4, …), `balanced` = stark mit schwach (1+n, …).
Wiederholte Partner werden vermieden (Vorrang vor Mixed). Gibt `(teams, pausierende_spieler)` zurück.

**Paarungen von Hand übersteuern** (immer die aktuelle Runde):

```python
# Komplett neu festlegen (Court-Reihenfolge; Teams dürfen auch neu gemischt werden)
t.set_pairings([(("p1", "p2"), ("p7", "p8")), (("p3", "p4"), ("p5", "p6"))],
               bye_team=None)

# Oder zwei Teams tauschen (z.B. Drag & Drop im UI); "bye" = Freilos-Team
t.swap_teams("R2-C1", "b", "R2-C3", "a")
t.swap_teams("bye", "", "R2-C2", "a")
```

Partien, die dabei unverändert bleiben (gleiche zwei Teams), behalten ihr Ergebnis, auch wenn sie
den Court wechseln. Würde ein bereits eingetragenes Ergebnis wegfallen, verweigert das System die
Änderung, ausser man gibt `force=True` an. Wer in keiner Partie und nicht im Freilos-Team steht,
setzt aus (bekommt `bye_points`). Übersteuerte Runden sind mit `round.manual = True` markiert.

**Korrekturen**: Ergebnisse jeder Runde können jederzeit überschrieben (`record_result`) oder
gelöscht (`clear_result`) werden; die Rangliste wird immer aus allen Ergebnissen neu berechnet.
`cancel_round()` verwirft die letzte Runde (z.B. um die Teams neu einzuteilen).

## Für Entwickler (und KIs)

Aufbau, Datenfluss, Speicher-Module, Python-Schnittstelle und Tests: [docs/ARCHITEKTUR.md](docs/ARCHITEKTUR.md).
Kurzregeln für KI-Assistenten: [AGENTS.md](AGENTS.md).
