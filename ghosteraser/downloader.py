"""Multi-platform video downloader with per-platform cookie, browser session, and API support.

Supports YouTube, Instagram, TikTok, RedNote (Xiaohongshu), Douyin, Kuaishou, and Bilibili.
Extracts real URLs from Chinese share captions automatically and integrates 1-click import
into GhostEraser's text removal editor.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from . import config, ctx, media, textremove

PLATFORMS: list[dict[str, Any]] = [
    {
        "id": "youtube",
        "name": "YouTube",
        "short": "YT",
        "domains": ["youtube.com", "youtu.be", "music.youtube.com"],
        "hint": "Works without cookies for most public videos. Add cookies if YouTube asks to confirm you are not a bot.",
        "cookie_help": "Export Netscape cookies.txt while signed into youtube.com, or pick a local browser session.",
        "example": "https://www.youtube.com/watch?v=...",
    },
    {
        "id": "instagram",
        "name": "Instagram",
        "short": "IG",
        "domains": ["instagram.com", "instagr.am", "ddinstagram.com"],
        "hint": "Reels and public posts work best with a browser session or cookies.txt.",
        "cookie_help": "Sign into instagram.com in your browser and select Browser Session or export cookies.txt.",
        "example": "https://www.instagram.com/reel/...",
    },
    {
        "id": "tiktok",
        "name": "TikTok",
        "short": "TT",
        "domains": ["tiktok.com", "vt.tiktok.com", "vm.tiktok.com"],
        "hint": "Most public TikTok videos download directly with Auto mode.",
        "cookie_help": "Optional. Add cookies.txt only if a video is age-restricted or region-gated.",
        "example": "https://www.tiktok.com/@user/video/...",
    },
    {
        "id": "rednote",
        "name": "RedNote",
        "subtitle": "Xiaohongshu",
        "short": "XHS",
        "domains": ["xiaohongshu.com", "xhslink.com", "rednote.com"],
        "hint": "Paste the full Chinese share text or xhslink.com link. Cookies or an Extractor API are usually needed for HD.",
        "cookie_help": "Export cookies from xiaohongshu.com in Netscape format, or connect a browser session signed into RedNote.",
        "example": "http://xhslink.com/a/...",
    },
    {
        "id": "douyin",
        "name": "Douyin",
        "subtitle": "Chinese TikTok",
        "short": "DY",
        "domains": ["douyin.com", "v.douyin.com", "iesdouyin.com"],
        "hint": "Paste the full Douyin share caption. Cookies.txt from douyin.com avoids fresh-cookie challenges.",
        "cookie_help": "Open douyin.com in Chrome/Edge, log in via QR or SMS, then export Netscape cookies.txt.",
        "example": "https://v.douyin.com/...",
    },
    {
        "id": "kuaishou",
        "name": "Kuaishou",
        "subtitle": "Kwai CN",
        "short": "KS",
        "domains": ["kuaishou.com", "v.kuaishou.com", "chenzhongtech.com", "kwai.com"],
        "hint": "Paste any v.kuaishou.com link or full share message. Auto mode works on some public clips.",
        "cookie_help": "Export cookies from kuaishou.com if downloads return a login wall.",
        "example": "https://v.kuaishou.com/...",
    },
    {
        "id": "bilibili",
        "name": "Bilibili",
        "short": "BILI",
        "domains": ["bilibili.com", "b23.tv", "bilibili.tv"],
        "hint": "Public 720p works in Auto mode. Add cookies for 1080p/4K streams.",
        "cookie_help": "Export cookies from bilibili.com to unlock 1080p and higher bitrates.",
        "example": "https://b23.tv/...",
    },
]

PLATFORM_MAP = {p["id"]: p for p in PLATFORMS}
VALID_MODES = ("auto", "browser", "cookies", "api")
VALID_BROWSERS = ("edge", "firefox", "chrome", "brave")
VALID_QUALITIES = ("best", "1080p", "720p", "audio")

_lock = threading.Lock()
_active_procs: dict[str, subprocess.Popen] = {}
_cancel_flags: set[str] = set()
_INDEX_FILE = config.DOWNLOADS_DIR / "index.json"

_URL_RE = re.compile(r"https?://[^\s<>\"'\]\)\u3002\uff0c\uff1b\uff01\uff1f\u3001]+", re.I)


def extract_url(raw_text: str) -> str:
    """Pull the first clean HTTP(S) URL out of plain links or Chinese app share text."""
    text = (raw_text or "").strip()
    if not text:
        return ""
    m = _URL_RE.search(text)
    if not m:
        # Handle bare short domains like "v.douyin.com/abc" without scheme
        bare = re.search(
            r"\b((?:v\.douyin|xhslink|v\.kuaishou|b23|vt\.tiktok|vm\.tiktok|youtu)\.[a-z]{2,4}/[^\s<>\"']+)",
            text,
            re.I,
        )
        if bare:
            return "https://" + bare.group(1).rstrip(".,;!?'\")")
        return ""
    url = m.group(0).rstrip(".,;!?'\")")
    return url


def detect_platform(url: str) -> str:
    """Map a URL to one of the 7 supported platform IDs, or 'other'."""
    if not url:
        return ""
    try:
        host = (urlparse(url).hostname or "").lower()
    except Exception:
        return "other"
    for p in PLATFORMS:
        for d in p["domains"]:
            if host == d or host.endswith("." + d):
                return p["id"]
    return "other"


def parse_input(raw_text: str) -> dict[str, Any]:
    url = extract_url(raw_text)
    pid = detect_platform(url) if url else ""
    pinfo = PLATFORM_MAP.get(pid)
    return {
        "url": url,
        "platform": pid,
        "platform_name": pinfo["name"] if pinfo else ("Web link" if url else ""),
        "valid": bool(url),
    }


# ------------------------------------------------------------------ settings storage
def _default_platform_cfg() -> dict[str, Any]:
    return {
        "mode": "auto",
        "browser": "edge",
        "api_url": "",
        "api_key": "",
        "proxy_url": "",
        "updated_at": 0,
    }


def _read_raw_settings() -> dict[str, dict[str, Any]]:
    data: dict[str, dict[str, Any]] = {}
    if config.DOWNLOADER_SETTINGS_FILE.is_file():
        try:
            loaded = json.loads(config.DOWNLOADER_SETTINGS_FILE.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                data = loaded
        except Exception:
            data = {}
    out: dict[str, dict[str, Any]] = {}
    for p in PLATFORMS:
        pid = p["id"]
        row = _default_platform_cfg()
        if isinstance(data.get(pid), dict):
            row.update({k: v for k, v in data[pid].items() if k in row})
        if row["mode"] not in VALID_MODES:
            row["mode"] = "auto"
        if row["browser"] not in VALID_BROWSERS:
            row["browser"] = "edge"
        out[pid] = row
    return out


def _write_raw_settings(data: dict[str, dict[str, Any]]):
    config.DOWNLOADER_SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = config.DOWNLOADER_SETTINGS_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    tmp.replace(config.DOWNLOADER_SETTINGS_FILE)


def _cookie_path(pid: str) -> Path:
    return config.COOKIES_DIR / f"{pid}.txt"


def _cookie_info(pid: str) -> dict[str, Any]:
    cp = _cookie_path(pid)
    if not cp.is_file():
        return {"has_cookies": False, "cookie_lines": 0, "cookie_bytes": 0, "cookie_updated_at": 0}
    try:
        raw = cp.read_text(encoding="utf-8", errors="ignore")
        lines = [ln for ln in raw.splitlines() if ln.strip() and not ln.strip().startswith("#")]
        st = cp.stat()
        return {
            "has_cookies": len(lines) > 0,
            "cookie_lines": len(lines),
            "cookie_bytes": int(st.st_size),
            "cookie_updated_at": int(st.st_mtime),
        }
    except Exception:
        return {"has_cookies": False, "cookie_lines": 0, "cookie_bytes": 0, "cookie_updated_at": 0}


def _mask_key(key: str) -> str:
    k = (key or "").strip()
    if not k:
        return ""
    if len(k) <= 4:
        return "****"
    return "****" + k[-4:]


def get_settings() -> list[dict[str, Any]]:
    raw = _read_raw_settings()
    items = []
    for p in PLATFORMS:
        pid = p["id"]
        cfg = raw[pid]
        cinfo = _cookie_info(pid)
        configured = False
        if cfg["mode"] == "cookies" and cinfo["has_cookies"]:
            configured = True
        elif cfg["mode"] == "browser":
            configured = True
        elif cfg["mode"] == "api" and bool((cfg.get("api_url") or "").strip()):
            configured = True
        items.append(
            {
                **p,
                "mode": cfg["mode"],
                "browser": cfg["browser"],
                "api_url": cfg.get("api_url") or "",
                "api_key_set": bool((cfg.get("api_key") or "").strip()),
                "api_key_masked": _mask_key(cfg.get("api_key") or ""),
                "proxy_url": cfg.get("proxy_url") or "",
                "updated_at": int(cfg.get("updated_at") or 0),
                "configured": configured,
                **cinfo,
            }
        )
    return items


def update_platform(pid: str, payload: dict[str, Any]) -> dict[str, Any]:
    if pid not in PLATFORM_MAP:
        raise ValueError(f"Unknown platform: {pid}")
    with _lock:
        raw = _read_raw_settings()
        row = raw[pid]
        if "mode" in payload:
            m = str(payload["mode"] or "auto").strip().lower()
            if m not in VALID_MODES:
                raise ValueError("Invalid mode.")
            row["mode"] = m
        if "browser" in payload:
            b = str(payload["browser"] or "edge").strip().lower()
            if b not in VALID_BROWSERS:
                raise ValueError("Invalid browser.")
            row["browser"] = b
        if "api_url" in payload:
            u = str(payload["api_url"] or "").strip()
            if u and not u.lower().startswith(("http://", "https://")):
                raise ValueError("API URL must start with http:// or https://")
            row["api_url"] = u
        if "proxy_url" in payload:
            pu = str(payload["proxy_url"] or "").strip()
            if pu and not pu.lower().startswith(("http://", "https://", "socks5://", "socks5h://")):
                raise ValueError("Proxy URL must start with http://, https://, socks5://, or socks5h://")
            row["proxy_url"] = pu
        if "api_key" in payload:
            k = str(payload["api_key"] or "")
            # Empty string clears the key only when explicit clear_api_key flag is set or non-masked value sent
            if payload.get("clear_api_key"):
                row["api_key"] = ""
            elif k and not k.startswith("****"):
                row["api_key"] = k.strip()
        elif payload.get("clear_api_key"):
            row["api_key"] = ""
        row["updated_at"] = int(time.time())
        raw[pid] = row
        _write_raw_settings(raw)
    ctx.bump()
    return next(x for x in get_settings() if x["id"] == pid)


def save_cookies(pid: str, content: str) -> dict[str, Any]:
    if pid not in PLATFORM_MAP:
        raise ValueError(f"Unknown platform: {pid}")
    text = (content or "").replace("\r\n", "\n").strip()
    if not text:
        raise ValueError("Cookies text is empty.")
    data_lines = [ln for ln in text.splitlines() if ln.strip() and not ln.strip().startswith("#")]
    if not data_lines:
        raise ValueError("No cookie entries found. Export Netscape cookies.txt and paste or upload it.")
    # Ensure Netscape header so yt-dlp accepts the file cleanly
    if not text.lstrip().startswith("# Netscape HTTP Cookie File"):
        text = "# Netscape HTTP Cookie File\n" + text
    cp = _cookie_path(pid)
    cp.parent.mkdir(parents=True, exist_ok=True)
    cp.write_text(text + "\n", encoding="utf-8")
    # Automatically switch this platform to cookies mode for zero-friction UX
    with _lock:
        raw = _read_raw_settings()
        raw[pid]["mode"] = "cookies"
        raw[pid]["updated_at"] = int(time.time())
        _write_raw_settings(raw)
    ctx.bump()
    return next(x for x in get_settings() if x["id"] == pid)


def clear_cookies(pid: str) -> dict[str, Any]:
    if pid not in PLATFORM_MAP:
        raise ValueError(f"Unknown platform: {pid}")
    cp = _cookie_path(pid)
    cp.unlink(missing_ok=True)
    with _lock:
        raw = _read_raw_settings()
        if raw[pid]["mode"] == "cookies":
            raw[pid]["mode"] = "auto"
        raw[pid]["updated_at"] = int(time.time())
        _write_raw_settings(raw)
    ctx.bump()
    return next(x for x in get_settings() if x["id"] == pid)


# ------------------------------------------------------------------ downloads index
def _read_index() -> list[dict[str, Any]]:
    if not _INDEX_FILE.is_file():
        return []
    try:
        items = json.loads(_INDEX_FILE.read_text(encoding="utf-8"))
        return items if isinstance(items, list) else []
    except Exception:
        return []


def _write_index(items: list[dict[str, Any]]):
    config.DOWNLOADS_DIR.mkdir(parents=True, exist_ok=True)
    tmp = _INDEX_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(items, indent=2), encoding="utf-8")
    tmp.replace(_INDEX_FILE)


def _update_item(did: str, **fields) -> dict[str, Any] | None:
    with _lock:
        items = _read_index()
        found = None
        for row in items:
            if row.get("id") == did:
                row.update(fields)
                found = dict(row)
                break
        if found is not None:
            _write_index(items)
    if found is not None:
        ctx.bump()
    return found


def list_downloads() -> list[dict[str, Any]]:
    with _lock:
        items = _read_index()
    items.sort(key=lambda x: x.get("created_at", 0), reverse=True)
    return items


def get_download(did: str) -> dict[str, Any] | None:
    with _lock:
        for row in _read_index():
            if row.get("id") == did:
                return dict(row)
    return None


def _item_dir(did: str) -> Path:
    safe = re.sub(r"[^a-zA-Z0-9_\-]", "", did)[:32]
    return config.DOWNLOADS_DIR / safe


def _format_arg(quality: str) -> list[str]:
    q = quality if quality in VALID_QUALITIES else "best"
    if q == "audio":
        return ["-f", "ba/b", "-x", "--audio-format", "mp3", "--audio-quality", "0"]
    if q == "1080p":
        return [
            "-f",
            "bv*[height<=1080][ext=mp4]+ba[ext=m4a]/bv*[height<=1080]+ba/b[height<=1080]/b",
            "--merge-output-format",
            "mp4",
        ]
    if q == "720p":
        return [
            "-f",
            "bv*[height<=720][ext=mp4]+ba[ext=m4a]/bv*[height<=720]+ba/b[height<=720]/b",
            "--merge-output-format",
            "mp4",
        ]
    return [
        "-f",
        "bv*[ext=mp4]+ba[ext=m4a]/bv*+ba/b[ext=mp4]/b",
        "--merge-output-format",
        "mp4",
    ]


def _auth_args(pid: str) -> list[str]:
    raw = _read_raw_settings()
    cfg = raw.get(pid) or _default_platform_cfg()
    mode = cfg.get("mode", "auto")
    if mode == "cookies":
        cp = _cookie_path(pid)
        if cp.is_file():
            return ["--cookies", str(cp)]
    elif mode == "browser":
        b = cfg.get("browser", "edge")
        if b in VALID_BROWSERS:
            return ["--cookies-from-browser", b]
    return []


_curl_cffi_avail: bool | None = None


def _has_curl_cffi() -> bool:
    """True if curl_cffi is installed so yt-dlp can use Chrome TLS impersonation."""
    global _curl_cffi_avail
    if _curl_cffi_avail is not None:
        return _curl_cffi_avail
    try:
        import curl_cffi  # noqa: F401
        _curl_cffi_avail = True
    except Exception:
        _curl_cffi_avail = False
    return _curl_cffi_avail


def _proxy_args(pid: str) -> list[str]:
    raw = _read_raw_settings()
    cfg = raw.get(pid) or {}
    pu = (cfg.get("proxy_url") or "").strip() or os.environ.get("GHOSTERASER_PROXY", "").strip()
    if pu:
        return ["--proxy", pu]
    return []


def _extract_media_url_from_json(body: dict[str, Any], quality: str = "best") -> tuple[str, str]:
    """Extract (media_url, title) from Generic, TikWM, Cobalt, or RapidAPI JSON responses."""
    title = str(body.get("title") or "").strip()

    # 1. Generic Extractor API: {video_url|download_url|url}
    for k in ("video_url", "download_url", "url"):
        val = body.get(k)
        if isinstance(val, str) and val.startswith(("http://", "https://")):
            return val, title

    # 2. Cobalt picker: {status: "picker", picker: [{type: "video", url: "..."}]}
    picker = body.get("picker")
    if isinstance(picker, list):
        for it in picker:
            if isinstance(it, dict) and str(it.get("url") or "").startswith(("http://", "https://")):
                if it.get("type") in ("video", None, ""):
                    return str(it["url"]), title

    # 3. TikWM: {code: 0, data: {hdplay, play, music, title}}
    data = body.get("data")
    if isinstance(data, dict):
        if not title:
            title = str(data.get("title") or "").strip()
        if quality == "audio":
            keys = ("music", "play", "hdplay")
        else:
            keys = ("hdplay", "play", "wmplay")
        for k in keys:
            val = data.get(k)
            if isinstance(val, str) and val.startswith(("http://", "https://")):
                return val, title

    # 4. RapidAPI Social Download All-In-One: {medias: [{url, quality, extension, type}]}
    medias = body.get("medias")
    if isinstance(medias, list) and medias:
        want_audio = quality == "audio"
        best_url = ""
        for m in medias:
            if not isinstance(m, dict):
                continue
            u = str(m.get("url") or "")
            if not u.startswith(("http://", "https://")):
                continue
            mtype = str(m.get("type") or "").lower()
            ext = str(m.get("extension") or "").lower()
            if want_audio and (mtype == "audio" or ext in ("mp3", "m4a", "opus")):
                return u, title
            if not want_audio and (mtype == "video" or ext == "mp4" or not best_url):
                best_url = u
                if "hd" in str(m.get("quality") or "").lower() or "1080" in str(m.get("quality") or ""):
                    return u, title
        if best_url:
            return best_url, title

    return "", title


def _download_direct_url(did: str, dl_url: str, out_dir: Path, is_audio: bool = False) -> Path:
    ext = ".mp3" if is_audio else ".mp4"
    out_file = out_dir / f"media{ext}"
    dl_req = urllib.request.Request(dl_url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(dl_req, timeout=180) as r, out_file.open("wb") as f:
        total = int(r.headers.get("Content-Length") or 0)
        got = 0
        while True:
            if did in _cancel_flags:
                raise RuntimeError("Canceled by user.")
            chunk = r.read(256 * 1024)
            if not chunk:
                break
            f.write(chunk)
            got += len(chunk)
            if total > 0:
                _update_item(did, percent=min(98, round(got * 100.0 / total, 1)))
    return out_file


def _try_tikwm_download(did: str, url: str, quality: str, out_dir: Path) -> Path | None:
    """Free zero-key TikWM API fallback for watermark-free TikTok downloads."""
    from urllib.parse import quote
    api_url = f"https://www.tikwm.com/api/?url={quote(url, safe='')}&hd=1"
    req = urllib.request.Request(api_url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=25) as resp:
        body = json.loads(resp.read().decode("utf-8", errors="ignore"))
    if not isinstance(body, dict):
        return None
    dl_url, title = _extract_media_url_from_json(body, quality=quality)
    if not dl_url:
        return None
    if title:
        _update_item(did, title=title[:140])
    return _download_direct_url(did, dl_url, out_dir, is_audio=(quality == "audio"))


def _try_free_fallback_download(did: str, url: str, pid: str, quality: str, out_dir: Path) -> Path | None:
    """Automatic zero-key free API fallback when yt-dlp fails."""
    if pid == "tiktok":
        try:
            return _try_tikwm_download(did, url, quality, out_dir)
        except Exception:
            return None
    return None


def _try_api_download(did: str, url: str, pid: str, quality: str, out_dir: Path) -> Path | None:
    raw = _read_raw_settings()
    cfg = raw.get(pid) or {}
    if cfg.get("mode") != "api" or not (cfg.get("api_url") or "").strip():
        return None
    api_url = cfg["api_url"].strip()
    api_key = (cfg.get("api_key") or "").strip()
    host = (urlparse(api_url).hostname or "").lower()

    if "tikwm.com" in host:
        res = _try_tikwm_download(did, url, quality, out_dir)
        if not res:
            raise RuntimeError("TikWM did not return a downloadable media URL.")
        return res

    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json",
        "User-Agent": "GhostEraser/0.1",
    }
    if host.endswith(".p.rapidapi.com"):
        if api_key:
            headers["x-rapidapi-key"] = api_key
        headers["x-rapidapi-host"] = host
        payload = json.dumps({"url": url}).encode("utf-8")
    elif api_key:
        headers["Authorization"] = f"Bearer {api_key}"
        payload = json.dumps({"url": url, "platform": pid, "quality": quality}).encode("utf-8")
    else:
        payload = json.dumps({"url": url, "platform": pid, "quality": quality}).encode("utf-8")

    req = urllib.request.Request(api_url, data=payload, headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=45) as resp:
        body = json.loads(resp.read().decode("utf-8", errors="ignore"))
    dl_url, title = _extract_media_url_from_json(body, quality=quality)
    if not dl_url or not str(dl_url).startswith(("http://", "https://")):
        raise RuntimeError(body.get("error") or body.get("msg") or "Extractor API did not return a media URL.")
    if title:
        _update_item(did, title=title[:140])
    return _download_direct_url(did, dl_url, out_dir, is_audio=(quality == "audio"))


def _friendly_error(stderr: str, pid: str) -> str:
    txt = (stderr or "").strip()
    low = txt.lower()
    pname = (PLATFORM_MAP.get(pid) or {}).get("name", "this platform")
    if "not a bot" in low or "sign in to confirm" in low:
        return f"{pname} requested sign-in verification. Add cookies.txt or choose Browser Session in Settings."
    if "fresh cookies" in low or "cookies" in low and ("required" in low or "login" in low):
        return f"{pname} requires fresh login cookies. Update {pname} in Settings and try again."
    if "unsupported url" in low:
        return f"yt-dlp could not parse this {pname} URL directly. Try the full link or configure cookies/API in Settings."
    if "private" in low or "login required" in low:
        return f"This {pname} video is private or requires login. Configure {pname} cookies in Settings."
    lines = [ln.strip() for ln in txt.splitlines() if ln.strip()]
    err_lines = [ln for ln in lines if ln.upper().startswith("ERROR:")]
    if err_lines:
        return err_lines[-1].replace("ERROR:", "").strip()[:260]
    return (lines[-1] if lines else "Download failed.")[:260]


def _run_download(did: str, url: str, pid: str, quality: str):
    out_dir = _item_dir(did)
    out_dir.mkdir(parents=True, exist_ok=True)
    _update_item(did, status="downloading", percent=1.0, error="")
    try:
        api_file = _try_api_download(did, url, pid, quality, out_dir)
        final_file: Path | None = api_file

        if final_file is None:
            out_tmpl = str(out_dir / "media.%(ext)s")
            cmd = [
                sys.executable,
                "-m",
                "yt_dlp",
                "--no-playlist",
                "--newline",
                "--no-warnings",
                "--no-color",
                "--socket-timeout",
                "45",
                "--retries",
                "6",
                "--fragment-retries",
                "6",
                "--print",
                "after_move:filepath",
                "--progress-template",
                "download:PROG|%(progress._percent_str)s|%(progress._speed_str)s|%(progress._eta_str)s",
                "--print",
                "before_dl:TITLE|%(title)s|%(duration)s",
                *_format_arg(quality),
                *_auth_args(pid),
                *_proxy_args(pid),
                *(["--impersonate", "chrome"] if _has_curl_cffi() else []),
                "-o",
                out_tmpl,
                url,
            ]
            # Help yt-dlp find ffmpeg for merging/mp3 extraction
            ff = shutil.which("ffmpeg")
            if ff:
                cmd.extend(["--ffmpeg-location", str(Path(ff).parent)])

            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                creationflags=media.NO_WINDOW,
            )
            with _lock:
                _active_procs[did] = proc

            last_push = 0.0
            printed_path = ""
            assert proc.stdout is not None
            for raw_line in proc.stdout:
                if did in _cancel_flags:
                    try:
                        proc.terminate()
                    except Exception:
                        pass
                    break
                line = raw_line.strip()
                if not line:
                    continue
                if line.startswith("TITLE|"):
                    parts = line.split("|", 2)
                    t = (parts[1] if len(parts) > 1 else "").strip()
                    d_raw = (parts[2] if len(parts) > 2 else "").strip()
                    dur = 0.0
                    try:
                        if d_raw and d_raw != "NA":
                            dur = float(d_raw)
                    except Exception:
                        dur = 0.0
                    _update_item(did, title=t[:140] or "Downloaded video", duration=dur)
                elif line.startswith("PROG|"):
                    now = time.time()
                    if now - last_push < 0.25:
                        continue
                    last_push = now
                    parts = line.split("|")
                    pct_s = (parts[1] if len(parts) > 1 else "").replace("%", "").strip()
                    spd = (parts[2] if len(parts) > 2 else "").strip()
                    eta = (parts[3] if len(parts) > 3 else "").strip()
                    try:
                        pct = max(0.0, min(99.0, float(pct_s)))
                    except Exception:
                        pct = 0.0
                    _update_item(
                        did,
                        status="downloading",
                        percent=round(pct, 1),
                        speed="" if spd in ("NA", "Unknown B/s") else spd,
                        eta="" if eta in ("NA", "Unknown") else eta,
                    )
                elif Path(line).is_file():
                    printed_path = line

            stderr_out = proc.stderr.read() if proc.stderr else ""
            rc = proc.wait(timeout=30)
            with _lock:
                _active_procs.pop(did, None)

            if did in _cancel_flags:
                _cancel_flags.discard(did)
                _update_item(did, status="canceled", speed="", eta="", error="Canceled.")
                return

            if printed_path and Path(printed_path).is_file():
                final_file = Path(printed_path)
            else:
                candidates = [
                    p
                    for p in out_dir.iterdir()
                    if p.is_file() and p.name.startswith("media.") and not p.name.endswith((".part", ".ytdl", ".jpg", ".tmp"))
                ]
                if candidates:
                    candidates.sort(key=lambda x: x.stat().st_size, reverse=True)
                    final_file = candidates[0]

            if rc != 0 or not final_file or not final_file.is_file():
                fb_file = _try_free_fallback_download(did, url, pid, quality, out_dir)
                if fb_file and fb_file.is_file():
                    final_file = fb_file
                else:
                    raise RuntimeError(_friendly_error(stderr_out, pid))

        # Finalize metadata + thumbnail
        _update_item(did, status="processing", percent=99.0, speed="", eta="")
        ext = final_file.suffix.lower()
        size_bytes = int(final_file.stat().st_size)
        is_audio = ext in (".mp3", ".m4a", ".wav", ".opus", ".aac")
        thumb_path = out_dir / "thumb.jpg"
        has_thumb = False
        dur = 0.0
        w, h = 0, 0
        if not is_audio:
            try:
                info = media.probe(final_file)
                dur = float(info.get("duration") or 0.0)
                w = int(info.get("width") or 0)
                h = int(info.get("height") or 0)
            except Exception:
                pass
            has_thumb = media.make_thumb(final_file, thumb_path, width=480)

        existing = get_download(did) or {}
        _update_item(
            did,
            status="done",
            percent=100.0,
            speed="",
            eta="",
            filename=final_file.name,
            ext=ext,
            is_audio=is_audio,
            size_bytes=size_bytes,
            duration=dur or float(existing.get("duration") or 0.0),
            width=w,
            height=h,
            has_thumb=has_thumb,
            completed_at=int(time.time()),
            error="",
        )
    except Exception as e:
        with _lock:
            _active_procs.pop(did, None)
        if did in _cancel_flags:
            _cancel_flags.discard(did)
            _update_item(did, status="canceled", speed="", eta="", error="Canceled.")
            return
        _update_item(did, status="error", speed="", eta="", error=str(e)[:280])


def start_download(raw_text: str, quality: str = "best", platform_override: str = "") -> dict[str, Any]:
    parsed = parse_input(raw_text)
    if not parsed["valid"]:
        raise ValueError("Paste a valid video link or share message containing a URL.")
    url = parsed["url"]
    pid = platform_override.strip().lower() if platform_override else parsed["platform"]
    if pid not in PLATFORM_MAP:
        pid = parsed["platform"] or "other"
    q = quality if quality in VALID_QUALITIES else "best"
    did = f"dl_{int(time.time() * 1000)}_{os.urandom(3).hex()}"
    row = {
        "id": did,
        "url": url,
        "platform": pid,
        "platform_name": PLATFORM_MAP[pid]["name"] if pid in PLATFORM_MAP else "Web link",
        "quality": q,
        "status": "queued",
        "percent": 0.0,
        "speed": "",
        "eta": "",
        "title": PLATFORM_MAP[pid]["name"] + " video" if pid in PLATFORM_MAP else "Web video",
        "filename": "",
        "ext": ".mp3" if q == "audio" else ".mp4",
        "is_audio": q == "audio",
        "size_bytes": 0,
        "duration": 0.0,
        "width": 0,
        "height": 0,
        "has_thumb": False,
        "error": "",
        "created_at": int(time.time()),
        "completed_at": 0,
    }
    with _lock:
        items = _read_index()
        items.insert(0, row)
        _write_index(items)
    ctx.bump()
    t = threading.Thread(target=_run_download, args=(did, url, pid, q), daemon=True)
    t.start()
    return row


def cancel_download(did: str) -> dict[str, Any]:
    item = get_download(did)
    if not item:
        raise KeyError("Download not found.")
    _cancel_flags.add(did)
    with _lock:
        proc = _active_procs.get(did)
    if proc and proc.poll() is None:
        try:
            proc.terminate()
        except Exception:
            pass
    if item.get("status") in ("queued", "downloading", "processing"):
        updated = _update_item(did, status="canceled", speed="", eta="", error="Canceled.")
        return updated or item
    return item


def delete_download(did: str) -> bool:
    item = get_download(did)
    if not item:
        return False
    _cancel_flags.add(did)
    with _lock:
        proc = _active_procs.pop(did, None)
    if proc and proc.poll() is None:
        try:
            proc.terminate()
        except Exception:
            pass
    with _lock:
        items = [r for r in _read_index() if r.get("id") != did]
        _write_index(items)
    d = _item_dir(did)
    if d.exists():
        shutil.rmtree(d, ignore_errors=True)
    ctx.bump()
    return True


def file_path(did: str) -> tuple[Path, str] | None:
    item = get_download(did)
    if not item or item.get("status") != "done" or not item.get("filename"):
        return None
    f = _item_dir(did) / Path(item["filename"]).name
    if not f.is_file():
        return None
    stem = re.sub(r"[^\w\- ]", "", item.get("title") or "video").strip()[:80] or "video"
    dl_name = f"{stem}{f.suffix.lower()}"
    return f, dl_name


def thumb_path(did: str) -> Path | None:
    f = _item_dir(did) / "thumb.jpg"
    return f if f.is_file() else None


def import_to_eraser(did: str) -> dict[str, Any]:
    item = get_download(did)
    if not item or item.get("status") != "done":
        raise ValueError("This download is not finished yet.")
    if item.get("is_audio"):
        raise ValueError("Audio-only downloads cannot be opened in GhostEraser.")
    fp = file_path(did)
    if not fp:
        raise FileNotFoundError("Downloaded file is missing from disk.")
    src, dl_name = fp
    meta = textremove.create_from_file(src, dl_name, move=False)
    return textremove.public(meta)
