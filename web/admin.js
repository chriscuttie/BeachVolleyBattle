// Beach Volley Battle – ADMIN: Runden einteilen, Resultate eintragen, Spieler, Turnierdatei.

let draft = null;    // Team-Entwurf für die nächste Runde: {teams: [[id,id],…], resting: [id]}
let picked = null;   // ausgewählter Spieler im Entwurf: {list: "teams"|"resting", i, k}
let swapPick = null; // ausgewähltes Team zum Tauschen: {match: id|"bye", side: "a"|"b"}
let openSets = null; // Partie mit offenem "Resultat ändern"
let fileDirty = false;

function renderAdmin() {
  if (!S) return;
  renderRound();
  renderPlayers();
  $("#undo").disabled = !S.can_undo;
}

/** Vor dem Verlassen des Admin-Bereichs: ungespeicherte Dateiänderungen? */
function leaveAdmin() {
  if (fileDirty && !$("#tab-file").hidden) {
    if (confirm("Änderungen an der Turnierdatei speichern?")) saveFileTab();
    else fileDirty = false;
  }
  return true;
}

// ------------------------------------------------------------------ Tabs im Admin

const ADMIN_TABS = ["round", "players", "file"];

function showTab(name) {
  if (fileDirty && !$("#tab-file").hidden && name !== "file") {
    if (confirm("Änderungen an der Datei speichern?")) saveFileTab();
    else fileDirty = false;
  }
  document.querySelectorAll(".tab").forEach((t) => t.classList.toggle("active", t.dataset.tab === name));
  for (const tab of ADMIN_TABS) $("#tab-" + tab).hidden = tab !== name;
  swapPick = null;
  picked = null;
  if (name === "round") renderRound();
  if (name === "file") loadFileTab();
  if (name === "players" && S && !S.players.length) $("#player-name").focus();
  sfx.blip();
}

// ------------------------------------------------------------------ RUNDE

function renderRound() {
  const view = $("#round-view");
  view.replaceChildren();
  if (S.error) {
    view.append(el("p", { class: "empty" }, "TURNIERDATEI FEHLERHAFT – BITTE IM TAB DATEI KORRIGIEREN"),
      el("p", { class: "err-text" }, S.error));
    $("#history").hidden = true;
    return;
  }
  const running = runningRound();
  view.append(running ? courtsView(running) : setupView());
  renderHistory(running);
}

// ---- Nächste Runde einteilen

function setupView() {
  const box = el("div", { class: "setup" });
  const last = currentRound();
  const next = last ? last.number + 1 : 1;
  if (last) {
    box.append(el("div", { class: "complete" }, el("p", { class: "complete-title" }, `ROUND ${last.number} COMPLETE!`)));
  }
  if (activePlayers().length < 4) {
    box.append(el("p", { class: "empty" }, "INSERT PLAYERS – MINDESTENS 4 AKTIVE SPIELER"),
      el("button", { class: "key", onclick: () => showTab("players") }, "ZU DEN SPIELERN"));
    return box;
  }
  box.append(el("h3", { class: "view-title" }, `ROUND ${next} · TEAMS`));
  const modes = [["random", "ZUFALL"], ["similar", "ÄHNLICH"], ["balanced", "GEMISCHT"], ["manual", "SELBST"]];
  box.append(el("div", { class: "keys modes" },
    modes.map(([mode, label]) => el("button", {
      class: "key" + (draft && draft.mode === mode ? " key-on" : ""),
      onclick: () => makeDraft(mode),
    }, label))));
  if (!draft || !draftValid()) makeDraft(next === 1 ? "random" : "similar", true);
  if (!draft) return box;

  box.append(el("p", { class: "hint" }, draft.mode === "manual"
    ? "Tippe zwei Spieler ohne Team an: sie werden ein Team. Spieler im Team antippen und dann einen anderen: "
      + "die beiden tauschen. ✕ löst ein Team auf. Die Gegner bestimmt das System beim Start."
    : "Tippe zwei Spieler an, um sie zu tauschen. ✕ löst ein Team auf. Die Gegner bestimmt das System beim Start."));
  const grid = el("div", { class: "draft" });
  draft.teams.forEach((team, i) => {
    grid.append(el("div", { class: "draft-team" },
      el("div", { class: "draft-head" },
        el("span", { class: "label" }, `TEAM ${i + 1}`),
        el("button", { class: "swap", title: "Team auflösen", onclick: () => dissolveTeam(i) }, "✕")),
      el("div", { class: "chips" }, team.map((id, k) => chip(id, "teams", i, k)))));
  });
  box.append(grid);
  if (draft.resting.length) {
    box.append(el("div", { class: "draft-team resting" },
      el("span", { class: "label" }, `OHNE TEAM · PAUSIERT (+${S.bye_points})`),
      el("div", { class: "chips" }, draft.resting.map((id, k) => chip(id, "resting", k, null)))));
  }
  if (draft.teams.length % 2) {
    box.append(el("p", { class: "hint" }, "Ungerade Anzahl Teams: ein Team bekommt ein Freilos."));
  }
  box.append(el("button", {
    class: "btn btn-go",
    disabled: draft.teams.length < 2,
    onclick: () => {
      const n = draft.resting.length;
      if (n > 1 && !confirm(`${n} Spieler ohne Team pausieren diese Runde (+${S.bye_points} Punkte). Trotzdem starten?`)) return;
      const res = act("start_round", { teams: draft.teams }, { quiet: true });
      if (res.ok) {
        draft = null;
        sfx.fight();
        toast(`Runde ${next} eingeteilt – jetzt PREVIEW abspielen`, "ok");
      }
    },
  }, draft.teams.length < 2 ? "MINDESTENS 2 TEAMS BILDEN" : `▶ ROUND ${next} EINTEILEN`));
  return box;
}

