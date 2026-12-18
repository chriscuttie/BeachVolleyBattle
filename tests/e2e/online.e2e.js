// End-to-End-Test Online-Modus: Admin-Tool + Handy-Anzeige gegen die nachgebaute Supabase
// (tests/fake_supabase.py), im echten Browser (Playwright/Chromium).
//
//   PYODIDE_DIR=/pfad/zu/node_modules/pyodide node tests/e2e/online.e2e.js
//
// PYODIDE_DIR: lokale Kopie von Pyodide 0.27.7 (npm install pyodide@0.27.7), damit der Test
// ohne CDN läuft. Baut die Seite nach _site/ und startet die nötigen Server selbst.
// Ausgabe: "OK" + Schritte, oder Fehler mit Exit-Code 1. Screenshots in E2E_SHOTS (optional).

const { spawn, execFileSync } = require("child_process");
const fs = require("fs");
const path = require("path");
let chromium;
try { ({ chromium } = require("playwright")); } catch { ({ chromium } = require("/opt/node22/lib/node_modules/playwright")); }

const ROOT = path.resolve(__dirname, "../..");
const PYO = process.env.PYODIDE_DIR;
const SHOTS = process.env.E2E_SHOTS;
const SITE_PORT = 8790, FAKE_PORT = 54329;
const SITE = `http://127.0.0.1:${SITE_PORT}`, FAKE = `http://127.0.0.1:${FAKE_PORT}`;
const TEST_CONFIG = `const CONFIG = { supabaseUrl: "${FAKE}", supabaseKey: "sb_publishable_test", tournamentId: "main", pollSeconds: 1 };`;

if (!PYO) { console.error("PYODIDE_DIR fehlt"); process.exit(2); }

const procs = [];
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const hook = (name, body = {}) => fetch(`${FAKE}/_test/${name}`, { method: "POST", body: JSON.stringify(body) }).then((r) => r.json());
const row = async () => (await hook("rows")).rows.main;
function check(cond, msg) { if (!cond) throw new Error("FEHLER: " + msg); console.log("  ✓ " + msg); }
async function until(fn, msg, ms = 8000) {
  const t0 = Date.now();
  while (Date.now() - t0 < ms) { try { if (await fn()) { console.log("  ✓ " + msg); return; } } catch { /* nochmals */ } await sleep(200); }
  throw new Error("FEHLER (Zeitlimit): " + msg);
}
const shot = (page, name) => SHOTS && page.screenshot({ path: path.join(SHOTS, `online-${name}.png`) });

async function newContext(browser, viewport) {
  const ctx = await browser.newContext({ viewport });
  await ctx.route("https://cdn.jsdelivr.net/pyodide/v0.27.7/full/**", (route) => {
    const file = path.join(PYO, path.basename(new URL(route.request().url()).pathname));
    route.fulfill({ body: fs.readFileSync(file), contentType: file.endsWith(".wasm") ? "application/wasm" : "text/javascript" });
  });
  await ctx.route(`${SITE}/config.js`, (route) => route.fulfill({ body: TEST_CONFIG, contentType: "text/javascript" }));
  return ctx;
}

