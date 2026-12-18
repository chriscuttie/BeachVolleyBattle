// Beach Volley Battle – Admin-Tool (admin.html): Runden einteilen, Resultate, Spieler, Turnierdatei.
// Schlicht und funktional. Das Python-Backend (bridge) hält die Turnierdatei; nach jeder Änderung
// wird sie gespeichert – je nach Modus im Browser (LocalStore) oder online (OnlineStore),
// siehe "Speicherort" unten und docs/ARCHITEKTUR.md. Die Anzeige bekommt Befehle über einen
// BroadcastChannel (gleicher Browser).

const STORE_TAB = "beachturnier.admin.tab";
const TABS = ["round", "players", "history", "file"];
const SET_HEADS = ["Satz 1", "Satz 2", "Satz 3"];

let draft = null;    // Team-Entwurf: {mode, teams: [[id,id],…], resting: [id]}
let picked = null;   // ausgewählter Spieler im Entwurf: {list: "teams"|"resting", i, k}
let swapPick = null; // ausgewähltes Team zum Tauschen: {match: id|"bye", side: "a"|"b"}
let editing = null;  // Partie mit offenem "Ändern"
let fileDirty = false;
const scoreDrafts = {}; // match_id -> [[a1, a2, a3], [b1, b2, b3]] als Text
const scoreErrors = {}; // match_id -> Fehlermeldung

let channel = null;
try { channel = new BroadcastChannel(CHANNEL_NAME); } catch { /* nicht unterstützt */ }

// ------------------------------------------------------------------ Start & Zustand

async function boot() {
  try {
    await loadBridge(null);
  } catch (err) {
    console.error(err);
    $("#loading-text").textContent = "Fehler beim Laden: " + (err.message || err);
    return;
  }
  $("#loading-screen").hidden = true;
  if (MODE === "online" && !OnlineStore.session) { showLogin(); return; }
  await (MODE === "online" ? enterOnline() : enterLocal());
  showApp();
}

function showApp() {
  $("#login-screen").hidden = true;
  $("#app").hidden = false;
  refresh();
  const saved = recall(STORE_TAB);
  showTab(S.players.length < 4 ? "players" : TABS.includes(saved) ? saved : "round");
}

/** Nach jeder Änderung: Zustand lesen, speichern, alles neu zeichnen. */
function refresh() {
  readState();
  persist();
  renderStatus();
  renderSync();
  renderRound();
  renderPlayers();
  renderHistory();
  $("#undo").disabled = !S.can_undo;
}

// ------------------------------------------------------------------ Speicherort (Lokal / Online)

const STORE_MODE = "beachturnier.admin.mode";
const ONLINE_CACHE = "beachturnier.online.cache"; // {file, version, pending}: weiterarbeiten ohne Netz
let MODE = recall(STORE_MODE) === "online" && OnlineStore.configured ? "online" : "local";
let savedFile = null;  // zuletzt erfolgreich gespeicherter Stand
let pending = false;   // online: Änderung noch nicht hochgeladen
let saving = false;
let connected = true;

function enterLocal() {
  MODE = "local";
  store(STORE_MODE, MODE);
  return LocalStore.load().then(({ file }) => adopt(file));
}

async function enterOnline() {
  MODE = "online";
  store(STORE_MODE, MODE);
  OnlineStore.fields = "file,state"; // state nur beim Start, um einen veralteten Stand zu erkennen
  let cache = null;
  try { cache = JSON.parse(recall(ONLINE_CACHE)); } catch { /* kein Cache */ }
  try {
    const { file, state } = await OnlineStore.load();
    OnlineStore.fields = "file";
    connected = true;
    if (cache && cache.pending && cache.version === OnlineStore.version) {
      adopt(cache.file, { pending: true }); // offline gemachte Änderungen, online seither unverändert
    } else {
      adopt(file); // leer online -> neues Turnier, wird erst bei der ersten Änderung hochgeladen
      // Die Anzeige zeigt den gespeicherten, fertig berechneten Zustand. Nach einem Update der
      // Turnierlogik (z.B. neue Wertung) ist er veraltet -> mit der aktuellen Berechnung neu speichern.
      if (file && state && !S.error && stableJson(state) !== stableJson(S)) {
        savedFile = null;
        persist();
      }
    }
  } catch (err) {
    OnlineStore.fields = "file";
    if (!err.offline || !cache) throw err;
    connected = false;  // ohne Netz mit dem letzten Stand weiterarbeiten
    OnlineStore.version = cache.version;
    adopt(cache.file, { pending: cache.pending });
    toast("Keine Verbindung – du arbeitest mit dem letzten Stand, Änderungen werden nachgeholt", "err");
  }
}

/** Turnierdatei übernehmen (geladen oder von anderswo geändert) und als gespeichert markieren. */
function adopt(file, { pending: isPending = false } = {}) {
  bridge.start(file || null);
  savedFile = isPending ? null : bridge.read_file();
  pending = isPending;
  draft = null;
  clearScoreDrafts();
  if (!$("#app").hidden) refresh(); else { readState(); persist(); }
}

/** Speichert, wenn sich die Datei seit dem letzten Speichern geändert hat. */
async function persist() {
  const file = bridge.read_file();
  if (file === savedFile) return;
  if (MODE === "local") {
    await LocalStore.save(file);
    savedFile = file;
    return;
  }
  pending = true;
  cacheOnline(file);
  if (S.error) return; // fehlerhafte Datei nicht veröffentlichen – erst im Tab Datei korrigieren
  if (saving) return; // läuft schon; danach wird nochmals verglichen
  saving = true;
  renderSync();
  const res = await OnlineStore.save(file, S);
  saving = false;
  connected = !res.offline;
  if (res.ok) {
    savedFile = file;
    pending = bridge.read_file() !== file;
    cacheOnline(bridge.read_file());
    if (pending) persist();
  } else if (res.conflict) {
    await resolveConflict();
  } else if (!res.offline) {
    toast(res.error, "err");
    if (!OnlineStore.session) showLogin();
  }
  renderSync();
}

/** JSON mit sortierten Schlüsseln (die Datenbank ordnet sie um), ohne can_undo (pro Gerät). */
function stableJson(value) {
  const norm = (v) => Array.isArray(v) ? v.map(norm)
    : v && typeof v === "object" ? Object.fromEntries(Object.keys(v).filter((k) => k !== "can_undo").sort().map((k) => [k, norm(v[k])]))
      : v;
  return JSON.stringify(norm(value));
}

function cacheOnline(file) {
  store(ONLINE_CACHE, JSON.stringify({ file, version: OnlineStore.version, pending }));
}

/** Jemand anderes hat online gespeichert, während hier eine Änderung offen war. */
async function resolveConflict() {
  let remote;
  try { remote = await OnlineStore.load(); } catch { return; } // offline: später nochmals
  const mine = bridge.read_file();
  if (remote.file === mine) { savedFile = mine; pending = false; cacheOnline(mine); return; }
  const keepMine = confirm("Das Online-Turnier wurde inzwischen auf einem anderen Gerät geändert.\n\n"
    + "OK = DEINE Version hochladen (die andere Änderung geht verloren)\n"
    + "Abbrechen = die ONLINE-Version übernehmen (deine letzte Änderung geht verloren)");
  if (keepMine) {
    savedFile = null;
    persist(); // OnlineStore.version ist jetzt die aktuelle -> speichern klappt
  } else {
    adopt(remote.file);
    toast("Online-Version übernommen");
  }
}

// Offline gemachte Änderungen regelmässig nachholen
setInterval(() => { if (MODE === "online" && pending && !saving && bridge) persist(); }, 5000);

