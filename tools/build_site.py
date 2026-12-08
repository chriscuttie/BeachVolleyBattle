"""Baut die Webseite für GitHub Pages nach _site/ (Webdateien + Python-Paket).

Zusätzlich entstehen avatars/index.json (alle Bilder aus web/avatars/) und
fighters/index.json (pro Spieler-Ordner in web/fighters/ dessen Dateien), weil eine
statische Webseite keine Ordner auflisten kann. Die Fighter-Ordner erzeugt
tools/build_fighters.py aus fighters-src/.
"""

import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "_site"
AVATAR_TYPES = {".jpg", ".jpeg", ".png", ".webp", ".gif"}
MEDIA_TYPES = AVATAR_TYPES | {".mp4", ".webm"}

shutil.rmtree(OUT, ignore_errors=True)
shutil.copytree(ROOT / "web", OUT)
pkg = OUT / "beachturnier"
pkg.mkdir()
files = sorted(p.name for p in (ROOT / "beachturnier").glob("*.py") if p.name != "__main__.py")
for name in files:
    shutil.copy(ROOT / "beachturnier" / name, pkg / name)
(pkg / "files.json").write_text(json.dumps(files))

avatars = OUT / "avatars"
avatars.mkdir(exist_ok=True)
avatar_files = sorted(p.name for p in avatars.iterdir() if p.suffix.lower() in AVATAR_TYPES)
(avatars / "index.json").write_text(json.dumps(avatar_files, ensure_ascii=False))

# {"jonas": ["avatar.jpg", "intro.mp4"], ...}
fighters = OUT / "fighters"
fighters.mkdir(exist_ok=True)
fighter_index = {
    d.name: sorted(p.name for p in d.iterdir() if p.suffix.lower() in MEDIA_TYPES)
    for d in sorted(fighters.iterdir()) if d.is_dir()
}
(fighters / "index.json").write_text(json.dumps(fighter_index, ensure_ascii=False))

(OUT / ".nojekyll").write_text("")
print(f"Webseite gebaut: {OUT} ({len(files)} Python-Dateien, {len(avatar_files)} Avatare, {len(fighter_index)} Fighter)")
