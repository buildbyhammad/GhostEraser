"""GhostEraser configuration loaded from environment variables and .env."""
from __future__ import annotations

import os
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent


def _load_dotenv(path: Path):
    if not path.is_file():
        return
    try:
        for raw in path.read_text(encoding="utf-8", errors="ignore").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            k = k.strip()
            v = v.strip().strip('"').strip("'")
            if k and k not in os.environ:
                os.environ[k] = v
    except Exception:
        pass


_load_dotenv(ROOT_DIR / ".env")


def env(key: str, default: str = "") -> str:
    return os.environ.get(key, default)


VERSION = (
    (ROOT_DIR / "VERSION").read_text(encoding="utf-8").strip()
    if (ROOT_DIR / "VERSION").is_file()
    else "0.1.0"
)

HOST = env("GHOSTERASER_HOST", "127.0.0.1")
PORT = int(env("GHOSTERASER_PORT", "8766") or "8766")
PUBLIC_URL = env("GHOSTERASER_PUBLIC_URL", "").rstrip("/")
MAX_UPLOAD_MB = int(env("GHOSTERASER_MAX_UPLOAD_MB", "2048") or "2048")

DATA_DIR = Path(env("GHOSTERASER_DATA", str(ROOT_DIR / "data"))).resolve()
MODELS_DIR = DATA_DIR / "models"
COOKIES_DIR = DATA_DIR / "cookies"
DOWNLOADS_DIR = DATA_DIR / "downloads"
PROJECTS_DIR = DATA_DIR / "projects"
TMP_DIR = DATA_DIR / "tmp"
DOWNLOADER_SETTINGS_FILE = DATA_DIR / "downloader_settings.json"
WEB_DIR = ROOT_DIR / "web"

for _d in (DATA_DIR, MODELS_DIR, COOKIES_DIR, DOWNLOADS_DIR, PROJECTS_DIR, TMP_DIR):
    _d.mkdir(parents=True, exist_ok=True)


def user_dir(_uid: str = "local") -> Path:
    """Single-user local data root used by textremove.py (projects live under data/textremove/)."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    return DATA_DIR