// Änderungen von anderswo übernehmen (online: anderes Gerät; lokal: anderer Tab im selben Browser)
OnlineStore.onStatus = (ok) => { if (ok !== connected) { connected = ok; renderSync(); } };
if (OnlineStore.configured) {
  OnlineStore.subscribe(({ file }) => {
    if (MODE !== "online" || !bridge || $("#app").hidden) return false;
    if (pending || saving) return false; // eigene Änderung offen -> beim Speichern gibt es einen Konflikt-Dialog
    if (file !== bridge.read_file()) { adopt(file); toast("Änderung von einem anderen Gerät übernommen"); }
    return true;
  });
}
LocalStore.subscribe(({ file }) => {
  if (MODE === "local" && bridge && file !== bridge.read_file()) adopt(file);
});

async function switchMode(target) {
  if (target === MODE) return;
  if (target === "local") {
    await enterLocal();
    toast("Lokal: Daten nur in diesem Browser");
    return;
  }
  if (!OnlineStore.configured) { toast("Online-Speicher ist nicht eingerichtet (web/config.js)", "err"); return; }
  if (!OnlineStore.session) { showLogin(); return; }
  await goOnline();
}

/** Nach Anmeldung bzw. Umschalten: online laden; ist online noch nichts, das aktuelle Turnier anbieten. */
async function goOnline() {
  const before = bridge.read_file();
  const hadPlayers = S && S.players && S.players.length > 0;
  try {
    await enterOnline();
  } catch (err) {
    toast(err.message, "err");
    return;
  }
  if (OnlineStore.version === 0 && hadPlayers
      && confirm("Online ist noch kein Turnier gespeichert. Das aktuelle (lokale) Turnier hochladen?")) {
    bridge.write_file(before);
    savedFile = null;
  }
  const empty = OnlineStore.version === 0 && savedFile !== null;
  if ($("#app").hidden) showApp(); else refresh();
  toast(empty ? "Online ist noch leer – neues Turnier" : OnlineStore.version === 0 ? "Turnier wird hochgeladen" : "Online-Turnier geladen");
}

function showLogin() {
  $("#app").hidden = true;
  $("#login-screen").hidden = false;
  $("#login-msg").textContent = "";
  $("#login-email").value = $("#login-email").value || (OnlineStore.session && OnlineStore.session.email) || "";
  ($("#login-email").value ? $("#login-password") : $("#login-email")).focus();
}

async function login(e) {
  e.preventDefault();
  const msg = $("#login-msg");
  msg.textContent = "Anmelden …";
  try {
    await OnlineStore.signIn($("#login-email").value.trim(), $("#login-password").value);
    $("#login-password").value = "";
    msg.textContent = "";
    await goOnline();
  } catch (err) {
    msg.textContent = err.message;
  }
}

function logout() {
  OnlineStore.signOut();
  enterLocal().then(() => { toast("Abgemeldet – weiter im Modus Lokal"); refresh(); });
}

function renderSync() {
  const btn = $("#sync");
  const [label, cls] = MODE === "local" ? ["Lokal", "local"]
    : !connected ? ["Online · keine Verbindung", "warn"]
    : pending && S && S.error ? ["Online · Datei fehlerhaft, nicht gespeichert", "warn"]
    : saving || pending ? ["Online · speichert …", "busy"]
    : ["Online · gespeichert", "ok"];
  btn.textContent = label;
  btn.className = "sync " + cls;
  $("#open-display").href = MODE === "local" ? "./?menu&lokal" : "./?menu";
  renderModeInfo();
}

function renderModeInfo() {
  document.querySelectorAll("#mode-switch button").forEach((b) => b.classList.toggle("on", b.dataset.mode === MODE));
  const box = $("#mode-info");
  const displayUrl = new URL(MODE === "local" ? "./?menu&lokal" : "./?menu", location.href).href;
  if (MODE === "local") {
    box.replaceChildren(el("p", { class: "muted small" },
      "Die Turnierdatei liegt nur in diesem Browser. Die Anzeige muss im selben Browser laufen: ",
      el("a", { href: displayUrl, target: "beachvolleybattle-display" }, displayUrl),
      ". Funktioniert ohne Online-Konto."));
    return;
  }
  const s = OnlineStore.session;
  box.replaceChildren(
    el("p", { class: "small" }, "Link für alle Handys: ", el("a", { href: displayUrl, target: "_blank" }, displayUrl), " ",
      el("button", { class: "link", onclick: () => navigator.clipboard.writeText(displayUrl).then(() => toast("Link kopiert")) }, "kopieren")),
    el("p", { class: "muted small" }, `Angemeldet als ${s && s.email ? s.email : "Admin"} · `,
      el("button", { class: "link", onclick: logout }, "Abmelden")),
    el("p", { class: "muted small" }, "Jede Änderung wird sofort online gespeichert. Ohne Netz arbeitest du weiter; "
      + "die Änderungen werden nachgeholt, sobald die Verbindung zurück ist."));
}

/** Aktion im Backend ausführen; Fehler/Erfolg als Hinweis, danach neu zeichnen. */
function act(name, args = {}, { quiet = false } = {}) {
  const res = JSON.parse(bridge.api(name, JSON.stringify(args)));
  // Gemerkte Satz-Eingaben passen nach Team-/Rundenwechsel evtl. nicht mehr zu den Teams
  if (res.ok && ["swap_teams", "start_round", "cancel_round", "cancel_game", "undo"].includes(name)) clearScoreDrafts();
  if (!res.ok) toast(res.error, "err");
  else if (res.message && !quiet) toast(res.message);
  refresh();
  return res;
}

function sendToDisplay(view, label) {
  if (!channel) { toast("Dieser Browser unterstützt die Fernsteuerung der Anzeige nicht", "err"); return; }
  channel.postMessage({ view });
  toast(`${label} – auf der Anzeige (muss in diesem Browser offen und gestartet sein)`);
}

function renderStatus() {
  $("#tournament-title").textContent = S.error ? "Beach Volley Battle" : S.name;
  const box = $("#status");
  if (S.error) { box.textContent = "Turnierdatei fehlerhaft"; return; }
  const r = currentRound();
  const active = activePlayers().length;
  $('.tab[data-tab="round"]').textContent = S.mode === "feld" ? "Spiele" : "Runde";
  if (S.mode === "feld") {
    const done = S.games.filter((g) => g.result).length;
    box.replaceChildren(el("b", {}, `${active} Spieler`), " aktiv · ", el("b", {}, "Feld-Modus"),
      ` · ${done} Spiele fertig` + (S.closed ? " · Schluss" : S.finale && S.finale.active ? " · Endphase" : ""));
    return;
  }
  box.replaceChildren(
    el("b", {}, `${active} Spieler`), " aktiv · ",
    r ? el("b", {}, `Runde ${r.number}`) : "noch keine Runde",
    r ? ` · ${doneCount(r)} von ${r.matches.length} Resultaten` : "");
}

// ------------------------------------------------------------------ Tabs

function showTab(name) {
  if (fileDirty && !$("#tab-file").hidden && name !== "file") {
    if (confirm("Änderungen an der Turnierdatei speichern?")) saveFile();
    else fileDirty = false;
  }
  document.querySelectorAll(".tab").forEach((t) => t.classList.toggle("active", t.dataset.tab === name));
  for (const tab of TABS) $("#tab-" + tab).hidden = tab !== name;
  store(STORE_TAB, name);
  swapPick = null;
  picked = null;
  if (name === "round") renderRound();
  if (name === "file") loadFile();
  if (name === "players" && !S.players.length) $("#player-name").focus();
}

// ------------------------------------------------------------------ Runde

