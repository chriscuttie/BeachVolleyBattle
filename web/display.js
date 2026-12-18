// Beach Volley Battle – Anzeige für alle Spielenden:
// PUNKTESTAND, TURNIER, PREVIEW (Ankündigung der nächsten Runde) und ANZEIGEMODUS (Endlosschleife).

const SLIDE_SECONDS = 10;  // ANZEIGEMODUS: pro Partie
const SCORES_SECONDS = 20; // ANZEIGEMODUS: Punktestand nach allen Partien
const CANCEL = Symbol("cancel");
let displayToken = 0;      // jede neue Anzeige bricht laufende Abläufe ab
let scoreMode = "player";  // PUNKTESTAND: "player" oder "team"

// Feld-Modus: neu angesetzte Spiele kündigt die Anzeige (in ANZEIGEMODUS) automatisch an
let introQueue = null;       // Spiele für die nächste PREVIEW (null = alle laufenden)
const introSeen = new Set(); // schon angekündigte Spiele

/** Bekannte Spiele merken, ohne sie anzukündigen (z.B. beim Start der Anzeige). */
function markGamesSeen() {
  for (const g of (S && S.games) || []) introSeen.add(g.id);
}

/** Neue laufende Spiele? Dann (nur in der Live-Ansicht) ihre Vorstellung abspielen. */
function announceNewGames() {
  if (!isFeld() || currentView !== "live" || KIOSK === "rangliste") return false;
  const fresh = runningGames().filter((g) => !introSeen.has(g.id));
  if (!fresh.length) return false;
  introQueue = fresh;
  showView("preview");
  return true;
}

function stopDisplayLoops() {
  displayToken++;
}

/** Wartet ms Millisekunden; bricht ab (CANCEL), wenn inzwischen eine andere Anzeige gestartet wurde. */
function waitFor(token, ms) {
  return new Promise((resolve, reject) => setTimeout(() => (token === displayToken ? resolve() : reject(CANCEL)), ms));
}

function renderDisplay() {
  if (!S || S.error) {
    for (const id of ["#scores-board", "#tournament-board"]) {
      $(id).replaceChildren(el("p", { class: "empty" }, S && S.error ? "TURNIERDATEI FEHLERHAFT – IM ADMIN-TOOL UNTER DATEI KORRIGIEREN" : ""));
    }
    return;
  }
  renderScoresView();
  renderTournamentView();
}

// ------------------------------------------------------------------ PUNKTESTAND

function renderScoresView() {
  document.querySelectorAll(".score-modes .key").forEach((b) => b.classList.toggle("key-on", b.dataset.mode === scoreMode));
  $("#scores-board").replaceChildren(scoresBoard(scoreMode));
}

/** Rangliste mit Avataren (PLAYER: Einzelwertung, TEAM: nur zusammen gespielte Partien). */
function scoresBoard(mode, from = 0) {
  const team = mode === "team";
  const list = team ? S.team_standings : S.standings;
  if (!list.length) {
    return el("p", { class: "empty" }, team ? "NOCH KEINE TEAM-RESULTATE" : "NOCH KEINE SPIELER");
  }
  // kleine Spaltenüberschriften
  const head = el("div", { class: "brow brow-head" },
    el("span", {}, "RANG"), el("span", {}, ""), el("span", {}, team ? "TEAM" : "NAME"),
    el("span", { title: "Siege pro Spiel" }, "SCHNITT"),
    el("span", { class: "c-sp", title: "Anzahl Spiele" }, "SPIELE"),
    el("span", { title: "Siege-Niederlagen" }, "S-N"),
    el("span", { title: "Sätze gewonnen:verloren" }, "SÄTZE"),
    el("span", { class: "c-bh", title: "Buchholz: Ø Schnitt der Gegner" }, team ? "" : "BUCHH."));
  // Abwesende (rank null) stehen ohne Rang am Ende, mit "ABW."
  const rows = list.slice(from).map((s) => el("div", { class: s.rank ? `brow rank-${Math.min(s.rank, 4)}` : "brow absent" },
    el("span", { class: "b-rank", title: s.rank ? null : "abwesend" }, s.rank ? ORDINAL(s.rank) : "ABW."),
    el("span", { class: "b-faces" }, (team ? s.player_ids.map(pname) : [s.name]).map((n) => avatar(n, "avatar-sm"))),
    el("span", { class: "b-name" }, s.name.toUpperCase()),
    el("span", { class: "b-pts" }, s.points_per_game.toFixed(2)),
    el("span", { class: "c-sp" }, String(s.matches)),
    el("span", {}, `${s.wins}-${s.losses}`),
    el("span", {}, `${s.sets_won}:${s.sets_lost}`),
    el("span", { class: "c-bh" }, team ? "" : s.buchholz_per_game.toFixed(2))));
  return el("div", { class: "board" }, head, rows);
}

