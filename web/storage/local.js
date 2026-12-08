// Speicherort "Lokal": die Turnierdatei liegt im localStorage DIESES Browsers.
// Funktioniert ohne Internet-Konto; Admin-Tool und Anzeige müssen im selben Browser offen sein.
//
// Gleiche Schnittstelle wie OnlineStore (storage/online.js):
//   load()                -> Promise<{file, state}>   file = Turnierdatei (Text) oder null
//   save(file, state)     -> Promise<{ok, error?, conflict?, offline?}>
//   subscribe(onChange)   onChange({file, state}) wenn ein anderer Tab die Datei geändert hat

const LocalStore = {
  mode: "local",
  KEY: "beachturnier.file",

  async load() {
    return { file: recall(this.KEY), state: null };
  },

  async save(file) {
    store(this.KEY, file);
    return { ok: true };
  },

  subscribe(onChange) {
    window.addEventListener("storage", (e) => {
      if (e.key === this.KEY && e.newValue != null) onChange({ file: e.newValue, state: null });
    });
  },
};
