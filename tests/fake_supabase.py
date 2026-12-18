"""Nachgebaute Supabase für Tests – nur die Teile, die web/storage/online.js benutzt.

    python3 tests/fake_supabase.py [PORT]          (Standard 54321)

Bildet ab:
- Auth:  POST /auth/v1/token?grant_type=password|refresh_token, POST /auth/v1/logout
- REST:  GET/POST/PATCH /rest/v1/tournaments (Filter id=eq.X, version=eq.N; select=…),
         POST /rest/v1/rpc/is_admin
- Zugriffsregeln wie supabase/schema.sql: alle lesen, nur Admins anlegen/ändern
  (verweigertes PATCH liefert wie PostgREST einfach eine leere Liste).

Testkonten: admin@test / geheim (Admin), gast@test / geheim (kein Admin).
Hilfs-Endpunkte für Tests: POST /_test/reset, POST /_test/offline {"on": true|false},
POST /_test/bump (simuliert eine Änderung von einem anderen Gerät),
POST /_test/stale (gespeicherter Zustand veraltet, z.B. nach einem Update der Wertung).
"""

import json
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

USERS = {"admin@test": ("geheim", "u-admin"), "gast@test": ("geheim", "u-gast")}
ADMINS = {"u-admin"}
API_KEY = "sb_publishable_test"


class Store:
    def __init__(self):
        self.lock = threading.Lock()
        self.reset()

    def reset(self):
        self.rows: dict[str, dict] = {}
        self.tokens: dict[str, str] = {}  # access/refresh token -> user id
        self.offline = False
        self.requests: list[str] = []


DB = Store()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):  # ruhig
        pass

    # ------------------------------------------------------------ Hilfen

    def _send(self, status, data=None):
        body = b"" if data is None else json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, PATCH, OPTIONS")
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _body(self):
        n = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(n) or b"null") if n else None

    def _user(self):
        auth = self.headers.get("Authorization", "")
        return DB.tokens.get(auth[7:]) if auth.startswith("Bearer ") else None

    def _filters(self, query):
        out = {}
        for key, values in query.items():
            if key in ("select",):
                continue
            op, _, value = values[0].partition(".")
            if op == "eq":
                out[key] = value
        return out

    def _matches(self, row, filters):
        return all(str(row.get(k)) == v for k, v in filters.items())

    def _select(self, row, query):
        cols = query.get("select", ["*"])[0]
        return dict(row) if cols == "*" else {c: row.get(c) for c in cols.split(",")}

    def _guard(self):
        if DB.offline:
            self.connection.close()  # wie ein Netzausfall
            return False
        if self.headers.get("apikey") != API_KEY:
            self._send(401, {"message": "Invalid API key"})
            return False
        DB.requests.append(f"{self.command} {self.path}")
        return True

    # ------------------------------------------------------------ HTTP

    def do_OPTIONS(self):
        self._send(204)

    def do_GET(self):
        if not self._guard():
            return
        url = urlparse(self.path)
        query = parse_qs(url.query)
        if url.path == "/rest/v1/tournaments":
            filters = self._filters(query)
            with DB.lock:
                rows = [self._select(r, query) for r in DB.rows.values() if self._matches(r, filters)]
            return self._send(200, rows)
        self._send(404, {"message": "not found"})

    def do_POST(self):
        url = urlparse(self.path)
        if url.path.startswith("/_test/"):
            return self._test_hook(url.path)
        if not self._guard():
            return
        query = parse_qs(url.query)
        body = self._body()
        if url.path == "/auth/v1/token":
            return self._token(query.get("grant_type", [""])[0], body or {})
        if url.path == "/auth/v1/logout":
            return self._send(204)
        if url.path == "/rest/v1/rpc/is_admin":
            return self._send(200, self._user() in ADMINS)
        if url.path == "/rest/v1/tournaments":
            if self._user() not in ADMINS:
                return self._send(403, {"code": "42501", "message": "new row violates row-level security policy"})
            with DB.lock:
                if body["id"] in DB.rows:
                    return self._send(409, {"code": "23505", "message": "duplicate key value"})
                DB.rows[body["id"]] = dict(body)
            return self._send(201, [body])
        self._send(404, {"message": "not found"})

    def do_PATCH(self):
        if not self._guard():
            return
        url = urlparse(self.path)
        if url.path != "/rest/v1/tournaments":
            return self._send(404, {"message": "not found"})
        body = self._body()
        if self._user() not in ADMINS:
            return self._send(200, [])  # PostgREST: Zugriffsregel filtert die Zeilen einfach weg
        filters = self._filters(parse_qs(url.query))
        with DB.lock:
            hits = [r for r in DB.rows.values() if self._matches(r, filters)]
            for r in hits:
                r.update(body)
        self._send(200, hits)

    def _token(self, grant, body):
        if grant == "password":
            pw_uid = USERS.get(body.get("email"))
            if not pw_uid or pw_uid[0] != body.get("password"):
                return self._send(400, {"error": "invalid_grant", "msg": "Invalid login credentials"})
            uid, email = pw_uid[1], body["email"]
        elif grant == "refresh_token":
            uid = DB.tokens.get(body.get("refresh_token"))
            if not uid:
                return self._send(400, {"error": "invalid_grant", "msg": "Invalid Refresh Token"})
            email = next(e for e, (_, u) in USERS.items() if u == uid)
        else:
            return self._send(400, {"msg": "unsupported grant"})
        access, refresh = f"at-{uid}-{time.time_ns()}", f"rt-{uid}-{time.time_ns()}"
        DB.tokens[access] = DB.tokens[refresh] = uid
        self._send(200, {"access_token": access, "refresh_token": refresh, "expires_in": 3600,
                         "user": {"id": uid, "email": email}})

    def _test_hook(self, path):
        body = self._body() or {}
        if path == "/_test/reset":
            DB.reset()
        elif path == "/_test/offline":
            DB.offline = bool(body.get("on"))
        elif path == "/_test/bump":  # anderes Gerät ändert den Turniernamen
            with DB.lock:
                row = DB.rows[body.get("id", "main")]
                row["file"] = row["file"].replace("turnier: ", "turnier: (fremd) ", 1)
                row["version"] += 1
        elif path == "/_test/stale":  # berechneter Zustand passt nicht mehr zur Datei
            with DB.lock:
                row = DB.rows[body.get("id", "main")]
                row["state"] = {**row["state"], "standings": [], "veraltet": True}
        elif path == "/_test/rows":
            return self._send(200, {"rows": DB.rows, "requests": DB.requests})
        self._send(200, {"ok": True})


def serve(port=54321):
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    print(f"Fake-Supabase auf http://127.0.0.1:{port}")
    server.serve_forever()


if __name__ == "__main__":
    serve(int(sys.argv[1]) if len(sys.argv) > 1 else 54321)