// ------------------------------------------------------------------ TURNIER

function roundStatus(rnd) {
  if (rnd.finished) return ["BEENDET", "st-done"];
  return doneCount(rnd) ? [`LÄUFT · ${doneCount(rnd)}/${rnd.matches.length}`, "st-live"] : ["NÄCHSTE RUNDE", "st-next"];
}

function renderTournamentView() {
  const box = $("#tournament-board");
  if (isFeld()) { box.replaceChildren(...feldTournament()); return; }
  if (!S.rounds.length) {
    box.replaceChildren(el("p", { class: "empty" }, "NOCH KEINE RUNDE GESPIELT"));
    return;
  }
  const sections = [...S.rounds].reverse().map((rnd) => {
    const [status, cls] = roundStatus(rnd);
    const extras = [rnd.bye_team ? `FREILOS: ${teamName(rnd.bye_team)}` : null,
      rnd.resting.length ? `PAUSE: ${rnd.resting.map(pname).join(", ")}` : null].filter(Boolean);
    return el("section", { class: "t-round" },
      el("div", { class: "t-head" },
        el("h3", {}, `ROUND ${rnd.number}`),
        el("span", { class: `t-status ${cls}` }, status)),
      el("div", { class: "t-grid" }, rnd.matches.map((m, i) => tournamentMatch(m, i + 1))),
      extras.length ? el("p", { class: "t-extra" }, extras.join(" · ")) : null);
  });
  box.replaceChildren(...sections);
}

/** "COURT 2" bzw. "COURT A #2", wenn sich mehrere Partien einen Court teilen (2. Partie dort). */
function courtText(m) {
  const name = (m.court_name || `Court ${m.court}`).toUpperCase();
  return m.court_turns > 1 ? `${name} #${m.court_turn}` : name;
}

/** Feld-Modus: pro Court das laufende Spiel bzw. – wenn der Court frei ist – das zuletzt dort
 *  gespielte ({m, free}). Courts ohne bisheriges Spiel fehlen. */
function courtSlots() {
  if (!(S.court_status || []).length) return runningGames().map((m) => ({ court: m.court_name, m, free: false }));
  return S.court_status.map((c) => {
    const game = c.game && S.games.find((g) => g.id === c.game);
    if (game) return { court: c.name, m: game, free: false };
    const last = S.games.filter((g) => g.result && g.court_name === c.name).pop();
    return last ? { court: c.name, m: last, free: true } : null;
  }).filter(Boolean);
}

/** Feld-Modus: oben die Courts (laufendes Spiel oder "frei"), darunter alle fertigen, neueste zuerst. */
function feldTournament() {
  const slots = courtSlots();
  const done = S.games.filter((g) => g.result).reverse();
  if (!S.games.length) return [el("p", { class: "empty" }, "NOCH KEIN SPIEL GESTARTET")];
  const running = slots.filter((s) => !s.free).length;
  const section = (title, status, cls, cards) => el("section", { class: "t-round" },
    el("div", { class: "t-head" }, el("h3", {}, title), el("span", { class: `t-status ${cls}` }, status)),
    el("div", { class: "t-grid" }, cards));
  const card = (s) => tournamentMatch(s.m, s.m.court);
  const status = S.no_new_games ? "LETZTE SPIELE" : S.finale && S.finale.active ? "FINAL PHASE"
    : `${running} VON ${slots.length} COURTS`;
  return [
    slots.length && (running || !S.no_new_games) ? section("NOW PLAYING", status, "st-live", slots.map(card)) : null,
    done.length ? section("RESULTS", `${done.length} SPIELE`, "st-done", done.map((m) => tournamentMatch(m, m.court))) : null,
  ].filter(Boolean);
}

