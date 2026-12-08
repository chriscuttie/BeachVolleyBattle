-- Beach Volley Battle – Online-Speicher (Supabase / PostgreSQL)
--
-- Einmal im Supabase-Dashboard ausführen: SQL Editor -> New query -> einfügen -> Run.
-- Darf mehrfach ausgeführt werden (ändert nichts an vorhandenen Daten).
-- Anleitung und Admin-Freischaltung: supabase/README.md
--
-- Modell: eine Zeile pro Turnier. "file" ist die Turnierdatei (einzige Quelle der Wahrheit,
-- gleiches Textformat wie lokal), "state" der daraus berechnete Zustand für die Anzeige
-- (Rangliste, Runden …), damit Handys kein Python laden müssen. "version" zählt jede
-- Speicherung hoch; das Admin-Tool speichert nur, wenn die Version noch stimmt.

create table if not exists public.tournaments (
  id          text primary key,
  file        text not null,
  state       jsonb,
  version     integer not null default 1,
  updated_at  timestamptz not null default now()
);

-- Wer schreiben darf: nur Benutzer, die hier eingetragen sind (siehe README.md).
-- Keine Zugriffsregeln für diese Tabelle = über die Website nicht les- oder änderbar.
create table if not exists public.admins (
  user_id uuid primary key references auth.users (id) on delete cascade
);

create or replace function public.is_admin()
returns boolean
language sql
stable
security definer
set search_path = public
as $$
  select exists (select 1 from public.admins where user_id = auth.uid());
$$;

revoke all on function public.is_admin() from public;
grant execute on function public.is_admin() to anon, authenticated;

alter table public.tournaments enable row level security;
alter table public.admins enable row level security;

-- Alle dürfen lesen (Anzeige auf den Handys, ohne Anmeldung)
drop policy if exists "alle lesen" on public.tournaments;
create policy "alle lesen" on public.tournaments
  for select to anon, authenticated using (true);

-- Nur Admins dürfen anlegen und ändern; löschen über die Website gar nicht
drop policy if exists "admins anlegen" on public.tournaments;
create policy "admins anlegen" on public.tournaments
  for insert to authenticated with check (public.is_admin());

drop policy if exists "admins aendern" on public.tournaments;
create policy "admins aendern" on public.tournaments
  for update to authenticated using (public.is_admin()) with check (public.is_admin());

grant select on public.tournaments to anon, authenticated;
grant insert, update on public.tournaments to authenticated;