function dissolveTeam(i) {
  draft.resting.push(...draft.teams[i]);
  draft.teams.splice(i, 1);
  picked = null;
  sfx.blip();
  renderRound();
}

function makeDraft(mode, silent = false) {
  if (mode === "manual") {
    // Alle aktiven Spieler (nach Rang) ohne Team – der Turnierleiter teilt selbst ein
    const ids = [...activePlayers()].sort((a, b) => a.rank - b.rank || a.name.localeCompare(b.name)).map((p) => p.id);
    draft = { mode, teams: [], resting: ids };
    picked = null;
    if (!silent) { sfx.blip(); renderRound(); }
    return;
  }
  const res = JSON.parse(bridge.api("suggest", JSON.stringify({ mode })));
  if (!res.ok) {
    if (!silent) { toast(res.error, "err"); sfx.error(); }
    draft = null;
    return;
  }
  draft = { mode, teams: res.teams, resting: res.resting };
  picked = null;
  if (!silent) { sfx.blip(); renderRound(); }
}

/** Entwurf passt nicht mehr, wenn sich die aktiven Spieler geändert haben. */
function draftValid() {
  const ids = [...draft.teams.flat(), ...draft.resting].sort().join();
  return ids === activePlayers().map((p) => p.id).sort().join();
}

function chip(id, list, i, k) {
  const isPicked = picked && picked.list === list && picked.i === i && picked.k === k;
  return el("button", {
    class: "chip" + (isPicked ? " picked" : "") + (list === "resting" ? " chip-rest" : ""),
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
      sfx.blip();
      renderRound();
    },
  }, avatar(pname(id), "avatar-xs"), pname(id));
}

// ---- Laufende Runde: Courts und Resultate

function courtsView(rnd) {
  const box = el("div", { class: "courts" });
  box.append(el("h3", { class: "view-title" },
    `ROUND ${rnd.number}${rnd.manual ? " (ANGEPASST)" : ""} · ${doneCount(rnd)}/${rnd.matches.length} COURTS`));
  box.append(el("div", { class: "keys show-keys" },
    el("button", { class: "key key-show", onclick: () => showView("preview") }, "▶ PREVIEW ABSPIELEN"),
    el("button", { class: "key key-show", onclick: () => showView("live") }, "▶ AKTUELLE RUNDE ANZEIGEN")));
  box.append(el("p", { class: "hint" },
    "Nach jeder Partie die Punkte pro Satz eintragen und speichern. ⇄ bei zwei Teams = Teams tauschen. (Zahl) = Teampunkte vor der Runde."));
  rnd.matches.forEach((m) => box.append(matchCard(m, true)));
  if (rnd.bye_team) {
    box.append(el("div", { class: "card bye" },
      el("span", { class: "label" }, `FREILOS (+${S.bye_points})`),
      el("span", { class: "team-name" }, teamName(rnd.bye_team)),
      swapButton("bye", "")));
  }
  if (rnd.resting.length) {
    box.append(el("div", { class: "card bye" },
      el("span", { class: "label" }, `PAUSE (+${S.bye_points})`),
      el("span", { class: "team-name" }, rnd.resting.map(pname).join(", "))));
  }
  box.append(el("div", { class: "keys" },
    el("button", {
      class: "key key-warn",
      onclick: () => {
        const msg = doneCount(rnd)
          ? `Runde ${rnd.number} hat schon ${doneCount(rnd)} Resultat(e). Wirklich löschen?`
          : `Runde ${rnd.number} löschen und Teams neu einteilen?`;
        if (confirm(msg)) act("cancel_round");
      },
    }, "RUNDE VERWERFEN")));
  return box;
}