function renderRound() {
  const box = $("#tab-round");
  if (S.error) {
    box.replaceChildren(el("div", { class: "notice err" }, "Die Turnierdatei ist fehlerhaft:\n" + S.error),
      el("button", { class: "btn", onclick: () => showTab("file") }, "Zur Datei"));
    return;
  }
  if (S.mode === "feld") { box.replaceChildren(feldView()); return; }
  const running = runningRound();
  box.replaceChildren(running ? runningView(running) : setupView());
}

// ---- Feld-Modus: keine Runden; jeder freie Court bekommt einen Vorschlag, der vor dem Start angepasst werden kann

// Vorschläge für freie Courts – wie der Runden-Entwurf: erst ansehen/anpassen, dann starten.
// Nur im Browser gehalten; ins Turnier kommt ein Spiel erst mit "Spiel starten".
let proposals = {};       // Court -> {mode, teams: [[id|null, id|null], [..]], forced, error}
let fpick = null;         // ausgewählt: {court, t, k} (Platz im Vorschlag) oder {waiting: id}
let lastAuto = "similar"; // zuletzt gewählte automatische Art: "similar" | "random"
const FELD_MODES = [["similar", "Spielstärke"], ["random", "Zufall"], ["manual", "Selbst"]];

const proposalIds = (p) => p.teams.flat().filter(Boolean);
const proposalFull = (p) => p.teams.flat().every(Boolean);
const freeCourts = () => S.court_status.filter((c) => !c.game).map((c) => c.name);

/** Automatische Vorschläge (Spielstärke/Zufall) für diese Courts gemeinsam berechnen – die
 *  beste Kombination aller Spiele, nicht Court für Court (Backend: suggest_games). */
function computeAuto(courts, mode) {
  if (!courts.length) return;
  const exclude = Object.entries(proposals).filter(([c]) => !courts.includes(c)).flatMap(([, p]) => proposalIds(p));
  const res = JSON.parse(bridge.api("suggest_games", JSON.stringify({ mode, count: courts.length, exclude })));
  const games = res.ok ? res.games : [];
  courts.forEach((court, i) => {
    const forced = Boolean(proposals[court] && proposals[court].forced);
    proposals[court] = games[i] ? { mode, teams: games[i], forced }
      : { mode, teams: [[null, null], [null, null]], forced, error: res.ok ? "Zu wenige wartende Spieler" : res.error };
  });
}

/** Spielstärke/Zufall/„Neu vorschlagen“: alle freien Courts neu berechnen (auch „Selbst“).
 *  Selbst: dieser Vorschlag bleibt stehen und lässt sich einzeln ändern. */
function chooseMode(court, mode) {
  fpick = null;
  if (mode === "manual") {
    const p = proposals[court];
    if (!p || !proposalIds(p).length) computeAuto([court], lastAuto);
    proposals[court].mode = "manual";
    proposals[court].error = null;
    return;
  }
  lastAuto = mode;
  computeAuto(freeCourts().filter((c) => proposals[c] || !S.no_new_games), mode);
}

/** Vorschläge an den aktuellen Stand anpassen. Automatische Vorschläge werden gemeinsam neu
 *  berechnet, sobald ein Court frei wird oder jemand darin nicht mehr wartet; „Selbst“ bleibt
 *  (nur wer nicht mehr wartet, verschwindet daraus). */
function syncProposals() {
  const free = freeCourts();
  for (const court of Object.keys(proposals)) {
    if (!free.includes(court) || (S.no_new_games && !proposals[court].forced)) delete proposals[court];
  }
  const waiting = new Set(S.waiting);
  const manualIds = new Set();
  for (const p of Object.values(proposals)) {
    if (p.mode !== "manual") continue;
    p.teams = p.teams.map((team) => team.map((id) => (id && waiting.has(id) && !manualIds.has(id) ? id : null)));
    proposalIds(p).forEach((id) => manualIds.add(id));
  }
  const auto = free.filter((c) => (proposals[c] ? proposals[c].mode !== "manual" : !S.no_new_games));
  const outdated = auto.some((c) => {
    const p = proposals[c];
    // fehlt, Fehler (z.B. Endphase: wer ein Spiel braucht, spielte gerade) oder Spieler weg
    return !p || p.error || proposalIds(p).some((id) => !waiting.has(id) || manualIds.has(id));
  });
  if (outdated) computeAuto(auto, lastAuto);
}

function feldView() {
  const parts = [];
  const courts = S.court_status;
  const active = activePlayers().length;
  if (!courts.length) {
    return el("div", { class: "card" },
      el("p", {}, "Im Feld-Modus braucht es eine Court-Liste."),
      el("button", { class: "btn primary", onclick: () => showTab("players") }, "Courts eintragen"));
  }
  if (active < 4) {
    return el("div", { class: "card" },
      el("p", {}, "Es braucht mindestens 4 anwesende Spieler."),
      el("button", { class: "btn primary", onclick: () => showTab("players") }, "Spieler erfassen"));
  }
  syncProposals();
  const started = S.games.length > 0;
  const ready = Object.entries(proposals).filter(([, p]) => proposalFull(p));
  const head = el("div", { class: "card" },
    el("div", { class: "card-head" },
      el("h2", {}, started ? "Spielbetrieb" : "Spiele starten"),
      el("span", { class: "muted" }, `${S.games.filter((g) => g.result).length} Spiele fertig · ${S.waiting.length} warten`)),
    S.closed ? el("div", { class: "notice warn" }, "Schluss: Für frei werdende Courts gibt es keinen Vorschlag mehr.")
      : finaleNotice(),
    active < 4 * courts.length + 2 ? el("p", { class: "small muted" },
      `Hinweis: Bei ${active} Spielern auf ${courts.length} Courts warten nur wenige – die Teams wechseln dann kaum. `
      + `Ideal sind mindestens ${4 * courts.length + 2} Spieler.`) : null,
    el("div", { class: "actions" },
      ready.length > 1 ? el("button", { class: "btn primary", onclick: () => startProposals(ready.map(([c]) => c)) },
        `▶ Alle ${ready.length} Spiele starten`) : null,
      el("button", { class: "btn", onclick: () => sendToDisplay("preview", "Intro der laufenden Spiele") }, "▶ Intro auf Anzeige"),
      el("button", { class: "btn", onclick: () => sendToDisplay("live", "Anzeigemodus läuft") }, "Anzeigemodus starten"),
      started && !S.closed ? finaleButton() : null,
      started ? el("button", {
        class: "btn" + (S.closed ? "" : " danger"),
        onclick: () => {
          if (S.closed || confirm("Schluss? Laufende Spiele werden noch fertig gespielt, aber kein neues mehr angesetzt.")) {
            act("set_closed", { closed: !S.closed });
          }
        },
      }, S.closed ? "Doch weiterspielen" : "Schluss (keine neuen Spiele)") : null),
    el("p", { class: "small muted" }, "Ist ein Court frei, erscheint ein Vorschlag fürs nächste Spiel (höchstens 2 Spiele Unterschied, "
      + "kein Team zweimal, möglichst mixed). Ansehen, bei Bedarf tauschen, dann starten. "
      + "Gegen Ende – etwa ein Spiel vor Schluss – „Ausgleichen & Schluss“ drücken: Dann spielen nur noch die, die weniger "
      + "Spiele haben, bis alle höchstens 1 Spiel auseinander liegen; danach kommen keine neuen Spiele mehr."));
  parts.push(head);
  for (const c of courts) {
    const game = c.game ? S.games.find((g) => g.id === c.game) : null;
    if (game) parts.push(matchBox(game, true));
    else if (proposals[c.name]) parts.push(proposalCard(c.name));
    else {
      parts.push(el("div", { class: "match free-court" },
        el("div", { class: "match-head" }, el("span", { class: "court" }, `${c.name} – frei`)),
        el("div", { class: "actions" }, el("button", {
          class: "btn",
          disabled: S.waiting.length < 4,
          onclick: () => { proposals[c.name] = { mode: lastAuto, teams: [], forced: true }; computeAuto([c.name], lastAuto); renderRound(); },
        }, S.waiting.length < 4 ? "Zu wenige wartende Spieler" : "Doch ein Spiel ansetzen"))));
    }
  }
  const games = Object.fromEntries(S.players.map((p) => [p.id, p.games]));
  const inProposals = new Set(Object.values(proposals).flatMap(proposalIds));
  const pool = S.waiting.filter((id) => !inProposals.has(id));
  if (pool.length || Object.keys(proposals).length) {
    parts.push(el("div", { class: "card" },
      el("div", { class: "card-head" }, el("h2", {}, "Wartend"), el("span", { class: "muted" }, "in dieser Reihenfolge dran · Zahl = Spiele")),
      pool.length ? el("div", { class: "chips" }, pool.map((id) => feldChip(id, { waiting: id }, games)))
        : el("p", { class: "muted small" }, "Alle Wartenden stehen in einem Vorschlag.")));
  }
  parts.push(el("p", { class: "rules" }, "Resultate: Satz 1 und 2 bis 21, Satz 3 bis 15 (nur bei 1:1), immer 2 Punkte Abstand. "
    + "Wertung: 1 Punkt pro Sieg; Rang nach Schnitt (Siege/Spiele), dann Satzquote, Buchholz, Bälle. "
    + "Erst ein oder zwei Sätze eingetragen = Zwischenstand (der Court bleibt belegt). "
    + "Fehlt jemand: auf „abwesend“ setzen (der Vorschlag passt sich an) bzw. ein laufendes Spiel streichen."));
  return el("div", {}, parts);
}