function tournamentMatch(m, gameNo) {
  const r = m.result;
  const side = (ids, letter) => {
    const won = r && (letter === "a" ? r.sets_a > r.sets_b : r.sets_b > r.sets_a);
    return el("div", { class: "tm-side" + (r ? (won ? " won" : " lost") : "") },
      el("span", { class: "tm-faces" }, ids.map((id) => avatar(pname(id), "avatar-sm"))),
      el("span", { class: "tm-names" }, ids.map((id) => el("span", {}, pname(id)))));
  };
  return el("div", { class: "t-match" + (r ? " done" : "") },
    el("div", { class: "tm-head" }, el("span", {}, `GAME ${gameNo}`), el("span", {}, courtText(m))),
    side(m.team_a, "a"),
    el("div", { class: "tm-mid" + (!r && m.live ? " live" : "") },
      r ? resultText(r) : m.live ? `LIVE\n${liveInfo(m.live).text}` : "VS"),
    side(m.team_b, "b"));
}

// ------------------------------------------------------------------ VS-Bild (für PREVIEW und ANZEIGEMODUS)

function fighter(id, step) {
  return el("div", { class: "fighter", "data-step": step },
    avatar(pname(id), "avatar-xl", 128),
    el("div", { class: "fighter-name" }, pname(id).toUpperCase()));
}

/** Komplettes VS-Bild einer Partie. Elemente mit data-step werden in der PREVIEW nacheinander eingeblendet. */
function vsFrame(rnd, m, gameNo, total) {
  const r = m.result;
  const winner = r ? (r.sets_a > r.sets_b ? "a" : "b") : null;
  const team = (ids, side) => el("div", { class: `vs-team vs-${side}` + (winner ? (winner === side ? " winner" : " loser") : "") },
    fighter(ids[0], `${side}1`),
    el("div", { class: "vs-and", "data-step": `${side}and` }, "AND"),
    fighter(ids[1], `${side}2`),
    winner === side ? el("div", { class: "vs-win" }, "WIN") : null);
  return el("div", { class: "vs-frame" + (r ? " decided" : "") },
    el("div", { class: "vs-bolt", "aria-hidden": "true" }),
    // Feld-Modus: der Court steht gross oben (dort spielt man), Spielnummer klein daneben
    rnd.feld
      ? el("div", { class: "vs-head feld", "data-step": "head" },
        el("span", { class: "vs-court" }, courtText(m)),
        el("span", { class: "vs-game" }, `GAME ${m.court}`))
      : el("div", { class: "vs-head", "data-step": "head" },
        el("span", {}, `ROUND ${rnd.number}`),
        el("span", { class: "vs-game" }, `GAME ${gameNo}${total ? `/${total}` : ""}`),
        el("span", {}, courtText(m))),
    team(m.team_a, "a"),
    // fertiges Spiel: Sätze gross in der Mitte statt "VS"
    el("div", { class: "vs-center" + (r ? " vs-sets" : ""), "data-step": "vs" }, r ? `${r.sets_a}:${r.sets_b}` : "VS"),
    team(m.team_b, "b"),
    el("div", { class: "vs-foot" + (!r && m.live ? " live-score" : "") }, footText(m)));
}

/** Unten im VS-Bild: Endresultat, Zwischenstand oder FIGHT! */
function footText(m) {
  if (m.result) return `FINAL  ${resultText(m.result)}`;
  if (m.live) {
    const info = liveInfo(m.live);
    return `LIVE  ${info.a}:${info.b}  ·  ${info.text}`;
  }
  return "FIGHT!";
}

/** Großer Schriftzug mitten im Bild (ROUND 2 / GAME 1 / VERSUS / FIGHT!). */
async function callout(token, stage, text, sound, ms) {
  const node = el("div", { class: "callout" }, text);
  stage.append(node);
  if (sound) sound();
  try {
    await waitFor(token, ms);
  } finally {
    node.remove();
  }
}

// ------------------------------------------------------------------ PREVIEW

