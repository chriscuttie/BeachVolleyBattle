# Online-Speicher einrichten (Supabase)

Einmalig, ca. 5 Minuten. Danach kann das Admin-Tool im Modus **Online** speichern, und alle
sehen den Stand über den normalen Link auf dem Handy.

## 1. Tabelle und Zugriffsregeln anlegen

Supabase-Dashboard → dein Projekt → **SQL Editor** → **New query** → den Inhalt von
[`schema.sql`](schema.sql) einfügen → **Run**. Es sollte „Success. No rows returned“ erscheinen.

## 2. Admin-Benutzer anlegen

**Authentication** → **Users** → **Add user** → **Create new user**:
E-Mail und Passwort eingeben, **Auto Confirm User** anhaken → **Create user**.

## 3. Diesen Benutzer als Admin freischalten

Wieder im **SQL Editor** (deine E-Mail einsetzen):

```sql
insert into public.admins (user_id)
select id from auth.users where email = 'deine@email.ch';
```

Ergebnis: „Success. 1 row affected“ (bei 0 rows stimmt die E-Mail nicht).

Weitere Admins genauso: Benutzer anlegen, dann diese Zeile mit deren E-Mail ausführen.
Admin entfernen: `delete from public.admins where user_id = (select id from auth.users where email = '…');`

## 4. Empfohlen: Selbst-Registrierung abschalten

**Authentication** → **Sign In / Providers** → **Allow new users to sign up** ausschalten.
(Auch ohne das kann ein fremdes Konto nichts schreiben – es steht ja nicht in `admins`.)

## Verbindung im Code

[`web/config.js`](../web/config.js): Project URL und **Publishable key** (Project Settings →
API Keys). Beide sind öffentlich. **Nie** den Secret key / service_role key eintragen.

## Was wo liegt

| Tabelle | Inhalt | Zugriff über die Website |
|---|---|---|
| `tournaments` | `id` (`main`), `file` (Turnierdatei), `state` (berechneter Zustand), `version`, `updated_at` | alle lesen, Admins anlegen/ändern |
| `admins` | `user_id` der freigeschalteten Admins | keiner (nur SQL Editor) |

Die Turnierdatei kann man im Notfall direkt im **Table Editor** (`tournaments` → Spalte `file`)
ansehen. Ändern besser im Admin-Tool (Tab Datei), sonst passt `state` nicht mehr dazu.