/** Endphase: Stand des Ausgleichs (oder null). */
function finaleNotice() {
  const f = S.finale;
  if (!f || !f.active) return null;
  if (f.done) {
    return el("div", { class: "notice ok" }, `Ausgeglichen: Alle haben ${f.min === f.max ? f.min : `${f.min}–${f.max}`} Spiele. `
      + "Keine neuen Spiele mehr – die laufenden fertig spielen.");
  }
  return el("div", { class: "notice warn" }, `Endphase: Nur noch Ausgleichsspiele (wer am wenigsten gespielt hat), `
    + `bis alle höchstens 1 Spiel auseinander liegen – noch ca. ${f.games} ${f.games === 1 ? "Spiel" : "Spiele"}. `
    + `Jetzt: ${f.min}–${f.max} Spiele.`);
}

function finaleButton() {
  const f = S.finale;
  if (!f) return null;
  if (f.active) return el("button", { class: "btn", onclick: () => act("set_finale", { finale: false }) }, "Endphase beenden");
  const label = f.done ? "Ausgleichen & Schluss (schon ausgeglichen)" : `Ausgleichen & Schluss (ca. ${f.games} ${f.games === 1 ? "Spiel" : "Spiele"})`;
  return el("button", {
    class: "btn",
    onclick: () => {
      const msg = f.done
        ? "Alle liegen schon höchstens 1 Spiel auseinander – es kommen keine neuen Spiele mehr. Endphase starten?"
        : `Endphase starten? Es spielen nur noch die, die weniger Spiele haben (ca. ${f.games} Spiele), danach ist Schluss.`;
      if (confirm(msg)) act("set_finale", { finale: true });
    },
  }, label);
}

/** Vorschlag fürs nächste Spiel auf einem freien Court. */
function proposalCard(court) {
  const p = proposals[court];
  const games = Object.fromEntries(S.players.map((x) => [x.id, x.games]));
  const manual = p.mode === "manual";
  return el("div", { class: "match proposal" },
    el("div", { class: "match-head" },
      el("span", { class: "court" }, `${court} – nächstes Spiel`),
      el("span", { class: "points" }, manual ? "Selbst – bleibt, wie du ihn änderst" : "Vorschlag – noch nicht gestartet")),
    el("div", { class: "segmented" }, FELD_MODES.map(([mode, label]) => el("button", {
      class: p.mode === mode ? "on" : "",
      onclick: () => { chooseMode(court, mode); renderRound(); },
    }, label))),
    p.error ? el("p", { class: "score-error" }, p.error) : null,
    proposalFull(p) ? proposalWarnings(p) : null,
    el("div", { class: "draft" }, p.teams.map((team, t) => el("div", { class: "draft-team" },
      el("span", { class: "label" }, t ? "Team 2" : "Team 1"),
      el("span", { class: "chips" }, team.map((id, k) => (id ? feldChip(id, { court, t, k }, games)
        : el("button", {
          class: "chip slot" + (fpick && fpick.court === court && fpick.t === t && fpick.k === k ? " picked" : ""),
          onclick: () => clickFeld({ court, t, k }),
        }, "＋ Spieler")))),
      team.every(Boolean) && isMixed(team) ? el("span", { class: "mix-badge", title: "Mixed-Team" }, "mixed") : null))),
    el("p", { class: "muted small" }, manual
      ? "Selbst: Der Vorschlag bleibt, wie du ihn änderst. Spieler antippen, dann einen anderen (im Spiel oder unten bei den "
        + "Wartenden) = tauschen; zweimal = Platz leeren; leere Plätze mit Wartenden füllen."
      : "Spieler antippen, dann einen anderen (im Spiel oder unten bei den Wartenden) = tauschen; zweimal = entfernen."),
    el("div", { class: "actions" },
      el("button", {
        class: "btn primary",
        disabled: !proposalFull(p),
        onclick: () => startProposals([court]),
      }, proposalFull(p) ? "▶ Spiel starten" : "Noch nicht vier Spieler"),
      manual
        ? el("button", {
          class: "btn",
          disabled: !proposalIds(p).length,
          onclick: () => { p.teams = [[null, null], [null, null]]; fpick = null; renderRound(); },
        }, "Alle Plätze leeren")
        : el("button", { class: "btn", onclick: () => { chooseMode(court, p.mode); renderRound(); } }, "Neu vorschlagen")));
}

/** Hinweise aus Python (gleiche Partie, Team schon zusammen, nicht mixed) – v.a. nach Tauschen. */
function proposalWarnings(p) {
  const res = JSON.parse(bridge.api("check_game", JSON.stringify({ team_a: p.teams[0], team_b: p.teams[1] })));
  p.sameMatch = res.ok ? res.same_match : null;
  if (!res.ok || !res.warnings.length) return null;
  return el("div", { class: "notice warn" + (res.same_match ? " err" : "") },
    res.warnings.map((w, i) => el("div", {}, (i ? "" : "⚠ ") + w)));
}

/** Spieler-Chip im Feld-Modus (Vorschlag oder Wartende), mit Spielzahl. */
function feldChip(id, ref, games) {
  const same = fpick && (ref.waiting ? fpick.waiting === ref.waiting
    : fpick.court === ref.court && fpick.t === ref.t && fpick.k === ref.k);
  return el("button", {
    class: "chip" + (ref.waiting ? " free" : "") + (same ? " picked" : "") + (genderOf(id) ? ` g-${genderOf(id)}` : ""),
    onclick: () => clickFeld(ref),
  }, pname(id), el("b", { class: "chip-count" }, String(games[id] || 0)));
}

