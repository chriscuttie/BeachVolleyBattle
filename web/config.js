// Verbindung zum Online-Speicher (Supabase). Nur öffentliche Angaben!
// Der "publishable key" darf im Code stehen: Was er darf, regeln die Zugriffsregeln
// in supabase/schema.sql (alle lesen, nur freigeschaltete Admins schreiben).
// NIE den "secret key" / "service_role key" hier eintragen.
// Leere supabaseUrl = kein Online-Modus, alles bleibt lokal im Browser.

const CONFIG = {
  supabaseUrl: "https://thwhqvjkrnlcpbgtgthp.supabase.co",
  supabaseKey: "sb_publishable_e01jMuAYsrQfNbs97JEzBQ_Iyx3Wj84",
  tournamentId: "main", // Zeile in der Tabelle "tournaments"
  pollSeconds: 3,       // so oft schauen Anzeige und Admin-Tool nach Änderungen
};
