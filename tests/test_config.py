"""Sicherheits-Check: Im öffentlichen Code dürfen keine geheimen Supabase-Schlüssel stehen."""

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class PublicConfigTest(unittest.TestCase):
    def test_no_secret_keys_in_web(self):
        for path in (ROOT / "web").rglob("*"):
            if path.suffix not in {".js", ".html", ".py", ".json"}:
                continue
            text = path.read_text(encoding="utf-8", errors="ignore")
            self.assertNotIn("sb_secret_", text, path)
            # alte JWT-Schlüssel: service_role darf nie im Browser-Code stehen
            for token in re.findall(r"eyJ[\w-]+\.([\w-]+)\.[\w-]+", text):
                self.assertNotIn("c2VydmljZV9yb2xl", token, f"service_role-Schlüssel in {path}")

    def test_config_uses_publishable_key(self):
        text = (ROOT / "web" / "config.js").read_text(encoding="utf-8")
        key = re.search(r'supabaseKey:\s*"([^"]*)"', text).group(1)
        self.assertTrue(key == "" or key.startswith("sb_publishable_") or key.startswith("eyJ"), key)


if __name__ == "__main__":
    unittest.main()