/** Antippen im Vorschlag: erst auswählen, dann tauschen bzw. einsetzen. */
function clickFeld(ref) {
  const get = (r) => (r.waiting ? r.waiting : proposals[r.court].teams[r.t][r.k]);
  // Von Hand geändert = „Selbst“: bleibt, bis Spielstärke/Zufall gedrückt wird
  const set = (r, v) => { if (!r.waiting) { proposals[r.court].teams[r.t][r.k] = v; proposals[r.court].mode = "manual"; } };
  const sameRef = (a, b) => (a.waiting ? a.waiting === b.waiting : a.court === b.court && a.t === b.t && a.k === b.k);
  if (!fpick) {
    // Wartenden antippen, während ein Vorschlag leere Plätze hat -> direkt einsetzen
    if (ref.waiting) {
      const slot = Object.entries(proposals).flatMap(([court, p]) => p.teams.flatMap((team, t) =>
        team.map((id, k) => (id ? null : { court, t, k })))).find(Boolean);
      if (slot) { set(slot, ref.waiting); renderRound(); return; }
    }
    fpick = ref;
  } else if (sameRef(fpick, ref)) {
    if (!ref.waiting) set(ref, null); // zweimal = aus dem Vorschlag nehmen
    fpick = null;
  } else if (fpick.waiting && ref.waiting) {
    fpick = ref;
  } else {
    const a = get(fpick);
    const b = get(ref);
    set(fpick, b);
    set(ref, a);
    fpick = null;
  }
  renderRound();
}

function startProposals(courts) {
  let ok = 0;
  for (const court of courts) {
    const p = proposals[court];
    const force = Boolean(p.sameMatch);
    if (force && !confirm(`${court}: Diese Partie gab es schon (${p.sameMatch}). Trotzdem starten?`)) break;
    const res = JSON.parse(bridge.api("start_game", JSON.stringify({ court_name: court, team_a: p.teams[0], team_b: p.teams[1], force })));
    if (!res.ok) { toast(res.error, "err"); break; }
    delete proposals[court];
    ok += 1;
  }
  fpick = null;
  refresh();
  if (ok) toast(ok > 1 ? `${ok} Spiele gestartet – die Anzeige kündigt sie an` : "Spiel gestartet – die Anzeige kündigt es an");
}

function cancelGame(m) {
  const msg = m.live ? `Spiel ${m.court} hat einen Zwischenstand. Trotzdem streichen?` : `Spiel ${m.court} streichen?`;
  if (confirm(msg)) act("cancel_game", { match_id: m.id, force: Boolean(m.live) });
}

// ---- Nächste Runde einteilen

function setupView() {
  const last = currentRound();
  const next = last ? last.number + 1 : 1;
  const parts = [];
  if (last) parts.push(el("div", { class: "notice ok" }, `Runde ${last.number} ist abgeschlossen.`));
  if (activePlayers().length < 4) {
    parts.push(el("div", { class: "card" },
      el("p", {}, "Für eine Runde braucht es mindestens 4 anwesende Spieler."),
      el("button", { class: "btn primary", onclick: () => showTab("players") }, "Spieler erfassen")));
    return el("div", {}, parts);
  }
  if (!draft || !draftValid()) makeDraft(next === 1 ? "random" : "similar", true);
  const modes = [["random", "Zufall"], ["similar", "Ähnlich stark"], ["balanced", "Gemischt"], ["manual", "Selbst"]];
  const card = el("div", { class: "card" },
    el("div", { class: "card-head" }, el("h2", {}, `Runde ${next} einteilen`)),
    el("div", { class: "segmented" }, modes.map(([mode, label]) => el("button", {
      class: draft && draft.mode === mode ? "on" : "",
      onclick: () => makeDraft(mode),
    }, label))),
    el("p", { class: "muted small" }, draft && draft.mode === "manual"
      ? "Zwei Spieler ohne Team antippen = neues Team. Spieler im Team antippen, dann einen anderen = tauschen. ✕ löst ein Team auf."
      : "Spieler antippen, dann einen anderen = tauschen. ✕ löst ein Team auf. Die Gegner bestimmt das System beim Start."));
  if (draft) {
    const mix = mixInfo();
    if (mix) card.append(el("p", { class: "small mix-summary" + (mix.mixed < mix.possible ? " warn" : "") },
      `${mix.mixed} von ${draft.teams.length} Teams mixed` + (mix.mixed < mix.possible ? ` – möglich wären ${mix.possible}` : "")));
    const repeated = draft.teams.length ? JSON.parse(bridge.api("check_teams", JSON.stringify({ teams: draft.teams }))) : null;
    if (repeated && repeated.ok && repeated.warnings.length) {
      card.append(el("div", { class: "notice warn" }, repeated.warnings.map((w, i) => el("div", {}, (i ? "" : "⚠ ") + w))));
    }
    card.append(el("div", { class: "draft" }, draft.teams.map((team, i) => el("div", { class: "draft-team" },
      el("span", { class: "label" }, `Team ${i + 1}`),
      el("span", { class: "chips" }, team.map((id, k) => chip(id, "teams", i, k))),
      isMixed(team) ? el("span", { class: "mix-badge", title: "Mixed-Team" }, "mixed") : null,
      el("button", { class: "icon-btn", title: "Team auflösen", onclick: () => dissolveTeam(i) }, "✕")))));
    if (draft.resting.length) {
      card.append(el("div", { class: "unassigned" },
        el("div", { class: "label" }, "Ohne Team – pausiert diese Runde (zählt nicht für die Wertung)"),
        el("div", { class: "chips" }, draft.resting.map((id, k) => chip(id, "resting", k, null)))));
    }
    if (draft.teams.length % 2) card.append(el("p", { class: "muted small" }, "Ungerade Anzahl Teams: ein Team bekommt ein Freilos."));
    card.append(el("div", { class: "actions" }, el("button", {
      class: "btn primary",
      disabled: draft.teams.length < 2,
      onclick: () => startRound(next),
    }, draft.teams.length < 2 ? "Mindestens 2 Teams bilden" : `Runde ${next} starten`)));
  }
  parts.push(card);
  return el("div", {}, parts);
}

function startRound(next) {
  const n = draft.resting.length;
  if (n > 1 && !confirm(`${n} Spieler ohne Team pausieren diese Runde (zählt nicht für die Wertung). Trotzdem starten?`)) return;
  const res = act("start_round", { teams: draft.teams }, { quiet: true });
  if (res.ok) {
    draft = null;
    toast(`Runde ${next} eingeteilt. Jetzt die Preview auf der Anzeige starten.`);
  }
}

function makeDraft(mode, silent = false) {
  if (mode === "manual") {
    const ids = [...activePlayers()].sort((a, b) => a.rank - b.rank || a.name.localeCompare(b.name)).map((p) => p.id);
    draft = { mode, teams: [], resting: ids };
  } else {
    const res = JSON.parse(bridge.api("suggest", JSON.stringify({ mode })));
    if (!res.ok) {
      if (!silent) toast(res.error, "err");
      draft = null;
      return;
    }
    draft = { mode, teams: res.teams, resting: res.resting };
  }
  picked = null;
  if (!silent) renderRound();
}

const genderOf = (id) => (S.players.find((p) => p.id === id) || {}).gender || null;
const isMixed = (team) => new Set(team.map(genderOf)).size === 2 && team.every(genderOf);

/** Mixed-Teams im Entwurf und wie viele höchstens möglich wären (null, wenn niemand m/w hat). */
function mixInfo() {
  const ids = [...draft.teams.flat(), ...draft.resting];
  const m = ids.filter((id) => genderOf(id) === "m").length;
  const w = ids.filter((id) => genderOf(id) === "w").length;
  if (!m && !w) return null;
  const possible = Math.min(m, w, Math.floor(ids.length / 2));
  return { mixed: draft.teams.filter(isMixed).length, possible };
}

/** Entwurf passt nicht mehr, wenn sich die anwesenden Spieler geändert haben. */
function draftValid() {
  const ids = [...draft.teams.flat(), ...draft.resting].sort().join();
  return ids === activePlayers().map((p) => p.id).sort().join();
}

function dissolveTeam(i) {
  draft.resting.push(...draft.teams[i]);
  draft.teams.splice(i, 1);
  picked = null;
  renderRound();
}