async function startPreview() {
  const token = displayToken;
  const stage = $("#preview-stage");
  stage.replaceChildren();
  // Feld-Modus: die neu angesetzten Spiele (automatisch) bzw. alle laufenden (von Hand gestartet)
  const queue = introQueue;
  introQueue = null;
  const rnd = isFeld() ? (queue || runningGames()).length ? feldRound(queue || runningGames()) : null : runningRound();
  if (rnd && rnd.feld) rnd.matches.forEach((m) => introSeen.add(m.id));
  if (!rnd) {
    stage.append(el("div", { class: "stage-msg" },
      el("div", { class: "callout static" }, isFeld() ? "NO GAME" : "NO NEXT ROUND"),
      el("p", {}, isFeld() ? "Im Admin-Tool die Spiele starten – neue Spiele werden hier automatisch angekündigt."
        : "Im Admin-Tool die nächste Runde einteilen, dann hier die PREVIEW abspielen.")));
    return;
  }
  preloadFighters(rnd);
  try {
    stage.append(el("div", { class: "vs-bolt solo", "aria-hidden": "true" }));
    await waitFor(token, 500);
    await callout(token, stage, rnd.feld ? "NEXT GAME" + (rnd.matches.length > 1 ? "S" : "") : `ROUND ${rnd.number}`, sfx.round, 2200);
    for (const [i, m] of rnd.matches.entries()) {
      const frame = vsFrame(rnd, m, i + 1, rnd.matches.length);
      frame.classList.add("preview");
      stage.replaceChildren(frame);
      await waitFor(token, 400);
      await callout(token, stage, rnd.feld ? (m.court_name || `GAME ${m.court}`).toUpperCase() : `GAME ${i + 1}`, sfx.whoosh, 1700);
      frame.querySelector('[data-step="head"]').classList.add("on");
      const steps = [["a1", sfx.punch, 1300], ["aand", sfx.blip, 900], ["a2", sfx.punch, 1300],
        ["versus", null, 0], ["b1", sfx.punch, 1300], ["band", sfx.blip, 900], ["b2", sfx.punch, 1300]];
      for (const [step, sound, ms] of steps) {
        if (step === "versus") {
          await callout(token, stage, "VERSUS", sfx.slam, 1200);
          frame.querySelector('[data-step="vs"]').classList.add("on");
          await waitFor(token, 500);
          continue;
        }
        // Spieler mit Charakterbild (web/fighters/) bekommen vorher ihren grossen Auftritt
        const player = { a1: m.team_a[0], a2: m.team_a[1], b1: m.team_b[0], b2: m.team_b[1] }[step];
        if (player && fighterUrl(pname(player))) await fighterIntro(token, stage, pname(player), step[0]);
        frame.querySelector(`[data-step="${step}"]`).classList.add("on");
        sound();
        await waitFor(token, ms);
      }
      frame.classList.add("complete");
      await waitFor(token, 2600);
    }
    stage.replaceChildren(el("div", { class: "vs-bolt solo", "aria-hidden": "true" }));
    await callout(token, stage, "FIGHT!", sfx.fight, 1800);
    showView("live");
  } catch (err) {
    if (err !== CANCEL) throw err;
  }
}

/**
 * Charakter-Vorstellung im Vollbild (ca. 3 s): Das Bild rast mit Speed-Lines von der Teamseite
 * herein, Aufprall mit Blitz und Wackeln, dann Kampfhaltung (Atmen/Wippen), Aura, Funken und
 * Kamerafahrt; der Name knallt dazu. Fighter dürfen Standbilder, animierte GIF/WebP oder Videos sein.
 */
const isVideo = (url) => /\.(mp4|webm)$/i.test(url);

function fighterMedia(url, cls) {
  if (!isVideo(url)) return el("img", { class: cls, src: url, alt: "" });
  const v = el("video", { class: cls, src: url, autoplay: true, loop: true, playsinline: true, preload: "auto" });
  v.muted = true; // nötig, damit der Browser automatisch abspielt
  v.play().catch(() => {});
  return v;
}

/** Aufsteigende Funken an zufälligen Stellen */
function embers(count) {
  const r = (a, b) => a + Math.random() * (b - a);
  return Array.from({ length: count }, () => el("i", {
    style: `--x:${r(0, 100).toFixed(1)}%;--s:${r(2, 6).toFixed(1)}px;--d:${r(.3, 1.6).toFixed(2)}s;`
      + `--t:${r(1.1, 2.2).toFixed(2)}s;--dx:${r(-60, 60).toFixed(0)}px`,
  }));
}

