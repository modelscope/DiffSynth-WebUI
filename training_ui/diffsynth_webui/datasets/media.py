"""Cached dataset thumbnails and video segment extraction."""

import hashlib
import shutil
import subprocess
import tempfile
from pathlib import Path

from PIL import Image, ImageOps

from ..core import config
from . import storage as ds


def thumbnail(name, file, width, height):
    path = ds.image_path(name, file)
    cache = ds.thumbnail_cache(name)

    stat = path.stat()
    key = hashlib.sha256(f"{file}:{stat.st_mtime_ns}:{stat.st_size}:{width}:{height}".encode()).hexdigest()
    cache.mkdir(parents=True, exist_ok=True)
    target = cache / (key + ".jpg")
    if not target.exists():
        with Image.open(path) as im:
            if width and height:
                ratio = min(1, 768 / max(width, height))
                im = ImageOps.fit(im, (max(1, int(width * ratio)), max(1, int(height * ratio))))
            else:
                im.thumbnail((420, 320))
            with tempfile.TemporaryDirectory(dir=cache) as tmp:
                jpg = Path(tmp) / target.name
                im.convert("RGB").save(jpg, quality=86)
                jpg.replace(target)
    return target


def transform(name, file, action, start, duration):
    path = ds.resolve_media_path(name, file)
    if config.media_type(path) != "video" or not shutil.which("ffmpeg"):
        raise ValueError("A video and FFmpeg are required")

    formats = {
        "frame": (
            "image/png",
            ["-frames:v", "1", "-vf", "scale='min(960,iw)':-2", "-f", "image2pipe", "-vcodec", "png"],
        ),
        "audio": ("audio/wav", ["-vn", "-t", str(duration), "-f", "wav"]),
        "clip": (
            "video/mp4",
            [
                "-t",
                str(duration),
                "-c:v",
                "libx264",
                "-preset",
                "veryfast",
                "-c:a",
                "aac",
                "-movflags",
                "frag_keyframe+empty_moov",
                "-f",
                "mp4",
            ],
        ),
    }
    if action not in formats:
        raise ValueError("Unknown media operation")
    mime, args = formats[action]

    try:
        result = subprocess.check_output(
            [
                "ffmpeg",
                "-nostdin",
                "-v",
                "error",
                "-protocol_whitelist",
                "file,pipe",
                "-ss",
                str(start),
                "-i",
                str(path),
                *args,
                "pipe:1",
            ],
            timeout=120,
            stderr=subprocess.DEVNULL,
        )
    except subprocess.SubprocessError as exc:
        raise ValueError("Cannot process this segment. Check the time range and available tracks.") from exc
    if not result:
        raise ValueError("No frames at this time")
    return result, mime
