"""Bereitet ein Charakterbild für die PREVIEW vor.

    python3 tools/prepare_fighter.py BILD "Spielername" [--focus X,Y] [--zoom Z]

- legt das Bild in passender Grösse als web/fighters/<Spielername>.jpg ab
  (Charakter-Vorstellung in der PREVIEW),
- schneidet daraus ein quadratisches Porträt web/avatars/<Spielername>.jpg zu
  (Avatar in VS-Bildern, Punktestand usw.).

--focus X,Y gibt an, wo der Kopf der Figur im Bild ist (0..1 von links/oben),
z.B. --focus 0.15,0.35 für eine Figur am linken Rand. Standard: 0.5,0.35.
--zoom Z schneidet das Porträt enger zu (z.B. 2 = halbe Bildbreite). Standard: 1.

Braucht Pillow:  pip install pillow
"""

import argparse
import sys
from pathlib import Path

try:
    from PIL import Image, ImageOps
except ImportError:
    sys.exit("Bitte zuerst Pillow installieren:  pip install pillow")

ROOT = Path(__file__).resolve().parent.parent
MAX_EDGE = 960     # Fighter-Bild: längste Seite höchstens so gross
AVATAR_EDGE = 256  # Porträt: quadratisch
FORBIDDEN = set('/\\:*?"<>|')


def focus_arg(text: str) -> tuple[float, float]:
    try:
        x, y = (float(v) for v in text.split(","))
    except ValueError:
        raise argparse.ArgumentTypeError("Format: X,Y – z.B. 0.5,0.35") from None
    if not (0 <= x <= 1 and 0 <= y <= 1):
        raise argparse.ArgumentTypeError("X und Y müssen zwischen 0 und 1 liegen")
    return x, y


def square_crop(im: Image.Image, focus: tuple[float, float], zoom: float = 1.0) -> Image.Image:
    """Quadrat (grösstmöglich geteilt durch zoom), möglichst um den Fokuspunkt zentriert."""
    side = int(min(im.size) / max(zoom, 1.0))
    cx, cy = focus[0] * im.width, focus[1] * im.height
    left = int(min(max(cx - side / 2, 0), im.width - side))
    top = int(min(max(cy - side / 2, 0), im.height - side))
    return im.crop((left, top, left + side, top + side))


def prepare(src: Path, name: str, focus: tuple[float, float], zoom: float = 1.0) -> tuple[Path, Path]:
    name = " ".join(name.split())
    if not name or FORBIDDEN & set(name):
        raise SystemExit(f"Ungültiger Spielername: {name!r}")
    im = ImageOps.exif_transpose(Image.open(src)).convert("RGB")

    fighter = im.copy()
    fighter.thumbnail((MAX_EDGE, MAX_EDGE), Image.LANCZOS)  # nur verkleinern, nie vergrössern
    fighter_path = ROOT / "web" / "fighters" / f"{name}.jpg"
    fighter_path.parent.mkdir(parents=True, exist_ok=True)
    fighter.save(fighter_path, quality=88, optimize=True)

    avatar = square_crop(im, focus, zoom)
    avatar = avatar.resize((AVATAR_EDGE, AVATAR_EDGE), Image.LANCZOS) if avatar.width > AVATAR_EDGE else avatar
    avatar_path = ROOT / "web" / "avatars" / f"{name}.jpg"
    for old in avatar_path.parent.glob(f"{name}.*"):  # alte Version mit anderer Endung entfernen
        if old.suffix.lower() in {".png", ".webp", ".gif", ".jpeg"}:
            old.unlink()
    avatar.save(avatar_path, quality=90, optimize=True)
    return fighter_path, avatar_path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("image", type=Path, help="Ausgangsbild (jpg, png, webp …)")
    parser.add_argument("name", help="Spielername genau wie im Turnier")
    parser.add_argument("--focus", type=focus_arg, default=(0.5, 0.35), help="Kopfposition X,Y (0..1)")
    parser.add_argument("--zoom", type=float, default=1.0, help="Porträt enger zuschneiden (>= 1)")
    args = parser.parse_args()
    for path in prepare(args.image, args.name, args.focus, args.zoom):
        print("geschrieben:", path.relative_to(ROOT))


if __name__ == "__main__":
    main()
