// Beach Volley Battle – Browser-Oberfläche für das Turnier-Backend (Grundgerüst).
// Python (Pyodide) führt den Code aus beachturnier/ aus (über web/bridge.py);
// die Turnierdatei bleibt die Quelle der Wahrheit und wird nach jeder Aktion
// im localStorage gesichert.
//
// Aufteilung: app.js (Grundgerüst, Avatare, Navigation), display.js (Anzeige
// für alle: Punktestand, Turnier, Preview, Aktuelle Runde), admin.js (Verwaltung).

const PYODIDE_URL = "https://cdn.jsdelivr.net/pyodide/v0.27.7/full/";
const STORE_FILE = "beachturnier.file";
const STORE_SOUND = "beachturnier.sound";

const $ = (sel) => document.querySelector(sel);
let bridge = null;
let S = null; // aktueller Zustand (bridge.state())

function store(key, value) {
  try { localStorage.setItem(key, value); } catch { /* privater Modus o.ä. */ }
}
function recall(key) {
  try { return localStorage.getItem(key); } catch { return null; }
}

// ------------------------------------------------------------------ Sound

let audio = null;
let soundOn = recall(STORE_SOUND) !== "off";

function tone(freq, dur, when = 0, type = "square", vol = 0.05) {
  if (!soundOn || !audio) return;
  const t = audio.currentTime + when;
  const osc = audio.createOscillator();
  const gain = audio.createGain();
  osc.type = type;
  osc.frequency.setValueAtTime(freq, t);
  gain.gain.setValueAtTime(vol, t);
  gain.gain.exponentialRampToValueAtTime(0.0001, t + dur);
  osc.connect(gain).connect(audio.destination);
  osc.start(t);
  osc.stop(t + dur);
}

/** Rauschen (Schlag/Explosion) wie beim Rauschkanal alter Konsolen. */
function noise(dur, when = 0, vol = 0.09) {
  if (!soundOn || !audio) return;
  const t = audio.currentTime + when;
  const buffer = audio.createBuffer(1, Math.ceil(audio.sampleRate * dur), audio.sampleRate);
  const data = buffer.getChannelData(0);
  for (let i = 0; i < data.length; i++) data[i] = (Math.random() * 2 - 1) * (1 - i / data.length);
  const src = audio.createBufferSource();
  const gain = audio.createGain();
  src.buffer = buffer;
  gain.gain.setValueAtTime(vol, t);
  src.connect(gain).connect(audio.destination);
  src.start(t);
}

const sfx = {
  blip: () => tone(880, 0.05),
  error: () => { tone(160, 0.18, 0, "sawtooth"); tone(110, 0.25, 0.15, "sawtooth"); },
  coin: () => { tone(988, 0.08); tone(1319, 0.35, 0.08); },
  fanfare: () => [784, 784, 784, 1047, 988, 1047].forEach((f, i) => tone(f, 0.14, i * 0.12)),
  fight: () => { [196, 262, 392, 523].forEach((f, i) => tone(f, 0.09, i * 0.07, "square", 0.06)); noise(0.25, 0.32); },
  punch: () => { noise(0.14, 0, 0.12); tone(110, 0.16, 0, "triangle", 0.12); tone(70, 0.22, 0.04, "square", 0.05); },
  whoosh: () => { noise(0.18, 0, 0.05); tone(220, 0.12, 0, "sawtooth", 0.03); tone(440, 0.1, 0.06, "square", 0.03); },
  slam: () => { noise(0.35, 0, 0.14); tone(55, 0.4, 0, "square", 0.08); tone(82, 0.3, 0.02, "triangle", 0.1); },
  round: () => { [330, 330, 440].forEach((f, i) => tone(f, 0.12, i * 0.13, "square", 0.06)); noise(0.2, 0.3, 0.06); },
};

// ------------------------------------------------------------------ Python laden

async function boot() {
  loadAvatars();
  try {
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
    $("#loading").textContent = "READY";
    $("#loading").classList.remove("blink");
    $("#start").hidden = false;
    $("#start").focus();
  } catch (err) {
    console.error(err);
    $("#loading").textContent = "TILT! " + (err.message || err);
  }
}

function startGame() {
  try { audio = new (window.AudioContext || window.webkitAudioContext)(); } catch { audio = null; }
  sfx.coin();
  bridge.start(recall(STORE_FILE) || null);
  $("#attract").hidden = true;
  $("#app").hidden = false;
  refresh();
  showView(!S.error && S.players.length < 4 ? "admin" : "scores");
  if (!S.error && S.players.length < 4) showTab("players");
}

// ------------------------------------------------------------------ Zustand & Aktionen

function refresh() {
  S = JSON.parse(bridge.state());
  store(STORE_FILE, bridge.read_file());
  renderAdmin();
  renderDisplay();
}