function matchCard(m, current) {
  const r = m.result;
  const editing = !r || openSets === m.id;
  const side = (team, strength, letter) => {
    const won = r && (letter === "a" ? r.sets_a > r.sets_b : r.sets_b > r.sets_a);
    const lost = r && !won;
    return el("div", { class: "side" + (won ? " won" : "") + (lost ? " lost" : "") },
      el("div", { class: "team-line" },
        team.map((id) => avatar(pname(id), "avatar-xs")),
        el("span", { class: "team-name" }, teamName(team)),
        current ? el("span", { class: "strength" }, `(${strength})`) : null,
        current ? swapButton(m.id, letter) : null));
  };
  const card = el("div", { class: "card match" + (r ? " done" : "") },
    el("div", { class: "card-head" },
      el("span", { class: "label" }, current ? `COURT ${m.court}` : m.id.replace("-", " · ")),
      r ? el("span", { class: "result" }, resultText(r)) : null),
    el("div", { class: "sides" },
      side(m.team_a, m.strength_a, "a"),
      el("span", { class: "vs" }, "VS"),
      side(m.team_b, m.strength_b, "b")));
  if (editing) card.append(scoreForm(m));
  if (r) {
    card.append(el("div", { class: "card-actions" },
      el("button", {
        class: "link",
        onclick: () => {
          delete scoreDrafts[m.id];
          delete scoreErrors[m.id];
          openSets = openSets === m.id ? null : m.id;
          renderRound();
        },
      }, openSets === m.id ? "ABBRECHEN" : "RESULTAT ÄNDERN"),
      el("button", {
        class: "link",
        onclick: () => { if (confirm("Resultat löschen?")) { delete scoreDrafts[m.id]; act("clear_result", { match_id: m.id }); } },
      }, "RESULTAT LÖSCHEN")));
  }
  return card;
}

// Eingaben pro Partie merken, damit sie beim Neuzeichnen nicht verloren gehen
const scoreDrafts = {}; // match_id -> [["21","18"], ["", ""], ["", ""]]
const scoreErrors = {}; // match_id -> Fehlermeldung

function clearScoreDrafts() {
  for (const key of Object.keys(scoreDrafts)) delete scoreDrafts[key];
  for (const key of Object.keys(scoreErrors)) delete scoreErrors[key];
  openSets = null;
}

/** Formular: pro Satz zwei Zahlenfelder (links = erstes Team, rechts = zweites Team). */
function scoreForm(m) {
  if (!scoreDrafts[m.id]) {
    const sets = (m.result && m.result.set_scores) || [];
    scoreDrafts[m.id] = [0, 1, 2].map((i) => (sets[i] ? sets[i].map(String) : ["", ""]));
  }
  const values = scoreDrafts[m.id];
  const faces = (team) => el("span", { class: "score-team", title: teamName(team) }, team.map((id) => avatar(pname(id), "avatar-xs")));
  const inputs = [];
  const rows = [0, 1, 2].map((i) => {
    const field = (k) => {
      const input = el("input", {
        type: "number", inputmode: "numeric", min: "0", max: "99", class: "score-input",
        value: values[i][k], "aria-label": `Satz ${i + 1}, ${k ? "rechtes" : "linkes"} Team`,
        oninput: (e) => { values[i][k] = e.target.value.trim(); updateThirdSet(); },
      });
      inputs.push(input);
      return input;
    };
    return el("div", { class: "score-row" },
      el("span", { class: "score-label" }, `SATZ ${i + 1}`),
      field(0), el("span", { class: "score-colon" }, ":"), field(1));
  });
  const third = rows[2];
  function updateThirdSet() {
    const winner = (i) => {
      const [a, b] = values[i].map((v) => parseInt(v, 10));
      return Number.isNaN(a) || Number.isNaN(b) || a === b ? null : a > b ? "a" : "b";
    };
    const decided = winner(0) && winner(0) === winner(1);
    third.classList.toggle("off", Boolean(decided));
    third.querySelectorAll("input").forEach((x) => { x.disabled = Boolean(decided); });
  }
  updateThirdSet();
  // Enter springt ins nächste Feld, im letzten wird gespeichert
  inputs.forEach((input, idx) => input.addEventListener("keydown", (e) => {
    if (e.key !== "Enter") return;
    e.preventDefault();
    const next = inputs.slice(idx + 1).find((x) => !x.disabled);
    if (next) next.focus(); else saveScores(m);
  }));
  return el("form", { class: "score-form", onsubmit: (e) => { e.preventDefault(); saveScores(m); } },
    el("div", { class: "score-row score-head" },
      el("span", {}, ""),
      faces(m.team_a),
      el("span", {}, ""),
      faces(m.team_b)),
    rows,
    el("p", { class: "score-rules" }, "Satz 1 + 2 bis 21, Satz 3 bis 15 (nur bei 1:1) · immer 2 Punkte Abstand"),
    scoreErrors[m.id] ? el("p", { class: "score-error" }, scoreErrors[m.id]) : null,
    el("button", { class: "key key-save", type: "submit" }, m.result ? "ÄNDERUNG SPEICHERN" : "RESULTAT SPEICHERN"));
}