function chip(id, list, i, k) {
  const isPicked = picked && picked.list === list && picked.i === i && picked.k === k;
  return el("button", {
    class: "chip" + (list === "resting" ? " free" : "") + (isPicked ? " picked" : "") + (genderOf(id) ? ` g-${genderOf(id)}` : ""),
    onclick: () => {
      if (!picked) {
        picked = { list, i, k };
      } else if (picked.list === "resting" && list === "resting" && picked.i !== i) {
        // Zwei Spieler ohne Team -> neues Team
        const a = draft.resting[picked.i];
        const b = draft.resting[i];
        draft.resting = draft.resting.filter((_, idx) => idx !== picked.i && idx !== i);
        draft.teams.push([a, b]);
        picked = null;
      } else {
        const get = (p) => (p.list === "teams" ? draft.teams[p.i][p.k] : draft.resting[p.i]);
        const set = (p, v) => { if (p.list === "teams") draft.teams[p.i][p.k] = v; else draft.resting[p.i] = v; };
        const a = get(picked);
        const b = get({ list, i, k });
        set(picked, b);
        set({ list, i, k }, a);
        picked = null;
      }
      renderRound();
    },
  }, pname(id));
}

// ---- Laufende Runde

function runningView(rnd) {
  const extras = [rnd.bye_team ? el("span", {}, `Freilos: ${teamName(rnd.bye_team)} `, swapButton("bye", "")) : null,
    rnd.resting.length ? el("span", {}, `Pause: ${rnd.resting.map(pname).join(", ")}`) : null].filter(Boolean);
  return el("div", {},
    el("div", { class: "card" },
      el("div", { class: "card-head" },
        el("h2", {}, `Runde ${rnd.number}${rnd.manual ? " (angepasst)" : ""}`),
        el("span", { class: "muted" }, `${doneCount(rnd)} von ${rnd.matches.length} Resultaten`)),
      el("div", { class: "actions" },
        el("button", { class: "btn primary", onclick: () => sendToDisplay("preview", "Preview gestartet") }, "▶ Preview auf Anzeige"),
        el("button", { class: "btn", onclick: () => sendToDisplay("live", "Anzeigemodus läuft") }, "Anzeigemodus starten"),
        el("button", { class: "btn danger", onclick: () => cancelRound(rnd) }, "Runde verwerfen")),
      extras.length ? el("p", { class: "extra" }, extras) : null),
    rnd.matches.map((m) => matchBox(m, true)),
    el("p", { class: "rules" }, "Resultate: Satz 1 und 2 bis 21, Satz 3 bis 15 (nur bei 1:1), immer 2 Punkte Abstand. "
    + "Wertung: 1 Punkt pro Sieg; Rang nach Schnitt (Siege/Spiele), dann Satzquote, Buchholz, Bälle. "
      + "Erst ein oder zwei Sätze eingetragen = Zwischenstand (erscheint auf der Anzeige, zählt noch nicht). "
      + "„tauschen“ bei zwei Teams = Teams tauschen."));
}

function cancelRound(rnd) {
  const msg = doneCount(rnd)
    ? `Runde ${rnd.number} hat schon ${doneCount(rnd)} Resultat(e). Wirklich löschen?`
    : `Runde ${rnd.number} löschen und Teams neu einteilen?`;
  if (confirm(msg)) act("cancel_round");
}

/** Eine Partie: Tabelle mit Teams als Zeilen und Sätzen als Spalten. */
function matchBox(m, current) {
  const r = m.result;
  const isEditing = !r || editing === m.id;
  const winner = r ? (r.sets_a > r.sets_b ? 0 : 1) : null;
  const sets = (r && r.set_scores) || m.live || [];
  if (isEditing && !scoreDrafts[m.id]) {
    scoreDrafts[m.id] = [0, 1].map((side) => [0, 1, 2].map((i) => (sets[i] ? String(sets[i][side]) : "")));
  }
  const inputs = [];
  const rows = [m.team_a, m.team_b].map((team, side) => el("tr", { class: winner === side ? "winner" : "" },
    el("td", { class: "team" }, el("span", { class: "team-cell" }, el("span", { class: "tname" }, team.map((id, k) => el("span", {}, pname(id) + (k ? "" : " /")))),
      current && S.mode !== "feld" ? swapButton(m.id, side ? "b" : "a") : null)),
    [0, 1, 2].map((i) => {
      if (!isEditing) return el("td", { class: "set" }, sets[i] ? String(sets[i][side]) : "–");
      const input = el("input", {
        type: "number", inputmode: "numeric", min: "0", max: "99", class: "score-input",
        value: scoreDrafts[m.id][side][i], "aria-label": `${SET_HEADS[i]}, ${teamName(team)}`,
        oninput: (e) => { scoreDrafts[m.id][side][i] = e.target.value.trim(); updateThirdSet(); },
      });
      inputs.push({ input, side, i });
      return el("td", { class: "set" }, input);
    })));
  // Satz 3 sperren, wenn die ersten beiden Sätze an dasselbe Team gingen
  function updateThirdSet() {
    if (!isEditing) return;
    const d = scoreDrafts[m.id];
    const w = (i) => {
      const a = parseInt(d[0][i], 10);
      const b = parseInt(d[1][i], 10);
      return Number.isNaN(a) || Number.isNaN(b) || a === b ? null : a > b ? 0 : 1;
    };
    const decided = w(0) !== null && w(0) === w(1);
    inputs.filter((x) => x.i === 2).forEach((x) => { x.input.disabled = decided; });
  }
  updateThirdSet();
  // Enter: Satz für Satz weiter (A1, B1, A2, B2, …), im letzten Feld speichern
  const order = [...inputs].sort((x, y) => x.i - y.i || x.side - y.side).map((x) => x.input);
  order.forEach((input, idx) => input.addEventListener("keydown", (e) => {
    if (e.key !== "Enter") return;
    e.preventDefault();
    const next = order.slice(idx + 1).find((x) => !x.disabled);
    if (next) next.focus(); else saveScores(m);
  }));

  const table = el("table", { class: "score-table" },
    el("thead", {}, el("tr", {}, el("th", { class: "team-col" }, "Team"), SET_HEADS.map((h) => el("th", {}, h)))),
    el("tbody", {}, rows));
  const foot = el("div", { class: "match-foot" });
  if (isEditing) {
    foot.append(el("button", { class: "btn primary", onclick: () => saveScores(m) }, r ? "Änderung speichern" : "Resultat speichern"));
    if (r) foot.append(el("button", { class: "btn", onclick: () => { delete scoreDrafts[m.id]; delete scoreErrors[m.id]; editing = null; refresh(); } }, "Abbrechen"));
  } else {
    foot.append(
      el("button", { class: "link", onclick: () => { delete scoreDrafts[m.id]; editing = m.id; refresh(); } }, "Ändern"),
      el("button", {
        class: "link danger",
        onclick: () => { if (confirm("Resultat löschen?")) { delete scoreDrafts[m.id]; act("clear_result", { match_id: m.id }); } },
      }, "Löschen"));
  }
  const live = !r && m.live ? liveInfo(m.live) : null;
  const points = r ? `Sätze ${r.sets_a} : ${r.sets_b}`
    : live ? `Zwischenstand ${live.a}:${live.b} Sätze – Partie läuft`
      : S.mode === "feld" ? "läuft" : current ? `Siege der Teams vor der Runde ${m.strength_a} : ${m.strength_b}` : "offen";
  if (S.mode === "feld" && current && !r) {
    foot.append(el("button", { class: "link danger", onclick: () => cancelGame(m) }, "Spiel streichen"));
  }
  return el("div", { class: "match " + (r ? "done" : live ? "live" : "open") },
    el("div", { class: "match-head" },
      el("span", { class: "court" }, current || S.mode === "feld" ? courtLabel(m) : `Runde ${m.id.match(/R(\d+)/)[1]} · ${courtLabel(m)}`,
        current && !r ? courtSelect(m) : null),
      el("span", { class: "points" }, points)),
    table,
    scoreErrors[m.id] ? el("p", { class: "score-error" }, scoreErrors[m.id]) : null,
    foot);
}

