"""Bereitet die Charakter-Animationen für die Website auf.

    python3 tools/build_fighters.py            # alle Spieler (nur geänderte)
    python3 tools/build_fighters.py jonas manu # nur diese
    python3 tools/build_fighters.py --force    # alles neu

Rohmaterial (wird nicht veröffentlicht):
    fighters-src/<spieler>/original.gif   (oder .webp, .mp4, .webm, .mov, .png, .jpg)
    fighters-src/<spieler>/settings.json  (optional, Porträt-Ausschnitt, siehe unten)

Ergebnis (für die Website):
    web/fighters/<spieler>/intro.mp4      Animation für die Charakter-Vorstellung in der PREVIEW
                                          (bei Standbildern: intro.jpg)
    web/fighters/<spieler>/avatar.jpg     quadratisches Porträt (VS-Bild, Punktestand)

Der Ordnername ist der Spielername (Gross-/Kleinschreibung egal, "oe" passt auch zu "ö").

settings.json – alles optional:
    {"frame": 0, "focus": [0.5, 0.25], "zoom": 2.2}
    frame = welches Bild der Animation fürs Porträt (0 = erstes, -1 = letztes)
    focus = Kopfposition X,Y im Bild (0..1 von links/oben)
    zoom  = wie eng das Porträt zugeschnitten wird (1 = ganze Bildhöhe)

Braucht Pillow (pip install pillow) und für Animationen ffmpeg (https://ffmpeg.org).
"""

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

try:
    from PIL import Image, ImageOps
except ImportError:
    sys.exit("Bitte zuerst Pillow installieren:  pip install pillow")

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "fighters-src"
OUT = ROOT / "web" / "fighters"
# Reihenfolge = Vorrang: ein nachgebessertes Video schlägt das alte GIF
SOURCE_NAMES = ["original.mp4", "original.webm", "original.mov", "original.webp", "original.gif",
                "original.png", "original.jpg", "original.jpeg"]
VIDEO_TYPES = {".mp4", ".webm", ".mov"}
UPSCALE_TO = 720   # kleine GIFs (~360 px) für grosse Bildschirme sauber hochrechnen
AVATAR_EDGE = 256
DEFAULTS = {"frame": 0, "focus": [0.5, 0.3], "zoom": 2.0}


def find_source(folder: Path) -> Path | None:
    for name in SOURCE_NAMES:
        if (folder / name).exists():
            return folder / name
    others = sorted(p for p in folder.iterdir() if p.suffix.lower() in {Path(n).suffix for n in SOURCE_NAMES})
    return others[0] if others else None


def is_animated(src: Path) -> bool:
    if src.suffix.lower() in VIDEO_TYPES:
        return True
    return getattr(Image.open(src), "n_frames", 1) > 1


def frames_of(src: Path) -> list[Image.Image]:
    """Alle Einzelbilder (für Videos über ffmpeg)."""
    if src.suffix.lower() in VIDEO_TYPES:
        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(src), f"{tmp}/%04d.png"], check=True)
            return [Image.open(p).convert("RGB") for p in sorted(Path(tmp).glob("*.png"))]
    im = Image.open(src)
    out = []
    for i in range(getattr(im, "n_frames", 1)):
        im.seek(i)
        out.append(ImageOps.exif_transpose(im.convert("RGB")) if i == 0 else im.convert("RGB"))
    return out


def make_intro(src: Path, dest_dir: Path) -> Path:
    if not is_animated(src):
        im = ImageOps.exif_transpose(Image.open(src)).convert("RGB")
        im.thumbnail((1280, 1280), Image.LANCZOS)
        dest = dest_dir / "intro.jpg"
        im.save(dest, quality=88, optimize=True)
        return dest
    if not shutil.which("ffmpeg"):
        sys.exit("Für Animationen wird ffmpeg gebraucht: https://ffmpeg.org")
    dest = dest_dir / "intro.mp4"
    # Kurze Seite auf UPSCALE_TO hochrechnen (nur vergrössern), gerade Masse für H.264
    vf = (f"scale='if(lt(iw,ih),max(iw,{UPSCALE_TO}),-2)':'if(lt(iw,ih),-2,max(ih,{UPSCALE_TO}))':flags=lanczos,"
          "scale=trunc(iw/2)*2:trunc(ih/2)*2,fps=25")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(src), "-an", "-vf", vf,
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "24", "-preset", "slow",
                    "-movflags", "+faststart", str(dest)], check=True)
    return dest


def make_avatar(src: Path, dest_dir: Path, settings: dict) -> Path:
    frames = frames_of(src)
    im = frames[settings["frame"] % len(frames)]
    fx, fy = settings["focus"]
    side = int(min(im.size) / max(float(settings["zoom"]), 1.0))
    left = int(min(max(fx * im.width - side / 2, 0), im.width - side))
    top = int(min(max(fy * im.height - side / 2, 0), im.height - side))
    crop = im.crop((left, top, left + side, top + side)).resize((AVATAR_EDGE, AVATAR_EDGE), Image.LANCZOS)
    dest = dest_dir / "avatar.jpg"
    crop.save(dest, quality=90, optimize=True)
    return dest


def build(folder: Path, force: bool) -> None:
    src = find_source(folder)
    if src is None:
        print(f"  {folder.name}: keine Quelldatei gefunden – übersprungen")
        return
    settings_file = folder / "settings.json"
    settings = dict(DEFAULTS)
    if settings_file.exists():
        settings.update(json.loads(settings_file.read_text(encoding="utf-8")))
    dest_dir = OUT / folder.name
    newest_input = max(p.stat().st_mtime for p in (src, settings_file, Path(__file__)) if p.exists())
    existing = list(dest_dir.glob("*")) if dest_dir.exists() else []
    if not force and existing and min(p.stat().st_mtime for p in existing) >= newest_input:
        print(f"  {folder.name}: aktuell")
        return
    if dest_dir.exists():
        shutil.rmtree(dest_dir)
    dest_dir.mkdir(parents=True)
    intro = make_intro(src, dest_dir)
    avatar = make_avatar(src, dest_dir, settings)
    size = sum(p.stat().st_size for p in (intro, avatar)) // 1024
    print(f"  {folder.name}: {intro.name} + {avatar.name} ({size} KB)")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("players", nargs="*", help="nur diese Spieler-Ordner (Standard: alle)")
    parser.add_argument("--force", action="store_true", help="auch unveränderte neu erzeugen")
    args = parser.parse_args()
    folders = sorted(p for p in SRC.iterdir() if p.is_dir()) if SRC.exists() else []
    if args.players:
        wanted = {p.lower() for p in args.players}
        folders = [f for f in folders if f.name.lower() in wanted]
    print(f"Fighter aufbereiten ({len(folders)} Ordner):")
    for folder in folders:
        build(folder, args.force)
    # Ausgabe-Ordner ohne Quelle entfernen (Spieler gelöscht oder umbenannt)
    if not args.players and OUT.exists():
        names = {f.name for f in folders}
        for stale in OUT.iterdir():
            if stale.is_dir() and stale.name not in names:
                shutil.rmtree(stale)
                print(f"  {stale.name}: entfernt (kein Rohmaterial mehr)")


if __name__ == "__main__":
    main()