function saveScores(m) {
  const values = scoreDrafts[m.id];
  const parts = [];
  for (let i = 0; i < 3; i++) {
    const [a, b] = values[i];
    if (a === "" && b === "") continue;
    if (a === "" || b === "") {
      scoreErrors[m.id] = `Satz ${i + 1}: bitte beide Punktzahlen eingeben`;
      sfx.error();
      renderRound();
      return;
    }
    parts.push(`${a}:${b}`);
  }
  // Satz 3 nur mitschicken, wenn nach zwei Sätzen 1:1 steht
  const winners = parts.slice(0, 2).map((x) => { const [a, b] = x.split(":").map(Number); return a > b; });
  if (parts.length === 3 && winners.length === 2 && winners[0] === winners[1]) parts.pop();
  record(m, parts.join(" "));
}

function record(m, result) {
  const wasRunning = runningRound();
  const res = JSON.parse(bridge.api("record_result", JSON.stringify({ match_id: m.id, result })));
  if (!res.ok) {
    scoreErrors[m.id] = res.error;
    sfx.error();
    renderRound();
    return;
  }
  delete scoreErrors[m.id];
  delete scoreDrafts[m.id];
  openSets = null;
  refresh();
  toast(res.message, "ok");
  const r = currentRound();
  const saved = S.rounds.flatMap((x) => x.matches).find((x) => x.id === m.id);
  const perfect = saved && saved.result && Math.min(saved.result.sets_a, saved.result.sets_b) === 0;
  sfx.punch();
  if (wasRunning && r.number === wasRunning.number && r.finished) {
    announce(perfect ? "PERFECT!" : "K.O.!", `ROUND ${r.number} CLEAR!`);
    setTimeout(() => sfx.fanfare(), 900);
  } else {
    announce(perfect ? "PERFECT!" : "K.O.!");
  }
}

function swapButton(match, side) {
  const isPicked = swapPick && swapPick.match === match && swapPick.side === side;
  return el("button", {
    class: "swap" + (isPicked ? " picked" : ""),
    title: "Team tauschen",
    onclick: () => {
      if (!swapPick) {
        swapPick = { match, side };
        toast("Jetzt das zweite Team antippen (⇄)", "ok");
        renderRound();
        return;
      }
      const first = swapPick;
      swapPick = null;
      if (first.match === match && first.side === side) { renderRound(); return; }
      const rnd = runningRound();
      const touched = rnd.matches.filter((x) => (x.id === first.match || x.id === match) && x.result);
      if (touched.length && !confirm("Betroffene Partien haben schon Resultate, die verloren gehen. Weiter?")) {
        renderRound();
        return;
      }
      const res = act("swap_teams", { match_a: first.match, side_a: first.side, match_b: match, side_b: side,
        force: touched.length > 0 }, { quiet: true });
      if (res.ok) { toast("Teams getauscht", "ok"); sfx.blip(); }
    },
  }, "⇄");
}

// ---- Frühere Runden (Korrekturen)

function renderHistory(running) {
  const past = S.rounds.filter((r) => r !== running).reverse();
  const box = $("#history");
  box.hidden = past.length === 0;
  const list = $("#history-list");
  list.replaceChildren();
  for (const rnd of past) {
    list.append(el("h4", { class: "history-title" }, `ROUND ${rnd.number}${rnd.manual ? " (ANGEPASST)" : ""}`));
    rnd.matches.forEach((m) => list.append(matchCard(m, false)));
    const out = [rnd.bye_team ? `Freilos: ${teamName(rnd.bye_team)}` : null,
      rnd.resting.length ? `Pause: ${rnd.resting.map(pname).join(", ")}` : null].filter(Boolean);
    if (out.length) list.append(el("p", { class: "hint" }, out.join(" · ")));
  }
}