function clearScoreDrafts() {
  for (const key of Object.keys(scoreDrafts)) delete scoreDrafts[key];
  for (const key of Object.keys(scoreErrors)) delete scoreErrors[key];
  editing = null;
}

function saveScores(m) {
  const d = scoreDrafts[m.id];
  const parts = [];
  for (let i = 0; i < 3; i++) {
    const a = d[0][i];
    const b = d[1][i];
    if (a === "" && b === "") continue;
    if (a === "" || b === "") {
      scoreErrors[m.id] = `${SET_HEADS[i]}: bitte für beide Teams eine Punktzahl eingeben`;
      refresh();
      return;
    }
    parts.push(`${a}:${b}`);
  }
  // Satz 3 nur mitschicken, wenn nach zwei Sätzen 1:1 steht
  const wins = parts.slice(0, 2).map((x) => { const [a, b] = x.split(":").map(Number); return a > b; });
  if (parts.length === 3 && wins[0] === wins[1]) parts.pop();
  // Noch nicht entschieden (kein Team mit 2 Sätzen) -> als Zwischenstand speichern
  const won = (side) => parts.filter((x) => { const [a, b] = x.split(":").map(Number); return side ? b > a : a > b; }).length;
  const decided = Math.max(won(0), won(1)) >= 2;
  if (!parts.length && !m.live) {
    scoreErrors[m.id] = "Bitte mindestens einen fertigen Satz eintragen";
    refresh();
    return;
  }
  const result = decided ? parts.join(" ") : `${parts.join(" ")} läuft`.trim();
  const res = JSON.parse(bridge.api("record_result", JSON.stringify({ match_id: m.id, result })));
  if (!res.ok) {
    scoreErrors[m.id] = res.error;
    refresh();
    return;
  }
  delete scoreErrors[m.id];
  delete scoreDrafts[m.id];
  editing = null;
  refresh();
  const r = currentRound();
  toast(r && r.finished && r.matches.some((x) => x.id === m.id) ? `${res.message} – Runde ${r.number} ist komplett.` : res.message);
}

function swapButton(match, side) {
  const isPicked = swapPick && swapPick.match === match && swapPick.side === side;
  return el("button", {
    class: "swap" + (isPicked ? " picked" : ""),
    title: "Team mit einem anderen Team tauschen",
    onclick: () => {
      if (!swapPick) {
        swapPick = { match, side };
        toast("Jetzt beim zweiten Team auf „tauschen“ klicken");
        renderRound();
        return;
      }
      const first = swapPick;
      swapPick = null;
      if (first.match === match && first.side === side) { renderRound(); return; }
      const rnd = runningRound();
      const touched = rnd.matches.filter((x) => (x.id === first.match || x.id === match) && (x.result || x.live));
      if (touched.length && !confirm("Betroffene Partien haben schon Resultate, die verloren gehen. Weiter?")) {
        renderRound();
        return;
      }
      act("swap_teams", { match_a: first.match, side_a: first.side, match_b: match, side_b: side, force: touched.length > 0 }, { quiet: true });
      toast("Teams getauscht");
    },
  }, isPicked ? "ausgewählt" : "tauschen");
}

// ------------------------------------------------------------------ Verlauf

function renderHistory() {
  const box = $("#tab-history");
  if (S.error) { box.replaceChildren(el("div", { class: "notice err" }, S.error)); return; }
  if (S.mode === "feld") {
    const done = S.games.filter((g) => g.result).reverse();
    box.replaceChildren(done.length ? el("div", { class: "card" },
      el("div", { class: "card-head" }, el("h2", {}, "Gespielte Spiele"), el("span", { class: "muted" }, "neueste zuerst")),
      done.map((m) => matchBox(m, false))) : el("div", { class: "card muted" }, "Noch kein Spiel fertig."));
    return;
  }
  const running = runningRound();
  const past = S.rounds.filter((r) => r !== running).reverse();
  if (!past.length) {
    box.replaceChildren(el("div", { class: "card muted" }, "Noch keine abgeschlossene Runde."));
    return;
  }
  box.replaceChildren(...past.map((rnd) => el("div", { class: "card" },
    el("div", { class: "card-head" }, el("h2", {}, `Runde ${rnd.number}${rnd.manual ? " (angepasst)" : ""}`),
      el("span", { class: "muted" }, [rnd.bye_team ? `Freilos: ${teamName(rnd.bye_team)}` : null,
        rnd.resting.length ? `Pause: ${rnd.resting.map(pname).join(", ")}` : null].filter(Boolean).join(" · "))),
    rnd.matches.map((m) => matchBox(m, false)))));
}

// ------------------------------------------------------------------ Spieler

// ---- Turniermodus

function renderTournamentMode() {
  const locked = S.rounds.length > 0 || S.games.length > 0;
  document.querySelectorAll("#tmode-switch button").forEach((b) => {
    b.classList.toggle("on", b.dataset.tmode === S.mode);
    b.disabled = locked && b.dataset.tmode !== S.mode;
  });
  $("#tmode-state").textContent = locked ? "festgelegt (es wurde schon gespielt)" : "";
  $("#tmode-info").textContent = S.mode === "feld"
    ? "Feld: keine Runden. Jeder frei gewordene Court bekommt gleich einen Vorschlag fürs nächste Spiel; wer am wenigsten gespielt hat, "
      + "kommt dran (höchstens 2 Spiele Unterschied; am Schluss „Ausgleichen“ auf höchstens 1). Kein Team zweimal, möglichst mixed; "
      + "bei „Spielstärke“ spielen ähnlich starke Teams gegeneinander. Rangliste nach Punkten pro Spiel."
    : "Runden: Schweizer System in Runden – Teams einteilen, Runde starten, alle Resultate, nächste Runde.";
}

// ---- Courts

function renderCourts() {
  const courts = S.courts || [];
  $("#court-count").textContent = courts.length ? `${courts.length} Courts` : "keine Liste";
  $("#court-hint").textContent = S.mode === "feld"
    ? "Feld-Modus: Ist ein Spiel fertig, erscheint für diesen Court sofort der Vorschlag fürs nächste."
    : "Weniger Courts als Partien: Die Partien werden zufällig verteilt, mehrere spielen nacheinander auf demselben Court. "
      + "Ohne Liste bekommt jede Partie ihren eigenen Court.";
  $("#court-list").replaceChildren(...(courts.length ? courts.map((c) => el("span", { class: "chip court-chip" }, c,
    el("button", {
      class: "chip-x", title: `${c} entfernen`, "aria-label": `${c} entfernen`,
      onclick: () => act("set_courts", { names: courts.filter((x) => x !== c) }),
    }, "✕")))
    : [el("span", { class: "muted small" }, "Jede Partie hat ihren eigenen Court (Court 1, 2, …).")]));
}

function addCourts(e) {
  e.preventDefault();
  const input = $("#court-name");
  const names = input.value.split(",").map((x) => x.trim()).filter(Boolean);
  if (!names.length) return;
  const res = act("set_courts", { names: [...(S.courts || []), ...names] });
  if (res && res.ok) input.value = "";
}

/** Überschrift einer Partie: "Court 2" bzw. bei Court-Liste "Spiel 3 · Court A" (+ Reihenfolge). */
function courtLabel(m) {
  const name = m.court_name || `Court ${m.court}`;
  if (name === `Court ${m.court}` && !(S.courts || []).length) return name;
  return `Spiel ${m.court} · ${name}` + (m.court_turns > 1 ? ` (${m.court_turn}. von ${m.court_turns})` : "");
}

