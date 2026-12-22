"""FFmpeg / ffprobe helpers for GhostEraser."""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def ffmpeg_bin() -> str:
    return shutil.which("ffmpeg") or "ffmpeg"


def ffprobe_bin() -> str:
    return shutil.which("ffprobe") or "ffprobe"


def has_ffmpeg() -> bool:
    return bool(shutil.which("ffmpeg")) and bool(shutil.which("ffprobe"))


def ffmpeg_version() -> str:
    exe = shutil.which("ffmpeg")
    if not exe:
        return ""
    try:
        p = subprocess.run([exe, "-version"], capture_output=True, text=True, timeout=5, creationflags=NO_WINDOW)
        first = (p.stdout or "").splitlines()[0] if p.stdout else ""
        return first.split("Copyright")[0].strip()
    except Exception:
        return ""


def run(cmd: list[str], cwd: str | Path | None = None, timeout: int = 3600) -> str:
    try:
        p = subprocess.run(
            cmd,
            cwd=str(cwd) if cwd else None,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=NO_WINDOW,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        raise RuntimeError(f"{Path(str(cmd[0])).name} timed out.")
    if p.returncode != 0:
        raise RuntimeError(f"{Path(str(cmd[0])).name} failed: {p.stderr[-1200:]}")
    return p.stdout


def probe(path: Path | str) -> dict:
    """Return video metadata. Silent videos are allowed for text removal."""
    p = Path(path)
    out = run([ffprobe_bin(), "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(p)], timeout=60)
    data = json.loads(out)
    streams = data.get("streams") or []
    v = next((s for s in streams if s.get("codec_type") == "video"), None)
    if not v:
        raise RuntimeError("This file has no video track.")
    has_audio = any(s.get("codec_type") == "audio" for s in streams)
    w, h = int(v.get("width") or 0), int(v.get("height") or 0)
    if w * h > 3840 * 2160 or w < 16 or h < 16:
        raise RuntimeError("Unsupported video resolution (max 4K).")
    rot = "0"
    for sd in (v.get("side_data_list") or []):
        if "rotation" in sd:
            rot = str(sd["rotation"])
            break
    if rot.lstrip("-") in ("90", "270"):
        w, h = h, w
    fps = 30.0
    rfr = str(v.get("avg_frame_rate") or v.get("r_frame_rate") or "30/1")
    if "/" in rfr:
        try:
            num, den = rfr.split("/", 1)
            if float(den) > 0:
                fps = round(float(num) / float(den), 3)
        except Exception:
            fps = 30.0
    else:
        try:
            fps = round(float(rfr), 3)
        except Exception:
            fps = 30.0
    dur = float((data.get("format") or {}).get("duration") or v.get("duration") or 0.0)
    return {
        "width": w,
        "height": h,
        "duration": dur,
        "fps": fps,
        "has_audio": has_audio,
    }


def make_thumb(video_path: Path | str, out_jpg: Path | str, width: int = 480) -> bool:
    """Extract a thumbnail JPEG from a video file."""
    v = Path(video_path)
    out = Path(out_jpg)
    out.parent.mkdir(parents=True, exist_ok=True)
    try:
        dur = 0.0
        try:
            dur = float(probe(v).get("duration") or 0.0)
        except Exception:
            dur = 0.0
        seek = f"{min(2.5, max(0.0, dur * 0.25)):.2f}"
        run(
            [
                ffmpeg_bin(),
                "-y",
                "-loglevel",
                "error",
                "-ss",
                seek,
                "-i",
                str(v),
                "-frames:v",
                "1",
                "-vf",
                f"scale={int(width)}:-2",
                "-q:v",
                "4",
                str(out),
            ],
            timeout=30,
        )
        return out.is_file()
    except Exception:
        return False