// ------------------------------------------------------------------ SPIELER

function renderPlayers() {
  const list = $("#player-list");
  list.replaceChildren();
  if (S.error) return;
  const active = activePlayers().length;
  $("#player-count").textContent =
    `${active} AKTIV · ${S.players.length - active} ABWESEND · SORTIERT NACH RANG`;
  if (document.activeElement !== $("#tournament-name")) $("#tournament-name").value = S.name;
  if (!S.players.length) {
    list.append(el("p", { class: "empty" }, "NO PLAYERS YET – OBEN NAMEN EINGEBEN"));
    return;
  }
  const players = [...S.players].sort((a, b) => a.rank - b.rank || a.name.localeCompare(b.name));
  for (const p of players) {
    list.append(el("div", { class: "player" + (p.active ? "" : " absent") },
      el("span", { class: "rank" }, `${p.rank}.`),
      avatar(p.name, "avatar-sm"),
      el("span", { class: "pname" }, p.name),
      el("span", { class: "pts" }, `${p.points} P`),
      el("button", {
        class: "key key-small " + (p.active ? "key-here" : "key-away"),
        title: p.active ? "Als abwesend markieren" : "Wieder dabei",
        onclick: () => { act("set_active", { player_id: p.id, active: !p.active }, { quiet: true }); draft = null; sfx.blip(); },
      }, p.active ? "DA" : "WEG"),
      el("button", {
        class: "key key-small",
        title: "Umbenennen",
        onclick: () => {
          const name = prompt("Neuer Name:", p.name);
          if (name && name.trim() !== p.name) act("rename_player", { player_id: p.id, name });
        },
      }, "✎"),
      el("button", {
        class: "key key-small key-warn",
        title: "Entfernen",
        onclick: () => {
          if (p.played) {
            toast(`${p.name} hat schon gespielt – stattdessen auf WEG setzen`, "err");
            sfx.error();
          } else if (confirm(`${p.name} entfernen?`)) {
            act("remove_player", { player_id: p.id });
            draft = null;
          }
        },
      }, "✕")));
  }
}

function addPlayers(e) {
  e.preventDefault();
  const input = $("#player-name");
  const names = input.value.split(/[,\n]/).map((x) => x.trim()).filter(Boolean);
  if (!names.length) return;
  const res = act("add_players", { names });
  if (res.ok) {
    input.value = "";
    draft = null;
    sfx.coin();
  }
  input.focus();
}

// ------------------------------------------------------------------ DATEI

function loadFileTab() {
  $("#file").value = bridge.read_file();
  fileDirty = false;
  $("#file-msg").textContent = "";
}

function saveFileTab() {
  const err = bridge.write_file($("#file").value);
  fileDirty = false;
  draft = null;
  clearScoreDrafts();
  refresh();
  const msg = $("#file-msg");
  msg.className = "file-msg " + (err ? "err" : "ok");
  msg.textContent = err ? "FEHLER: " + err : "GESPEICHERT ✓";
  err ? sfx.error() : sfx.coin();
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
  reader.onload = () => {
    $("#file").value = reader.result;
    saveFileTab();
  };
  reader.readAsText(file, "utf-8");
}

function newTournament() {
  if (!confirm("Neues Turnier starten? Die aktuelle Datei wird gelöscht (vorher DOWNLOAD als Backup!).")) return;
  bridge.start(null);
  draft = null;
  clearScoreDrafts();
  refresh();
  loadFileTab();
  toast("Neues Turnier angelegt", "ok");
}

// ------------------------------------------------------------------ Events

function bindAdminEvents() {
  document.querySelectorAll(".tab").forEach((b) => b.addEventListener("click", () => showTab(b.dataset.tab)));
  $("#add-player").addEventListener("submit", addPlayers);
  $("#rename-tournament").addEventListener("submit", (e) => {
    e.preventDefault();
    act("set_name", { name: $("#tournament-name").value });
    $("#tournament-name").blur();
  });
  $("#undo").addEventListener("click", () => {
    const res = act("undo");
    if (res.ok) { draft = null; sfx.blip(); }
  });
  $("#file").addEventListener("input", () => { fileDirty = true; });
  $("#file-save").addEventListener("click", saveFileTab);
  $("#file-download").addEventListener("click", download);
  $("#file-upload").addEventListener("change", (e) => e.target.files[0] && upload(e.target.files[0]));
  $("#file-new").addEventListener("click", newTournament);
}
