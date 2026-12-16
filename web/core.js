// Beach Volley Battle – gemeinsamer Kern für Anzeige (index.html) und Admin-Tool (admin.html):
// Python-Backend laden, Zustand lesen, kleine Helfer, Avatare.
// WO die Turnierdatei liegt (Browser oder online), regeln die Speicher-Module in storage/.

const PYODIDE_URL = "https://cdn.jsdelivr.net/pyodide/v0.27.7/full/";
const CHANNEL_NAME = "beachvolleybattle"; // Befehle Admin-Tool -> Anzeige (gleicher Browser)

const $ = (sel) => document.querySelector(sel);
let bridge = null; // Python-Backend (web/bridge.py), nur wenn geladen
let S = null;      // aktueller Zustand, wie bridge.state() ihn liefert

function store(key, value) {
  try { localStorage.setItem(key, value); } catch { /* privater Modus o.ä. */ }
}
function recall(key) {
  try { return localStorage.getItem(key); } catch { return null; }
}
function forget(key) {
  try { localStorage.removeItem(key); } catch { /* egal */ }
}

function loadScript(src) {
  return new Promise((resolve, reject) => {
    const script = Object.assign(document.createElement("script"), { src, onload: resolve });
    script.onerror = () => reject(new Error("Konnte nicht laden: " + src));
    document.head.append(script);
  });
}

/** Python (Pyodide, ~10 MB) und das Turnier-Backend laden; danach ist `bridge` verfügbar. */
async function loadBridge(fileText) {
  if (!window.loadPyodide) await loadScript(PYODIDE_URL + "pyodide.js");
  const py = await loadPyodide({ indexURL: PYODIDE_URL });
  const files = await (await fetch("beachturnier/files.json")).json();
  py.FS.mkdirTree("/home/pyodide/beachturnier");
  for (const name of files) {
    const src = await (await fetch("beachturnier/" + name)).text();
    py.FS.writeFile("/home/pyodide/beachturnier/" + name, src);
  }
  py.FS.writeFile("/home/pyodide/bridge.py", await (await fetch("bridge.py")).text());
  py.runPython("import sys; sys.path.insert(0, '/home/pyodide')");
  bridge = py.pyimport("bridge");
  bridge.start(fileText || null);
  return bridge;
}

/** Zustand neu aus dem Backend lesen. */
function readState() {
  S = JSON.parse(bridge.state());
  return S;
}

/** Zustand ohne Turnier (z.B. online noch nichts gespeichert). */
const EMPTY_STATE = { name: "Beach Volley Battle", mode: "runden", closed: false, finale: null, no_new_games: false, bye_points: 2, courts: [], games: [], court_status: [], waiting: [], players: [], rounds: [], standings: [], team_standings: [], can_undo: false };

const currentRound = () => (S && S.rounds.length ? S.rounds[S.rounds.length - 1] : null);
const runningRound = () => { const r = currentRound(); return r && !r.finished ? r : null; };
const doneCount = (r) => r.matches.filter((m) => m.result).length;
// Feld-Modus: keine Runden, die laufenden Spiele bilden eine "Runde" ohne Nummer (feld: true)
const isFeld = () => Boolean(S && S.mode === "feld");
const runningGames = () => (S.games || []).filter((g) => g.running);
const feldRound = (games) => ({ number: null, feld: true, finished: false, matches: games, bye_team: null, resting: [] });
const pname = (id) => (S.players.find((p) => p.id === id) || { name: "?" }).name;
const teamName = (team) => team.map(pname).join(" / ");
const activePlayers = () => S.players.filter((p) => p.active);
/** Zwischenstand: gewonnene Sätze und Satzpunkte, z.B. {a: 1, b: 0, text: "21:18"} */
const liveInfo = (sets) => ({
  a: sets.filter(([x, y]) => x > y).length,
  b: sets.filter(([x, y]) => y > x).length,
  text: sets.map(([x, y]) => `${x}:${y}`).join("  "),
});
const resultText = (r) => (r.set_scores ? r.set_scores.map(([a, b]) => `${a}:${b}`).join("  ") : `${r.sets_a}:${r.sets_b}`);
const ORDINAL = (n) => n + (n % 10 === 1 && n % 100 !== 11 ? "ST" : n % 10 === 2 && n % 100 !== 12 ? "ND"
  : n % 10 === 3 && n % 100 !== 13 ? "RD" : "TH");

let toastTimer = null;
function toast(text, kind = "ok") {
  const t = $("#toast");
  t.textContent = text;
  t.className = "toast " + kind;
  t.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { t.hidden = true; }, kind === "err" ? 4500 : 2600);
}

/** Kleiner DOM-Helfer: el("div", {class: "x", onclick: fn}, "Text", kindElement) */
function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v === false || v == null) continue;
    if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
    else if (k === "class") node.className = v;
    else node.setAttribute(k, v === true ? "" : v);
  }
  for (const c of children.flat()) if (c != null && c !== false) node.append(c);
  return node;
}

// ------------------------------------------------------------------ Avatare

