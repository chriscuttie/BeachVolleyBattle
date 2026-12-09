// Beach Volley Battle – Anzeige für alle Spielenden:
// PUNKTESTAND, TURNIER, PREVIEW (Ankündigung der nächsten Runde) und AKTUELLE RUNDE (Endlosschleife).

const SLIDE_SECONDS = 10;  // AKTUELLE RUNDE: pro Partie
const SCORES_SECONDS = 20; // AKTUELLE RUNDE: Punktestand nach allen Partien
const CANCEL = Symbol("cancel");
let displayToken = 0;      // jede neue Anzeige bricht laufende Abläufe ab
let scoreMode = "player";  // PUNKTESTAND: "player" oder "team"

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
function scoresBoard(mode) {
  const team = mode === "team";
  const list = team ? S.team_standings : S.standings;
  if (!list.length) {
    return el("p", { class: "empty" }, team ? "NOCH KEINE TEAM-RESULTATE" : "NOCH KEINE SPIELER");
  }
  const head = el("div", { class: "brow brow-head" },
    el("span", {}, "#"), el("span", {}, ""), el("span", {}, team ? "TEAM" : "NAME"),
    el("span", {}, "PTS"), el("span", { class: "c-sp" }, "SP"), el("span", {}, "W-L"), el("span", {}, "SETS"),
    el("span", { class: "c-bh" }, team ? "" : "BH"));
  const rows = list.map((s) => el("div", { class: `brow rank-${Math.min(s.rank, 4)}` },
    el("span", { class: "b-rank" }, ORDINAL(s.rank)),
    el("span", { class: "b-faces" }, (team ? s.player_ids.map(pname) : [s.name]).map((n) => avatar(n, "avatar-sm"))),
    el("span", { class: "b-name" }, s.name.toUpperCase()),
    el("span", { class: "b-pts" }, String(s.points).padStart(3, "0")),
    el("span", { class: "c-sp" }, String(s.matches)),
    el("span", {}, `${s.wins}-${s.losses}`),
    el("span", {}, `${s.sets_won}:${s.sets_lost}`),
    el("span", { class: "c-bh" }, team ? "" : String(s.buchholz))));
  return el("div", { class: "board" + (list.length > 12 ? " two-col" : "") }, head, rows);
}

// ------------------------------------------------------------------ TURNIER

function roundStatus(rnd) {
  if (rnd.finished) return ["BEENDET", "st-done"];
  return doneCount(rnd) ? [`LÄUFT · ${doneCount(rnd)}/${rnd.matches.length}`, "st-live"] : ["NÄCHSTE RUNDE", "st-next"];
}

function renderTournamentView() {
  const box = $("#tournament-board");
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

// ------------------------------------------------------------------ VS-Bild (für PREVIEW und AKTUELLE RUNDE)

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
    el("div", { class: "vs-head", "data-step": "head" },
      el("span", {}, `ROUND ${rnd.number}`),
      el("span", { class: "vs-game" }, `GAME ${gameNo}${total ? `/${total}` : ""}`),
      el("span", {}, courtText(m))),
    team(m.team_a, "a"),
    el("div", { class: "vs-center", "data-step": "vs" }, "VS"),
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
  const rnd = runningRound();
  if (!rnd) {
    stage.append(el("div", { class: "stage-msg" },
      el("div", { class: "callout static" }, "NO NEXT ROUND"),
      el("p", {}, "Im Admin-Tool die nächste Runde einteilen, dann hier die PREVIEW abspielen.")));
    return;
  }
  preloadFighters(rnd);
  try {
    stage.append(el("div", { class: "vs-bolt solo", "aria-hidden": "true" }));
    await waitFor(token, 500);
    await callout(token, stage, `ROUND ${rnd.number}`, sfx.round, 2200);
    for (const [i, m] of rnd.matches.entries()) {
      const frame = vsFrame(rnd, m, i + 1, rnd.matches.length);
      frame.classList.add("preview");
      stage.replaceChildren(frame);
      await waitFor(token, 400);
      await callout(token, stage, `GAME ${i + 1}`, sfx.whoosh, 1700);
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

// ------------------------------------------------------------------ AKTUELLE RUNDE (Endlosschleife)

async function startLive() {
  const token = displayToken;
  const stage = $("#live-stage");
  stage.replaceChildren();
  let index = 0;
  try {
    for (;;) {
      if (bridge) S = JSON.parse(bridge.state()); // immer den neuesten Stand zeigen
      const rnd = S.error ? null : currentRound();
      if (rnd && index < rnd.matches.length) {
        const frame = vsFrame(rnd, rnd.matches[index], index + 1, rnd.matches.length);
        frame.classList.add("full");
        crossfade(stage, frame, SLIDE_SECONDS);
        index += 1;
        await waitFor(token, SLIDE_SECONDS * 1000);
      } else {
        crossfade(stage, scoresSlide(), SCORES_SECONDS);
        index = 0;
        await waitFor(token, SCORES_SECONDS * 1000);
      }
    }
  } catch (err) {
    if (err !== CANCEL) throw err;
  }
}

function scoresSlide() {
  return el("div", { class: "live-scores" },
    el("h2", { class: "display-title" }, "PUNKTESTAND"),
    S.error ? el("p", { class: "empty" }, "TURNIERDATEI FEHLERHAFT") : scoresBoard("player"));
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