/** Auswahl, um eine offene Partie der laufenden Runde auf einen anderen Court zu legen. */
function courtSelect(m) {
  const courts = S.courts || [];
  if (!courts.length) return null;
  let options = courts.includes(m.court_name) ? courts : [m.court_name, ...courts];
  if (S.mode === "feld") {
    const free = S.court_status.filter((c) => !c.game).map((c) => c.name);
    if (!free.length) return null;
    options = [m.court_name, ...free];
  }
  return el("select", {
    class: "court-select", title: "Court ändern", "aria-label": "Court ändern",
    onchange: (e) => act("set_match_court", { match_id: m.id, court_name: e.target.value }),
  }, options.map((c) => el("option", { value: c, selected: c === m.court_name ? "" : null }, c)));
}

function renderPlayers() {
  const box = $("#player-list");
  if (S.error) { box.replaceChildren(); return; }
  const active = activePlayers().length;
  $("#player-count").textContent = `${active} anwesend · ${S.players.length - active} abwesend`;
  if (document.activeElement !== $("#tournament-name")) $("#tournament-name").value = S.name;
  renderCourts();
  renderTournamentMode();
  if (!S.players.length) {
    box.replaceChildren(el("p", { class: "muted" }, "Noch keine Spieler. Oben Namen eingeben."));
    return;
  }
  const players = [...S.players].sort((a, b) => (a.rank ?? 1e9) - (b.rank ?? 1e9) || a.name.localeCompare(b.name));
  const standings = Object.fromEntries(S.standings.map((s) => [s.player_id, s]));
  const feld = S.mode === "feld";
  box.replaceChildren(el("table", { class: "players" },
    el("thead", {}, el("tr", {},
      el("th", { class: "hide-sm" }, "Rang"), el("th", {}, "Name"), el("th", {}, "m/w"),
      el("th", { class: "num" }, "Schnitt"),
      el("th", { class: "num hide-sm" }, feld ? "Spiele" : "Partien"), el("th", {}, "Status"), el("th", {}, ""))),
    el("tbody", {}, players.map((p) => el("tr", { class: p.active ? "" : "absent" },
      el("td", { class: "hide-sm" }, p.rank ? `${p.rank}.` : "abw."),
      el("td", { class: "name" }, p.name),
      el("td", {}, genderToggle(p)),
      el("td", { class: "num" }, standings[p.id] && standings[p.id].matches ? standings[p.id].points_per_game.toFixed(2) : "–"),
      el("td", { class: "num hide-sm" }, String(feld ? p.games : standings[p.id] ? standings[p.id].matches : 0)),
      el("td", {}, el("button", {
        class: "status-toggle " + (p.active ? "here" : "away"),
        title: p.active ? "Als abwesend markieren" : "Als anwesend markieren",
        onclick: () => { draft = null; act("set_active", { player_id: p.id, active: !p.active }, { quiet: true }); },
      }, p.active ? "anwesend" : "abwesend")),
      el("td", { class: "actions-cell" },
        el("button", {
          class: "link",
          onclick: () => {
            const name = prompt("Neuer Name:", p.name);
            if (name && name.trim() !== p.name) act("rename_player", { player_id: p.id, name });
          },
        }, "Umbenennen"),
        el("button", {
          class: "link danger",
          onclick: () => {
            if (p.played) toast(`${p.name} hat schon gespielt – stattdessen auf „abwesend“ setzen`, "err");
            else if (confirm(`${p.name} entfernen?`)) { draft = null; act("remove_player", { player_id: p.id }); }
          },
        }, "Entfernen")))))));
}

/** m/w-Schalter: nochmals antippen = Angabe entfernen */
function genderToggle(p) {
  return el("span", { class: "gender-toggle", role: "group", "aria-label": `Geschlecht von ${p.name}` },
    [["m", "Mann"], ["w", "Frau"]].map(([g, label]) => el("button", {
      class: p.gender === g ? `on g-${g}` : "",
      title: p.gender === g ? `${label} – nochmals tippen zum Entfernen` : label,
      "aria-pressed": p.gender === g ? "true" : "false",
      onclick: () => { draft = null; act("set_gender", { player_id: p.id, gender: p.gender === g ? null : g }, { quiet: true }); },
    }, g)));
}

function addPlayers(e) {
  e.preventDefault();
  const input = $("#player-name");
  const names = input.value.split(/[,\n]/).map((x) => x.trim()).filter(Boolean);
  if (!names.length) return;
  draft = null; // Entwurf vor dem Neuzeichnen verwerfen, damit er die neuen Spieler enthält
  const res = act("add_players", { names });
  if (res.ok) input.value = "";
  input.focus();
}

// ------------------------------------------------------------------ Datei

function loadFile() {
  $("#file").value = bridge.read_file();
  fileDirty = false;
  $("#file-msg").textContent = "";
}

function saveFile() {
  const err = bridge.write_file($("#file").value);
  fileDirty = false;
  draft = null;
  clearScoreDrafts();
  refresh();
  const msg = $("#file-msg");
  msg.className = "file-msg " + (err ? "err" : "ok");
  msg.textContent = err ? "Fehler: " + err : "Gespeichert.";
}

function download() {
  const text = bridge.read_file();
  const name = (S.name || "turnier").toLowerCase().replace(/[^a-z0-9äöü]+/g, "-").replace(/^-|-$/g, "");
  const url = URL.createObjectURL(new Blob([text], { type: "text/plain;charset=utf-8" }));
  const a = Object.assign(document.createElement("a"), { href: url, download: (name || "turnier") + ".txt" });
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

function upload(file) {
  const reader = new FileReader();
  reader.onload = () => { $("#file").value = reader.result; saveFile(); };
  reader.readAsText(file, "utf-8");
}

function newTournament() {
  const where = MODE === "online" ? "Das Online-Turnier wird für alle gelöscht" : "Die aktuelle Turnierdatei wird gelöscht";
  if (!confirm(`Neues Turnier starten? ${where} (vorher herunterladen als Backup!).`)) return;
  bridge.start(null);
  draft = null;
  clearScoreDrafts();
  refresh();
  loadFile();
  toast("Neues Turnier angelegt");
}

// ------------------------------------------------------------------ Events

document.querySelectorAll(".tab").forEach((b) => b.addEventListener("click", () => showTab(b.dataset.tab)));
$("#add-player").addEventListener("submit", addPlayers);
$("#add-court").addEventListener("submit", addCourts);
$("#rename-tournament").addEventListener("submit", (e) => {
  e.preventDefault();
  act("set_name", { name: $("#tournament-name").value });
  $("#tournament-name").blur();
});
$("#undo").addEventListener("click", () => { draft = null; act("undo"); });
$("#file").addEventListener("input", () => { fileDirty = true; });
$("#file-save").addEventListener("click", saveFile);
$("#file-download").addEventListener("click", download);
$("#file-upload").addEventListener("change", (e) => e.target.files[0] && upload(e.target.files[0]));
$("#file-new").addEventListener("click", newTournament);
$("#login").addEventListener("submit", login);
$("#login-local").addEventListener("click", () => enterLocal().then(showApp));
$("#sync").addEventListener("click", () => showTab("file"));
document.querySelectorAll("#mode-switch button").forEach((b) => b.addEventListener("click", () => switchMode(b.dataset.mode)));
document.querySelectorAll("#tmode-switch button").forEach((b) => b.addEventListener("click", () => {
  if (b.dataset.tmode !== S.mode) { draft = null; act("set_mode", { mode: b.dataset.tmode }); }
}));

boot();