// Bilder liegen in web/avatars/, Dateiname = Spielername (z.B. "Anna Lena.jpg").
// avatars/index.json listet sie (erzeugt von tools/build_site.py).
const AVATARS = {}; // normalisierter Name -> URL
const AVATAR_PX = 72; // Fotos werden verkleinert -> Retro-Pixel-Look

// Namen tolerant vergleichen: Gross/klein egal, "_" = Leerzeichen ("doc_dari" = "Doc Dari"),
// "ö" = "oe" (Ordner "doerte" passt zu "Dörte"), Akzente egal
const normName = (name) => name.normalize("NFC").replace(/_/g, " ").trim().toLowerCase().replace(/\s+/g, " ")
  .replace(/ä/g, "ae").replace(/ö/g, "oe").replace(/ü/g, "ue").replace(/ß/g, "ss")
  .normalize("NFD").replace(/[\u0300-\u036f]/g, "");

// Charakter-Animationen für die PREVIEW: web/fighters/<Spielername>/intro.mp4 (+ avatar.jpg),
// erzeugt von tools/build_fighters.py. Ein avatar.jpg dort hat Vorrang vor web/avatars/.
const FIGHTERS = {}; // normalisierter Name -> URL der Intro-Animation

async function loadImageIndex(folder, target) {
  try {
    const files = await (await fetch(`${folder}/index.json`, { cache: "no-cache" })).json();
    for (const file of files) target[normName(file.replace(/\.[^.]+$/, ""))] = `${folder}/` + encodeURIComponent(file);
  } catch { /* Ordner leer oder nicht vorhanden */ }
}

async function loadFighterIndex() {
  try {
    const index = await (await fetch("fighters/index.json", { cache: "no-cache" })).json();
    for (const [player, files] of Object.entries(index)) {
      const url = (file) => `fighters/${encodeURIComponent(player)}/${encodeURIComponent(file)}`;
      const intro = files.find((f) => /^intro\./i.test(f));
      const face = files.find((f) => /^avatar\./i.test(f));
      if (intro) FIGHTERS[normName(player)] = url(intro);
      if (face) AVATARS[normName(player)] = url(face);
    }
  } catch { /* keine Fighter */ }
}

async function loadAvatars() {
  await loadImageIndex("avatars", AVATARS);
  await loadFighterIndex(); // nach den Avataren: Fighter-Porträts haben Vorrang
}

const fighterUrl = (name) => FIGHTERS[normName(name)] || null;

function hashString(text) {
  let h = 2166136261;
  for (const ch of text) h = Math.imul(h ^ ch.codePointAt(0), 16777619);
  return h >>> 0;
}

/** Avatar als Canvas: Foto (verpixelt, quadratisch zugeschnitten) oder erzeugtes Pixel-Gesicht. */
function avatar(name, size = "", px = AVATAR_PX) {
  const canvas = el("canvas", { class: `avatar ${size}`, width: px, height: px, "aria-label": name });
  const ctx2 = canvas.getContext("2d");
  pixelFace(ctx2, name, px);
  const url = AVATARS[normName(name)];
  if (url) {
    const img = new Image();
    img.onload = () => {
      // Porträts: quadratischer Ausschnitt, eher oben (Gesicht), nicht mittig
      const s = Math.min(img.width, img.height);
      const sx = (img.width - s) / 2;
      const sy = Math.max(0, (img.height - s) * 0.2);
      ctx2.imageSmoothingQuality = "high";
      ctx2.drawImage(img, sx, sy, s, s, 0, 0, px, px);
    };
    img.src = url;
  }
  return canvas;
}

/** Erzeugtes Pixel-Gesicht (12x12), Farben aus dem Namen abgeleitet – für Spieler ohne Bild. */
function pixelFace(c, name, px = AVATAR_PX) {
  const h = hashString(name);
  const pick = (list, shift) => list[(h >>> shift) % list.length];
  const bg = pick(["#2d6cdf", "#b5111a", "#3a2a58", "#1f6a4a", "#8a5a10", "#5a2a6a"], 0);
  const skin = pick(["#fce0a8", "#fcb8a0", "#e4a46c", "#ac7c00", "#fca044"], 3);
  const hair = pick(["#000000", "#503000", "#ac7c00", "#a81000", "#7c7c7c", "#f8b800"], 6);
  const shirt = pick(["#e9e6f2", "#1a1420", "#f2c14e", "#2c2a33", "#e0262f"], 9);
  const long = (h >>> 12) & 1;
  const map = [
    "............",
    "...HHHHHH...",
    "..HHHHHHHH..",
    "..HSSSSSSH..",
    "..SSESSESS..",
    "..SSSSSSSS..",
    "..SSSMMSSS..",
    "...SSSSSS...",
    long ? "..HSSSSSSH.." : "....SSSS....",
    ".TTTTTTTTTT.",
    "TTTTTTTTTTTT",
    "TTTTTTTTTTTT",
  ];
  const colors = { H: hair, S: skin, E: "#000000", M: "#a81000", T: shirt };
  const cell = px / 12;
  c.fillStyle = bg;
  c.fillRect(0, 0, px, px);
  map.forEach((row, y) => [...row].forEach((ch, x) => {
    if (colors[ch]) {
      c.fillStyle = colors[ch];
      c.fillRect(x * cell, y * cell, cell, cell);
    }
  }));
}
