// Beach Volley Battle – öffentliche Anzeige (index.html): Grundgerüst, Sound, Navigation, Vollbild.
// Die Ansichten selbst stehen in display.js, der gemeinsame Kern in core.js.
// Verwaltet wird das Turnier im separaten Admin-Tool (admin.html).
//
// Datenquelle (siehe docs/ARCHITEKTUR.md):
//   index.html         -> online (Supabase): fertig berechneter Zustand, OHNE Python – schnell auf Handys
//   …?lokal            -> Browser-Speicher wie das Admin-Tool im Modus "Lokal" (gleicher Browser, offline)
// Ansicht:
//   index.html                -> ANZEIGEMODUS als fester Bildschirm (ohne Bedienung, startet von selbst):
//                                nur die Courts/Partien inkl. automatischer Ankündigung neuer Spiele
//   index.html?rangliste      -> fester Bildschirm: PUNKTESTAND und die letzten Resultate im Wechsel
//   index.html?menu           -> normale Anzeige mit Menüleiste (PRESS START, alle Ansichten)
//   (index.html?anzeigemodus  -> wie ohne Angabe, bleibt für bestehende Links)
// Kombinierbar mit lokal, z.B. index.html?menu&lokal.
// Steuerbefehle vom Admin-Tool (z.B. "Preview starten") kommen über einen BroadcastChannel (gleicher Browser).

const STORE_SOUND = "beachturnier.sound";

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
  coin: () => { tone(988, 0.08); tone(1319, 0.35, 0.08); },
  fight: () => { [196, 262, 392, 523].forEach((f, i) => tone(f, 0.09, i * 0.07, "square", 0.06)); noise(0.25, 0.32); },
  punch: () => { noise(0.14, 0, 0.12); tone(110, 0.16, 0, "triangle", 0.12); tone(70, 0.22, 0.04, "square", 0.05); },
  whoosh: () => { noise(0.18, 0, 0.05); tone(220, 0.12, 0, "sawtooth", 0.03); tone(440, 0.1, 0.06, "square", 0.03); },
  slam: () => { noise(0.35, 0, 0.14); tone(55, 0.4, 0, "square", 0.08); tone(82, 0.3, 0.02, "triangle", 0.1); },
  round: () => { [330, 330, 440].forEach((f, i) => tone(f, 0.12, i * 0.13, "square", 0.06)); noise(0.2, 0.3, 0.06); },
};

// ------------------------------------------------------------------ Start

const PARAMS = new URLSearchParams(location.search);
const SOURCE = OnlineStore.configured && !PARAMS.has("lokal") ? OnlineStore : LocalStore;
/** Fester Bildschirm: zeigt nur diese Ansicht, startet ohne PRESS START, ignoriert Steuerbefehle. */
const KIOSK = PARAMS.has("rangliste") ? "rangliste" : PARAMS.has("menu") ? null : "anzeigemodus";
if (KIOSK) document.body.classList.add("kiosk", "fs");

async function boot() {
  loadAvatars();
  try {
    if (SOURCE === OnlineStore) {
      OnlineStore.fields = "state"; // die Anzeige braucht nur den fertigen Zustand
      S = (await OnlineStore.load()).state || EMPTY_STATE;
      OnlineStore.onStatus = (connected) => document.body.classList.toggle("offline", !connected);
      OnlineStore.subscribe(({ state }) => { S = state || EMPTY_STATE; dataChanged(); });
    } else {
      await loadBridge((await LocalStore.load()).file);
      readState();
      LocalStore.subscribe(({ file }) => {
        if (file === bridge.read_file()) return;
        bridge.start(file);
        readState();
        dataChanged();
      });
    }
    $("#loading").textContent = "READY";
    $("#loading").classList.remove("blink");
    if (KIOSK) return startGame();
    $("#start").hidden = false;
    $("#start").focus();
  } catch (err) {
    console.error(err);
    if (SOURCE === OnlineStore && err.offline) {
      $("#loading").textContent = "KEINE VERBINDUNG – NEUER VERSUCH …";
      setTimeout(boot, 5000);
    } else {
      $("#loading").textContent = "TILT! " + (err.message || err);
    }
  }
}

/** Neue Daten (Admin-Tool hat gespeichert). PREVIEW/ANZEIGEMODUS lesen S bei jedem Schritt selbst. */
function dataChanged() {
  if ($("#app").hidden) return;
  if (currentView === "scores" || currentView === "tournament") renderDisplay();
  announceNewGames();
}

function startGame() {
  try { audio = new (window.AudioContext || window.webkitAudioContext)(); } catch { audio = null; }
  sfx.coin();
  $("#attract").hidden = true;
  $("#app").hidden = false;
  refresh();
  markGamesSeen();
  showView(KIOSK ? "live" : "scores"); // beide festen Bildschirme laufen in der Bühne des Anzeigemodus
}

function refresh() {
  if (bridge) readState();
  renderDisplay();
}

// ------------------------------------------------------------------ Navigation & Vollbild

const VIEWS = ["scores", "tournament", "preview", "live"];
let currentView = "scores";

function showView(name) {
  if (!VIEWS.includes(name) || $("#app").hidden) return;
  currentView = name;
  document.querySelectorAll(".nav [data-view]").forEach((b) => b.classList.toggle("active", b.dataset.view === name));
  for (const v of VIEWS) $("#view-" + v).hidden = v !== name;
  document.body.dataset.view = name;
  stopDisplayLoops();
  if (name === "preview") startPreview();
  else if (name === "live") { if (!announceNewGames()) startLive(); }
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

// ------------------------------------------------------------------ Steuerbefehle vom Admin-Tool (gleicher Browser)

// Befehle aus dem Admin-Tool, z.B. {view: "preview"}
try {
  new BroadcastChannel(CHANNEL_NAME).onmessage = (e) => {
    if (e.data && e.data.view && !KIOSK) showView(e.data.view);
  };
} catch { /* BroadcastChannel nicht unterstützt */ }

// ------------------------------------------------------------------ Events

$("#start").addEventListener("click", startGame);
document.querySelectorAll(".nav [data-view]").forEach((b) => b.addEventListener("click", () => { showView(b.dataset.view); sfx.blip(); }));
$("#fullscreen").addEventListener("click", toggleFullscreen);
document.addEventListener("fullscreenchange", () => document.body.classList.toggle("fs", Boolean(KIOSK || document.fullscreenElement)));
["mousemove", "touchstart", "keydown"].forEach((ev) => document.addEventListener(ev, pokeUi, { passive: true }));
$("#sound").classList.toggle("muted", !soundOn);
$("#sound").addEventListener("click", () => {
  soundOn = !soundOn;
  store(STORE_SOUND, soundOn ? "on" : "off");
  $("#sound").classList.toggle("muted", !soundOn);
  sfx.blip();
});
bindDisplayEvents();

boot();