/** Aktion im Backend ausführen; Fehler/Erfolg als Toast, danach neu zeichnen. */
function act(name, args = {}, { quiet = false } = {}) {
  const res = JSON.parse(bridge.api(name, JSON.stringify(args)));
  // Gemerkte Satz-Eingaben passen nach Team-/Rundenwechsel evtl. nicht mehr zu den Teams
  if (res.ok && ["swap_teams", "start_round", "cancel_round", "undo"].includes(name)) clearScoreDrafts();
  if (!res.ok) {
    toast(res.error, "err");
    sfx.error();
  } else if (res.message && !quiet) {
    toast(res.message, "ok");
  }
  refresh();
  return res;
}

const currentRound = () => (S && S.rounds.length ? S.rounds[S.rounds.length - 1] : null);
const runningRound = () => { const r = currentRound(); return r && !r.finished ? r : null; };
const doneCount = (r) => r.matches.filter((m) => m.result).length;
const pname = (id) => (S.players.find((p) => p.id === id) || { name: "?" }).name;
const teamName = (team) => team.map(pname).join(" / ");
const activePlayers = () => S.players.filter((p) => p.active);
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

// ------------------------------------------------------------------ Ansagen im Admin (K.O.! / PERFECT!)

let announceQueue = Promise.resolve();
function announce(...words) {
  announceQueue = announceQueue.then(async () => {
    const box = $("#announce");
    for (const word of words) {
      box.textContent = word;
      box.hidden = false;
      box.classList.remove("go");
      void box.offsetWidth;
      box.classList.add("go");
      await new Promise((r) => setTimeout(r, 900));
    }
    box.hidden = true;
  });
}

// ------------------------------------------------------------------ Avatare

// Bilder liegen in web/avatars/, Dateiname = Spielername (z.B. "Anna Lena.jpg").
// avatars/index.json listet sie (erzeugt von tools/build_site.py).
const AVATARS = {}; // normalisierter Name -> URL
const AVATAR_PX = 72; // Fotos werden verkleinert -> Retro-Pixel-Look

const normName = (name) => name.normalize("NFC").trim().toLowerCase().replace(/\s+/g, " ");

async function loadAvatars() {
  try {
    const files = await (await fetch("avatars/index.json", { cache: "no-cache" })).json();
    for (const file of files) {
      AVATARS[normName(file.replace(/\.[^.]+$/, ""))] = "avatars/" + encodeURIComponent(file);
    }
  } catch { /* keine Avatare -> erzeugte Pixel-Gesichter */ }
}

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

// ------------------------------------------------------------------ Navigation & Vollbild

const VIEWS = ["scores", "tournament", "preview", "live", "admin"];
let currentView = "scores";

function showView(name) {
  if (currentView === "admin" && name !== "admin" && !leaveAdmin()) return;
  currentView = name;
  document.querySelectorAll(".nav [data-view]").forEach((b) => b.classList.toggle("active", b.dataset.view === name));
  for (const v of VIEWS) $("#view-" + v).hidden = v !== name;
  document.body.dataset.view = name;
  stopDisplayLoops();
  if (name === "preview") startPreview();
  else if (name === "live") startLive();
  else if (name === "admin") renderAdmin();
  else renderDisplay();
  wakeScreen(name === "preview" || name === "live");
}

let wakeLock = null;
function wakeScreen(on) {
  try {
    if (on && !wakeLock && navigator.wakeLock) navigator.wakeLock.request("screen").then((l) => { wakeLock = l; }).catch(() => {});
    if (!on && wakeLock) { wakeLock.release().catch(() => {}); wakeLock = null; }
  } catch { /* nicht unterstützt */ }
}

function toggleFullscreen() {
  if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
  else document.documentElement.requestFullscreen?.().catch(() => toast("Vollbild wird von diesem Browser nicht unterstützt", "err"));
}

// Im Vollbild verschwindet die Menüleiste; Maus/Antippen holt sie kurz zurück.
let uiTimer = null;
function pokeUi() {
  document.body.classList.add("ui-visible");
  clearTimeout(uiTimer);
  uiTimer = setTimeout(() => document.body.classList.remove("ui-visible"), 3000);
}

// ------------------------------------------------------------------ Events

$("#start").addEventListener("click", startGame);
document.querySelectorAll(".nav [data-view]").forEach((b) => b.addEventListener("click", () => { showView(b.dataset.view); sfx.blip(); }));
$("#fullscreen").addEventListener("click", toggleFullscreen);
document.addEventListener("fullscreenchange", () => document.body.classList.toggle("fs", Boolean(document.fullscreenElement)));
["mousemove", "touchstart", "keydown"].forEach((ev) => document.addEventListener(ev, pokeUi, { passive: true }));
$("#sound").textContent = "SOUND: " + (soundOn ? "ON" : "OFF");
$("#sound").addEventListener("click", () => {
  soundOn = !soundOn;
  store(STORE_SOUND, soundOn ? "on" : "off");
  $("#sound").textContent = "SOUND: " + (soundOn ? "ON" : "OFF");
  sfx.blip();
});
bindAdminEvents();
bindDisplayEvents();

boot();
