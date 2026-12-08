// Speicherort "Online": die Turnierdatei liegt bei Supabase (Tabelle "tournaments", siehe
// supabase/schema.sql). Alle dürfen lesen (Anzeige auf den Handys), nur angemeldete Admins
// dürfen schreiben. Kein Supabase-SDK nötig: nur deren REST-Schnittstelle per fetch().
//
// Gleiche Schnittstelle wie LocalStore (storage/local.js), zusätzlich Anmeldung:
//   load()                -> Promise<{file, state}>   (null/null, wenn online noch nichts liegt)
//   save(file, state)     -> Promise<{ok, error?, conflict?, offline?}>
//                            conflict: jemand anderes hat seit dem letzten load() gespeichert
//                            offline:  keine Verbindung – später nochmals versuchen
//   subscribe(onChange)   fragt alle CONFIG.pollSeconds nach, ob sich etwas geändert hat;
//                         onChange({file, state}) darf false zurückgeben = "nicht übernommen"
//   signIn(email, pw), signOut(), isAdmin(), session
//
// Gleichzeitiges Bearbeiten: Jede Zeile hat eine Versionsnummer. Gespeichert wird nur,
// wenn die Version online noch die ist, die wir zuletzt gelesen haben ("optimistic locking").

const OnlineStore = {
  mode: "online",
  SESSION_KEY: "beachturnier.online.session",
  version: 0,       // zuletzt gelesene/geschriebene Version (0 = online noch nichts)
  fields: "file,state",
  onStatus: null,   // optional: (verbunden: boolean) => void

  get configured() { return Boolean(CONFIG.supabaseUrl && CONFIG.supabaseKey); },
  get session() {
    try { return JSON.parse(recall(this.SESSION_KEY)); } catch { return null; }
  },
  set session(value) {
    if (value) store(this.SESSION_KEY, JSON.stringify(value)); else forget(this.SESSION_KEY);
  },

  // ---------------------------------------------------------------- Daten

  async load() {
    const row = await this._fetchRow();
    this.version = row.version;
    return { file: row.file, state: row.state };
  },

  async _fetchRow() {
    const rows = await this._rest("GET", `tournaments?id=eq.${this._id()}&select=version,${this.fields}`);
    const row = rows[0] || {};
    return { version: row.version || 0, file: row.file ?? null, state: row.state ?? null };
  },

  async save(file, state) {
    try {
      await this._freshSession();
      if (!this.session) return { ok: false, error: "Nicht angemeldet" };
      const body = { file, state, version: this.version + 1, updated_at: new Date().toISOString() };
      let rows;
      if (this.version === 0) {
        rows = await this._rest("POST", "tournaments", { id: CONFIG.tournamentId, ...body }, true);
      } else {
        rows = await this._rest("PATCH", `tournaments?id=eq.${this._id()}&version=eq.${this.version}`, body, true);
      }
      if (!rows.length) return { ok: false, conflict: true };
      this.version = rows[0].version;
      return { ok: true };
    } catch (err) {
      if (err.status === 409) return { ok: false, conflict: true }; // Zeile wurde inzwischen angelegt
      if (err.offline) return { ok: false, offline: true };
      return { ok: false, error: err.message };
    }
  },

  subscribe(onChange) {
    const poll = async () => {
      try {
        const rows = await this._rest("GET", `tournaments?id=eq.${this._id()}&select=version`);
        this._setStatus(true);
        const remote = rows[0] ? rows[0].version : 0;
        if (remote === this.version) return;
        const row = await this._fetchRow();
        // onChange gibt false zurück, wenn es die Änderung (noch) nicht übernimmt – dann bleibt
        // unsere Version stehen, und ein späteres save() meldet korrekt einen Konflikt.
        if (onChange({ file: row.file, state: row.state }) !== false) this.version = row.version;
      } catch {
        this._setStatus(false);
      }
    };
    setInterval(poll, CONFIG.pollSeconds * 1000);
  },

  // ---------------------------------------------------------------- Anmeldung (Supabase Auth)

  async signIn(email, password) {
    const res = await this._auth("token?grant_type=password", { email, password });
    this.session = this._toSession(res);
    if (!(await this.isAdmin())) {
      this.signOut();
      throw new Error("Dieses Konto ist nicht als Admin freigeschaltet (siehe supabase/README.md).");
    }
  },

  signOut() {
    const s = this.session;
    this.session = null;
    if (s) this._fetch(`${CONFIG.supabaseUrl}/auth/v1/logout`, { method: "POST", headers: this._headers(s.access_token) }).catch(() => {});
  },

  async isAdmin() {
    await this._freshSession();
    if (!this.session) return false;
    try {
      return (await this._rest("POST", "rpc/is_admin", {})) === true;
    } catch (err) {
      if (err.offline) return true; // offline: Anmeldung behalten, Schreiben prüft der Server ohnehin
      return false;
    }
  },

  /** Zugangsschlüssel kurz vor Ablauf (nach 1 h) mit dem Refresh-Token erneuern. */
  async _freshSession() {
    const s = this.session;
    if (!s || Date.now() < s.expires_at - 60_000) return;
    try {
      this.session = this._toSession(await this._auth("token?grant_type=refresh_token", { refresh_token: s.refresh_token }));
    } catch (err) {
      if (!err.offline) this.session = null; // Refresh-Token ungültig -> neu anmelden
    }
  },

  _toSession(res) {
    return { access_token: res.access_token, refresh_token: res.refresh_token,
             expires_at: Date.now() + res.expires_in * 1000, email: res.user && res.user.email };
  },

  // ---------------------------------------------------------------- HTTP

  _id: () => encodeURIComponent(CONFIG.tournamentId),

  _headers(token) {
    const h = { apikey: CONFIG.supabaseKey, "Content-Type": "application/json" };
    if (token) h.Authorization = "Bearer " + token;
    return h;
  },

  async _rest(method, path, body, returnRows = false) {
    // Lesen ist öffentlich: ohne Anmeldung, damit ein abgelaufenes Login nie das Anzeigen stört
    const token = method !== "GET" && this.session ? this.session.access_token : null;
    const headers = this._headers(token);
    if (returnRows) headers.Prefer = "return=representation";
    const res = await this._fetch(`${CONFIG.supabaseUrl}/rest/v1/${path}`,
      { method, headers, body: body === undefined ? undefined : JSON.stringify(body) });
    const data = res.status === 204 ? [] : await res.json().catch(() => null);
    if (!res.ok) {
      const denied = res.status === 401 || res.status === 403 || (data && data.code === "42501");
      const missing = data && ["PGRST205", "42P01", "PGRST202", "42883"].includes(data.code);
      const err = new Error(denied ? "Keine Schreibrechte – bitte als Admin anmelden"
        : missing ? "Online-Speicher ist noch nicht eingerichtet (siehe supabase/README.md)"
        : `Online-Speicher: ${(data && (data.message || data.msg)) || res.status}`);
      err.status = res.status;
      throw err;
    }
    return data;
  },

  async _auth(path, body) {
    const res = await this._fetch(`${CONFIG.supabaseUrl}/auth/v1/${path}`,
      { method: "POST", headers: this._headers(), body: JSON.stringify(body) });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      const wrong = res.status === 400 || res.status === 401;
      const err = new Error(wrong ? "E-Mail oder Passwort falsch" : data.msg || data.message || `Fehler ${res.status}`);
      err.status = res.status;
      throw err;
    }
    return data;
  },

  /** fetch mit Zeitlimit; Netzwerkfehler werden als {offline: true} markiert. */
  async _fetch(url, options) {
    const ctrl = new AbortController();
    const timer = setTimeout(() => ctrl.abort(), 10_000);
    try {
      return await fetch(url, { ...options, signal: ctrl.signal, cache: "no-store" });
    } catch {
      const err = new Error("Keine Verbindung zum Online-Speicher");
      err.offline = true;
      throw err;
    } finally {
      clearTimeout(timer);
    }
  },

  _setStatus(connected) {
    if (this.onStatus) this.onStatus(connected);
  },
};