async function fighterIntro(token, stage, name, side) {
  const url = fighterUrl(name);
  const node = el("div", { class: `fighter-intro side-${side}${isVideo(url) ? " is-video" : ""}` },
    fighterMedia(url, "fi-bg"),
    el("div", { class: "fi-aura" }),
    el("div", { class: "fi-cam" }, fighterMedia(url, "fi-img")),
    el("div", { class: "fi-embers" }, embers(28)),
    el("div", { class: "fi-lines" }),
    el("div", { class: "fi-flash" }),
    el("div", { class: "fi-name" },
      el("span", { class: "fi-team" }, side === "a" ? "TEAM BLUE" : "TEAM RED"),
      el("span", { class: "fi-player" }, name.toUpperCase())));
  stage.append(node);
  sfx.whoosh();
  try {
    await waitFor(token, 380);
    sfx.slam();
    await waitFor(token, 1500);
    sfx.punch(); // zweiter Kamera-Ruck
    await waitFor(token, 1150);
  } finally {
    node.remove();
  }
}

// Bilder/Videos vorab laden, damit die Vorstellung ohne Ruckeln startet
function preloadFighters(rnd) {
  for (const id of rnd.matches.flatMap((m) => [...m.team_a, ...m.team_b])) {
    const url = fighterUrl(pname(id));
    if (!url) continue;
    if (isVideo(url)) fetch(url).catch(() => {});
    else new Image().src = url;
  }
}

// ------------------------------------------------------------------ ANZEIGEMODUS (Endlosschleife)

async function startLive() {
  const token = displayToken;
  const stage = $("#live-stage");
  stage.replaceChildren();
  if (KIOSK === "rangliste") return startRanking(token, stage);
  let index = 0;
  try {
    for (;;) {
      if (bridge) S = JSON.parse(bridge.state()); // immer den neuesten Stand zeigen
      // Feld-Modus: pro Court eine Folie – laufendes Spiel oder (Court frei) das letzte dort
      const slots = !S.error && isFeld() && !(S.no_new_games && !runningGames().length) ? courtSlots() : [];
      const rnd = S.error ? null : isFeld() ? (slots.length ? feldRound(slots.map((s) => s.m)) : null) : currentRound();
      if (rnd && index < rnd.matches.length) {
        const frame = vsFrame(rnd, rnd.matches[index], index + 1, rnd.matches.length);
        frame.classList.add("full");
        crossfade(stage, frame, SLIDE_SECONDS);
        index += 1;
        await waitFor(token, SLIDE_SECONDS * 1000);
      } else if (index !== RESULTS_DONE && !KIOSK && isFeld() && !S.error && S.games.some((g) => g.result)) {
        // Feld-Modus: die letzten Resultate auf einem Bild, danach der Punktestand
        // (nicht auf dem festen Bildschirm ?anzeigemodus: der zeigt nur die Courts)
        fitCards(crossfade(stage, resultsSlide(), RESULTS_SECONDS));
        index = RESULTS_DONE;
        await waitFor(token, RESULTS_SECONDS * 1000);
      } else if (KIOSK && index > 0) {
        // fester Bildschirm ?anzeigemodus: Punktestand und Resultate stehen auf dem Ranglisten-
        // Bildschirm, also gleich wieder von vorn (Punktestand nur, wenn sonst nichts zu zeigen ist)
        index = 0;
      } else {
        await showScores(token, stage);
        index = 0;
      }
    }
  } catch (err) {
    if (err !== CANCEL) throw err;
  }
}

const RESULTS_DONE = Infinity; // Marke in startLive: Resultat-Bild ist gezeigt
const RESULTS_SECONDS = 15;

/** Fester Bildschirm ?rangliste: Punktestand und (sobald es welche gibt) die letzten Resultate im Wechsel. */
async function startRanking(token, stage) {
  try {
    for (;;) {
      if (bridge) S = JSON.parse(bridge.state());
      await showScores(token, stage);
      if (bridge) S = JSON.parse(bridge.state());
      if (S.error || !finishedMatches().length) continue;
      fitCards(crossfade(stage, resultsSlide(), RESULTS_SECONDS));
      await waitFor(token, RESULTS_SECONDS * 1000);
    }
  } catch (err) {
    if (err !== CANCEL) throw err;
  }
}