let browser = null;
(async () => {
  execFileSync("python3", [path.join(ROOT, "tools/build_site.py"), path.join(ROOT, "_site")]);
  procs.push(spawn("python3", ["-m", "http.server", String(SITE_PORT), "--bind", "127.0.0.1"], { cwd: path.join(ROOT, "_site"), stdio: "ignore" }));
  procs.push(spawn("python3", [path.join(ROOT, "tests/fake_supabase.py"), String(FAKE_PORT)], { stdio: "ignore" }));
  await sleep(800);
  await hook("reset");

  browser = await chromium.launch();
  const errors = [];
  const laptop = await newContext(browser, { width: 1280, height: 860 });
  const admin = await laptop.newPage();
  admin.on("pageerror", (e) => errors.push("admin: " + e.message));
  let confirmAnswer = true;
  admin.on("dialog", (d) => (d.type() === "confirm" ? (confirmAnswer ? d.accept() : d.dismiss()) : d.accept()));

  console.log("Anmelden");
  await admin.goto(`${SITE}/admin.html`);
  await admin.waitForSelector("#app:not([hidden])", { timeout: 60000 });
  const syncText = await admin.textContent("#sync");
  check(syncText === "Lokal", `startet im Modus Lokal (${JSON.stringify(syncText)}) ${JSON.stringify(errors)}`);
  await admin.click('.tab[data-tab="file"]');
  await admin.click('#mode-switch button[data-mode="online"]');
  await admin.waitForSelector("#login-screen:not([hidden])");
  await admin.fill("#login-email", "admin@test");
  await admin.fill("#login-password", "falsch");
  await admin.click('#login button[type="submit"]');
  await until(async () => (await admin.textContent("#login-msg")).includes("falsch"), "falsches Passwort wird gemeldet");
  await admin.fill("#login-email", "gast@test");
  await admin.fill("#login-password", "geheim");
  await admin.click('#login button[type="submit"]');
  await until(async () => (await admin.textContent("#login-msg")).includes("nicht als Admin"), "Konto ohne Admin-Recht wird abgewiesen");
  await admin.fill("#login-email", "admin@test");
  await admin.fill("#login-password", "geheim");
  await admin.click('#login button[type="submit"]');
  await admin.waitForSelector("#app:not([hidden])");
  check((await admin.textContent("#sync")).startsWith("Online"), "Admin ist online");

  console.log("Speichern");
  await admin.click('.tab[data-tab="players"]');
  await admin.fill("#player-name", "Anna (w), Ben (m), Carla (w), David (m), Eva (w), Felix (m)");
  await admin.click('#add-player button[type="submit"]');
  await until(async () => (await row())?.state?.players?.length === 6, "6 Spieler online gespeichert (inkl. berechnetem Zustand)");
  check((await row()).file.includes("Anna (w)"), "Turnierdatei online im Textformat");
  await until(async () => (await admin.textContent("#sync")) === "Online · gespeichert", "Status: gespeichert");

  console.log("Handy (anderes Gerät)");
  const phoneCtx = await newContext(browser, { width: 390, height: 844 });
  const phone = await phoneCtx.newPage();
  phone.on("pageerror", (e) => errors.push("handy: " + e.message));
  let pyodideRequests = 0;
  phone.on("request", (r) => { if (r.url().includes("pyodide")) pyodideRequests++; });
  await phone.goto(`${SITE}/?menu`);
  await phone.waitForSelector("#start:not([hidden])", { timeout: 15000 })
    .catch(async (e) => { throw new Error(`Handy startet nicht: ${await phone.textContent("#loading")} ${JSON.stringify(errors)}`); });
  await phone.click("#start");
  await until(async () => (await phone.textContent("#scores-board")).includes("ANNA"), "Handy zeigt die Rangliste");
  check(pyodideRequests === 0, "Handy lädt kein Python");

  await admin.click('.tab[data-tab="round"]');
  await admin.locator(".btn.primary", { hasText: "starten" }).click();
  await phone.click('.nav [data-view="tournament"]');
  await until(async () => (await phone.textContent("#tournament-board")).match(/ROUND 1|RUNDE 1/i), "Handy sieht die neue Runde ohne Neuladen");
  await shot(phone, "handy-turnier");

  console.log("Änderung von einem anderen Gerät");
  await hook("bump");
  await until(async () => (await admin.textContent("#tournament-title")).includes("(fremd)"), "Admin übernimmt fremde Änderung");

  console.log("Netzausfall");
  await hook("offline", { on: true });
  const first = admin.locator(".score-table").first();
  const inputs = first.locator("input.score-input");
  await inputs.nth(0).fill("21"); await inputs.nth(3).fill("15");
  await inputs.nth(1).fill("21"); await inputs.nth(4).fill("17");
  await admin.locator(".match").first().locator(".btn.primary").click();
  await until(async () => (await admin.textContent("#sync")).includes("keine Verbindung"), "Status: keine Verbindung", 15000);
  check(!(await row()).file.includes("21:15"), "Resultat ist noch nicht online");
  await shot(admin, "admin-offline");
  await hook("offline", { on: false });
  await until(async () => (await row()).file.includes("21:15 21:17"), "nach Netzausfall automatisch nachgeholt", 15000);

  console.log("Konflikt");
  await hook("offline", { on: true });
  await admin.click('.tab[data-tab="players"]');
  await admin.fill("#tournament-name", "Mein Name");
  await admin.click('#rename-tournament button[type="submit"]');
  await hook("bump"); // anderes Gerät speichert während des Ausfalls
  confirmAnswer = true; // "deine Version hochladen"
  await hook("offline", { on: false });
  await until(async () => (await row()).file.includes("turnier: Mein Name"), "Konflikt: eigene Version hochgeladen", 15000);

  console.log("Neu laden");
  await until(async () => (await admin.textContent("#sync")) === "Online · gespeichert", "vor dem Neuladen: gespeichert");
  await hook("stale"); // z.B. neue Wertung im Programm, online liegt noch der alte berechnete Stand
  const before = (await row()).version;
  await admin.reload();
  await admin.waitForSelector("#app:not([hidden])", { timeout: 60000 });
  check((await admin.textContent("#tournament-title")) === "Mein Name", "nach Neuladen: online und angemeldet");
  await until(async () => { const r = await row(); return !r.state.veraltet && r.state.standings.length === 6; },
    "veralteter Zustand wird beim Öffnen neu berechnet und gespeichert");
  const after = (await row()).version;
  await admin.reload();
  await admin.waitForSelector("#app:not([hidden])", { timeout: 60000 });
  await sleep(1500);
  check((await row()).version === after && after === before + 1, "aktueller Zustand wird nicht erneut gespeichert");
  await admin.click('.tab[data-tab="file"]');
  await shot(admin, "admin-speicherort");

  console.log("Lokale Anzeige bleibt getrennt");
  const tv = await laptop.newPage();
  await tv.goto(`${SITE}/?menu&lokal`);
  await tv.waitForSelector("#start:not([hidden])", { timeout: 60000 });
  await tv.click("#start");
  check(!(await tv.textContent("#scores-board")).includes("ANNA"), "?menu&lokal zeigt den lokalen Speicher, nicht das Online-Turnier");

  console.log("Startadresse ohne Angabe = Anzeigemodus");
  const kiosk = await phoneCtx.newPage();
  kiosk.on("pageerror", (e) => errors.push("kiosk: " + e.message));
  await kiosk.goto(`${SITE}/`);
  await until(async () => (await kiosk.evaluate(() => document.body.dataset.view)) === "live", "…/ startet ohne Klick im Anzeigemodus");
  check(await kiosk.evaluate(() => getComputedStyle(document.querySelector(".topbar")).display === "none"), "ohne Menüleiste");

  check(errors.length === 0, "keine JavaScript-Fehler " + JSON.stringify(errors));
  await browser.close();
  console.log("OK");
})().catch((err) => { console.error(err.message || err); process.exitCode = 1; })
  .finally(async () => { if (browser) await browser.close().catch(() => {}); procs.forEach((p) => p.kill()); fs.rmSync(path.join(ROOT, "_site"), { recursive: true, force: true }); });
