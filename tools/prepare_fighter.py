"""Bereitet ein Charakterbild für die PREVIEW vor.

    python3 tools/prepare_fighter.py BILD "Spielername" [--focus X,Y] [--zoom Z]

- legt das Bild in passender Grösse in web/fighters/ ab (Charakter-Vorstellung in der PREVIEW):
    * Standbild (jpg, png …)            -> <Spielername>.jpg
    * animiertes GIF / WebP, Video      -> <Spielername>.mp4 (mit ffmpeg, klein und flüssig)
                                           bzw. <Spielername>.webp (animiert, falls kein ffmpeg da ist)
- schneidet aus dem (ersten) Bild ein quadratisches Porträt web/avatars/<Spielername>.jpg zu
  (Avatar in VS-Bildern, Punktestand usw.).

--focus X,Y gibt an, wo der Kopf der Figur im Bild ist (0..1 von links/oben),
z.B. --focus 0.15,0.35 für eine Figur am linken Rand. Standard: 0.5,0.35.
--zoom Z schneidet das Porträt enger zu (z.B. 2 = halbe Bildbreite). Standard: 1.

Braucht Pillow:  pip install pillow      (für Videos als Eingabe zusätzlich ffmpeg)
"""

import argparse
import shutil
import subprocess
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
VIDEO_TYPES = {".mp4", ".webm", ".mov", ".m4v"}
FIGHTER_TYPES = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".mp4", ".webm"}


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


def _remove_others(folder: Path, name: str, keep: Path) -> None:
    """Alte Versionen mit anderer Endung entfernen (sonst gäbe es zwei Bilder für einen Spieler)."""
    for old in folder.glob(f"{name}.*"):
        if old != keep and old.suffix.lower() in FIGHTER_TYPES | {".jpeg"}:
            old.unlink()


def _ffmpeg_to_mp4(src: Path, dest: Path) -> None:
    scale = f"scale='min({MAX_EDGE},iw)':-2:flags=lanczos,scale=trunc(iw/2)*2:trunc(ih/2)*2"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(src), "-an", "-vf", scale,
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "23", "-preset", "slow",
                    "-movflags", "+faststart", str(dest)], check=True)


def _first_frame(src: Path) -> Image.Image:
    if src.suffix.lower() in VIDEO_TYPES:
        if not shutil.which("ffmpeg"):
            raise SystemExit("Für Videos wird ffmpeg gebraucht (https://ffmpeg.org).")
        png = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(src), "-frames:v", "1",
                              "-f", "image2pipe", "-vcodec", "png", "-"], check=True, capture_output=True).stdout
        from io import BytesIO
        return Image.open(BytesIO(png)).convert("RGB")
    return ImageOps.exif_transpose(Image.open(src)).convert("RGB")


def _animated_webp(src: Path, dest: Path) -> None:
    im = Image.open(src)
    frames, durations = [], []
    for i in range(im.n_frames):
        im.seek(i)
        frame = im.convert("RGBA")
        frame.thumbnail((MAX_EDGE, MAX_EDGE), Image.LANCZOS)
        frames.append(frame)
        durations.append(im.info.get("duration", 80) or 80)
    frames[0].save(dest, save_all=True, append_images=frames[1:], duration=durations, loop=0, quality=80)


def prepare(src: Path, name: str, focus: tuple[float, float], zoom: float = 1.0) -> tuple[Path, Path]:
    name = " ".join(name.split())
    if not name or FORBIDDEN & set(name):
        raise SystemExit(f"Ungültiger Spielername: {name!r}")
    folder = ROOT / "web" / "fighters"
    folder.mkdir(parents=True, exist_ok=True)
    im = _first_frame(src)

    is_video = src.suffix.lower() in VIDEO_TYPES
    animated = is_video or getattr(Image.open(src), "n_frames", 1) > 1
    if animated and shutil.which("ffmpeg"):
        fighter_path = folder / f"{name}.mp4"
        _ffmpeg_to_mp4(src, fighter_path)
    elif animated:
        fighter_path = folder / f"{name}.webp"
        _animated_webp(src, fighter_path)
    else:
        fighter = im.copy()
        fighter.thumbnail((MAX_EDGE, MAX_EDGE), Image.LANCZOS)  # nur verkleinern, nie vergrössern
        fighter_path = folder / f"{name}.jpg"
        fighter.save(fighter_path, quality=88, optimize=True)
    _remove_others(folder, name, fighter_path)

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
    parser.add_argument("image", type=Path, help="Ausgangsbild oder -animation (jpg, png, gif, webp, mp4 …)")
    parser.add_argument("name", help="Spielername genau wie im Turnier")
    parser.add_argument("--focus", type=focus_arg, default=(0.5, 0.35), help="Kopfposition X,Y (0..1)")
    parser.add_argument("--zoom", type=float, default=1.0, help="Porträt enger zuschneiden (>= 1)")
    args = parser.parse_args()
    for path in prepare(args.image, args.name, args.focus, args.zoom):
        print("geschrieben:", path.relative_to(ROOT))


if __name__ == "__main__":
    main()