/** Alle fertigen Partien, neueste zuerst (Feld-Modus: Spiele; Runden-Modus: Partien aller Runden). */
function finishedMatches() {
  const all = isFeld() ? S.games : (S.rounds || []).flatMap((r) => r.matches);
  return all.filter((m) => m.result).reverse();
}

/** Die neuesten fertigen Partien; was nicht auf den Bildschirm passt, entfernt fitCards(). */
function resultsSlide() {
  return el("div", { class: "live-scores live-results" },
    el("h2", { class: "display-title" }, "RESULTS"),
    el("div", { class: "t-grid" }, finishedMatches().slice(0, 40).map((m) => tournamentMatch(m, m.court))));
}

/** Resultat-Karten, die unten aus dem Bild ragen würden, weglassen (die ältesten stehen hinten). */
function fitCards(slide) {
  const box = slide.querySelector(".live-results");
  const grid = box && box.querySelector(".t-grid");
  if (!grid) return;
  const bottom = box.getBoundingClientRect().bottom - 12;
  while (grid.children.length > 1 && grid.lastElementChild.getBoundingClientRect().bottom > bottom) grid.lastElementChild.remove();
}

function scoresSlide(from = 0) {
  return el("div", { class: "live-scores" },
    el("h2", { class: "display-title" }, "PUNKTESTAND"),
    S.error ? el("p", { class: "empty" }, "TURNIERDATEI FEHLERHAFT") : scoresBoard("player", from));
}

/** Punktestand als Bild(er): passt die Rangliste nicht aufs Bild, wird seitenweise übergeblendet. */
async function showScores(token, stage) {
  const total = S.error ? 0 : S.standings.length;
  let from = 0;
  do {
    const shown = fitRows(crossfade(stage, scoresSlide(from), SCORES_SECONDS));
    await waitFor(token, SCORES_SECONDS * 1000);
    from += Math.max(1, shown);
  } while (from < total);
}

const MIN_BOARD_SCALE = 0.55; // so weit wird die Rangliste höchstens verkleinert, danach geblättert

/** Rangliste ins Bild einpassen: zuerst verkleinern (bis MIN_BOARD_SCALE), was dann noch
 *  unten herausragt, entfernen (kommt auf der nächsten Seite). Gibt die Anzahl gezeigter Zeilen zurück. */
function fitRows(slide) {
  const box = slide.querySelector(".live-scores");
  const rows = () => box.querySelectorAll(".brow:not(.brow-head)");
  const bottom = box.getBoundingClientRect().bottom - 8;
  const board = box.querySelector(".board");
  if (board) {
    const rect = board.getBoundingClientRect();
    if (rect.bottom > bottom) {
      board.style.transformOrigin = "top center";
      board.style.transform = `scale(${Math.max(MIN_BOARD_SCALE, (bottom - rect.top) / rect.height)})`;
    }
  }
  while (rows().length > 1 && rows()[rows().length - 1].getBoundingClientRect().bottom > bottom) rows()[rows().length - 1].remove();
  return rows().length;
}

/** Neues Bild weich über das alte blenden; unten läuft ein Zeitbalken. */
function crossfade(stage, content, seconds) {
  const slide = el("div", { class: "slide" }, content, el("div", { class: "slide-timer", style: `animation-duration:${seconds}s` }));
  const old = [...stage.children];
  stage.append(slide);
  requestAnimationFrame(() => requestAnimationFrame(() => slide.classList.add("in")));
  old.forEach((o) => {
    o.classList.remove("in");
    setTimeout(() => o.remove(), 1100);
  });
  return slide;
}

// ------------------------------------------------------------------ Events

function bindDisplayEvents() {
  document.querySelectorAll(".score-modes .key").forEach((b) => b.addEventListener("click", () => {
    scoreMode = b.dataset.mode;
    renderScoresView();
    sfx.blip();
  }));
  $("#preview-replay").addEventListener("click", () => showView("preview"));
  $("#preview-skip").addEventListener("click", () => showView("live"));
}
