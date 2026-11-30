"""Baut die Webseite für GitHub Pages nach _site/ (Webdateien + Python-Paket).

Zusätzlich entstehen avatars/index.json und fighters/index.json mit allen Bildern
aus web/avatars/ bzw. web/fighters/, weil eine statische Webseite keine Ordner
auflisten kann.
"""

import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "_site"
AVATAR_TYPES = {".jpg", ".jpeg", ".png", ".webp", ".gif"}
FIGHTER_TYPES = AVATAR_TYPES | {".mp4", ".webm"}  # Fighter dürfen auch Videos sein

shutil.rmtree(OUT, ignore_errors=True)
shutil.copytree(ROOT / "web", OUT)
pkg = OUT / "beachturnier"
pkg.mkdir()
files = sorted(p.name for p in (ROOT / "beachturnier").glob("*.py") if p.name != "__main__.py")
for name in files:
    shutil.copy(ROOT / "beachturnier" / name, pkg / name)
(pkg / "files.json").write_text(json.dumps(files))

counts = {}
for folder in ("avatars", "fighters"):
    target = OUT / folder
    target.mkdir(exist_ok=True)
    images = sorted(p.name for p in target.iterdir() if p.suffix.lower() in (FIGHTER_TYPES if folder == "fighters" else AVATAR_TYPES))
    (target / "index.json").write_text(json.dumps(images, ensure_ascii=False))
    counts[folder] = len(images)

(OUT / ".nojekyll").write_text("")
print(f"Webseite gebaut: {OUT} ({len(files)} Python-Dateien, {counts['avatars']} Avatare, {counts['fighters']} Fighter)")
