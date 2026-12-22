"""GhostEraser standalone FastAPI server.

Serves:
  - /               Text Remover hub & NLE editor
  - /editor/{tid}   Direct link to an open GhostEraser project
  - /downloader     Multi-platform video downloader
  - /settings       Per-platform cookie/session settings & engine status
  - /api/*          REST API for Text Remover, Downloader, and Settings
"""
from __future__ import annotations

import base64
import importlib.metadata
import os
import re
import shutil
from pathlib import Path

from fastapi import Body, FastAPI, File, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles

from . import config, ctx, downloader, media, npu_ocr, propainter_engine, textremove

VIDEO_TYPES = {".mp4", ".mov", ".mkv", ".webm", ".m4v", ".avi"}

app = FastAPI(title="GhostEraser", version=config.VERSION, docs_url="/api/docs", redoc_url=None)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

if (config.WEB_DIR / "assets").is_dir():
    app.mount("/assets", StaticFiles(directory=str(config.WEB_DIR / "assets")), name="assets")


def _spa_html() -> HTMLResponse:
    idx = config.WEB_DIR / "index.html"
    if not idx.is_file():
        return HTMLResponse("<h1>GhostEraser UI missing</h1>", status_code=500)
    return HTMLResponse(
        idx.read_text(encoding="utf-8"),
        headers={"Cache-Control": "no-store"},
    )


def _dir_size_mb(p: Path) -> float:
    if not p.exists():
        return 0.0
    total = 0
    for f in p.rglob("*"):
        if f.is_file():
            try:
                total += f.stat().st_size
            except OSError:
                pass
    return round(total / (1024 * 1024), 1)


def _ytdlp_version() -> str:
    try:
        return importlib.metadata.version("yt-dlp")
    except Exception:
        return ""


def _hardware_info() -> dict:
    has_gpu = False
    gpu_name = ""
    try:
        import torch
        if torch.cuda.is_available():
            has_gpu = True
            gpu_name = torch.cuda.get_device_name(0)
    except Exception:
        pass
    has_npu = False
    npu_name = ""
    try:
        has_npu = bool(npu_ocr.available())
        npu_name = getattr(npu_ocr, "_device_name", "") or ("Intel AI Boost NPU" if has_npu else "")
    except Exception:
        pass
    label = "CPU"
    if has_gpu and has_npu:
        label = "GPU + NPU"
    elif has_gpu:
        label = "CUDA GPU"
    elif has_npu:
        label = "Intel NPU"
    return {
        "has_gpu": has_gpu,
        "gpu_name": gpu_name,
        "has_npu": has_npu,
        "npu_name": npu_name,
        "label": label,
    }


# ------------------------------------------------------------------ SPA pages
@app.get("/", response_class=HTMLResponse)
@app.get("/downloader", response_class=HTMLResponse)
@app.get("/settings", response_class=HTMLResponse)
@app.get("/editor/{tid}", response_class=HTMLResponse)
def spa_page(tid: str = ""):
    return _spa_html()


# ------------------------------------------------------------------ status & sync
@app.get("/api/status")
def api_status():
    disk = shutil.disk_usage(str(config.DATA_DIR))
    return {
        "app": "GhostEraser",
        "version": config.VERSION,
        "sync_version": ctx.version(),
        "hardware": _hardware_info(),
        "models": {
            **textremove.model_status(),
            "lama_ready": textremove.lama_ready(),
            "propainter_ready": propainter_engine.ready(),
            "models_mb": _dir_size_mb(config.MODELS_DIR),
        },
        "ffmpeg": {
            "ready": media.has_ffmpeg(),
            "version": media.ffmpeg_version(),
        },
        "ytdlp": {
            "ready": bool(_ytdlp_version()),
            "version": _ytdlp_version(),
        },
        "storage": {
            "data_dir": str(config.DATA_DIR),
            "projects_mb": _dir_size_mb(config.DATA_DIR / "textremove"),
            "downloads_mb": _dir_size_mb(config.DOWNLOADS_DIR),
            "free_gb": round(disk.free / (1024 ** 3), 1),
        },
    }


# ------------------------------------------------------------------ AI Text Remover API
@app.get("/api/textremove")
def list_textremove():
    return {
        "items": [textremove.public(m) for m in textremove.list_all()],
        "model": textremove.model_status(),
    }


@app.post("/api/textremove/upload")
def upload_textremove(file: UploadFile = File(...)):
    name = re.sub(r"[^\w.\- ]", "_", Path(file.filename or "video.mp4").name)[:120]
    ext = Path(name).suffix.lower()
    if ext not in VIDEO_TYPES:
        raise HTTPException(400, "Upload a video file (mp4, mov, mkv, or webm).")
    updir = config.TMP_DIR / "uploads"
    updir.mkdir(parents=True, exist_ok=True)
    tmp = updir / f"tr_{os.urandom(8).hex()}{ext}"
    limit, size = config.MAX_UPLOAD_MB * 1024 * 1024, 0
    try:
        with tmp.open("wb") as f:
            while chunk := file.file.read(4 * 1024 * 1024):
                size += len(chunk)
                if size > limit:
                    raise HTTPException(413, f"File exceeds the {config.MAX_UPLOAD_MB} MB limit.")
                f.write(chunk)
        meta = textremove.create_from_file(tmp, name, move=True)
    except HTTPException:
        tmp.unlink(missing_ok=True)
        raise
    except Exception as e:
        tmp.unlink(missing_ok=True)
        raise HTTPException(400, str(e))
    return textremove.public(meta)


@app.get("/api/textremove/{tid}")
def get_textremove(tid: str):
    m = textremove.get(tid)
    if not m:
        raise HTTPException(404, "Not found")
    return {"item": textremove.public(m), "model": textremove.model_status()}


@app.post("/api/textremove/{tid}/detect")
async def detect_textremove(tid: str):
    m = textremove.get(tid)
    if not m:
        raise HTTPException(404, "Not found")
    uid = ctx.uid()

    def _do():
        with ctx.as_user(uid):
            return textremove.detect_video_regions(tid)

    try:
        boxes = await run_in_threadpool(_do)
    except Exception as e:
        raise HTTPException(400, str(e))
    return {"boxes": boxes, "item": textremove.public(textremove.get(tid))}


@app.post("/api/textremove/{tid}/preview-frame")
async def preview_textremove_frame(tid: str, body: dict = Body(...)):
    m = textremove.get(tid)
    if not m:
        raise HTTPException(404, "Not found")
    t_sec = float(body.get("t") or 0.0)
    boxes = body.get("boxes") if isinstance(body.get("boxes"), list) else (m.get("boxes") or [])
    mode = str(body.get("mode") or m.get("mode") or "hybrid")
    dilate = int(body.get("dilate") if body.get("dilate") is not None else (m["dilate"] if m.get("dilate") is not None else -1))
    uid = ctx.uid()

    def _do():
        with ctx.as_user(uid):
            return textremove.preview_frame(tid, t_sec, boxes, mode=mode, dilate=dilate)

    try:
        before_b, after_b = await run_in_threadpool(_do)
    except Exception as e:
        raise HTTPException(400, str(e))
    return {
        "before": "data:image/jpeg;base64," + base64.b64encode(before_b).decode("ascii"),
        "after": "data:image/jpeg;base64," + base64.b64encode(after_b).decode("ascii"),
        "t": t_sec,
        "model": textremove.model_status(),
    }


@app.post("/api/textremove/{tid}/process")
def process_textremove(tid: str, body: dict = Body(...)):
    m = textremove.get(tid)
    if not m:
        raise HTTPException(404, "Not found")
    boxes = body.get("boxes") if isinstance(body.get("boxes"), list) else (m.get("boxes") or [])
    mode = str(body.get("mode") or m.get("mode") or "hybrid")
    dilate = int(body.get("dilate") if body.get("dilate") is not None else (m["dilate"] if m.get("dilate") is not None else -1))
    trim_start = float(body.get("trim_start") or 0.0)
    trim_end = float(body.get("trim_end") or 0.0)
    if mode == "regions" and not any(b.get("enabled", True) for b in boxes):
        raise HTTPException(400, "Draw at least one region or switch to Auto mode.")
    try:
        out = textremove.start_process(tid, boxes, mode=mode, dilate=dilate, trim_start=trim_start, trim_end=trim_end)
    except RuntimeError as e:
        raise HTTPException(409, str(e))
    except Exception as e:
        raise HTTPException(400, str(e))
    return {"item": out, "model": textremove.model_status()}


@app.post("/api/textremove/{tid}/cancel")
def cancel_textremove(tid: str):
    try:
        out = textremove.cancel_process(tid)
    except ValueError:
        raise HTTPException(404, "Not found")
    return {"item": out, "model": textremove.model_status()}


@app.get("/api/textremove/{tid}/video/{kind}")
def stream_textremove_video(tid: str, kind: str, download: int = 0):
    if kind not in ("input", "output"):
        raise HTTPException(404)
    m = textremove.get(tid)
    if not m:
        raise HTTPException(404)
    f = config.user_dir(ctx.uid()) / "textremove" / tid / f"{kind}.mp4"
    if not f.is_file():
        raise HTTPException(404)
    stem = re.sub(r"[^\w\- ]", "", Path(m.get("name") or "video").stem).strip() or "video"
    save_as = f"{stem}_clean.mp4" if kind == "output" else f"{stem}.mp4"
    return FileResponse(
        f,
        filename=save_as if download else None,
        media_type="video/mp4",
        headers={"Cache-Control": "private, no-cache"},
    )


@app.get("/api/textremove/{tid}/thumb")
def stream_textremove_thumb(tid: str):
    m = textremove.get(tid)
    if not m:
        raise HTTPException(404)
    f = config.user_dir(ctx.uid()) / "textremove" / tid / "thumb.jpg"
    if not f.is_file():
        raise HTTPException(404)
    return FileResponse(f, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=300"})


@app.delete("/api/textremove/{tid}")
def delete_textremove(tid: str):
    if not textremove.delete_task(tid):
        raise HTTPException(404, "Not found")
    return {"ok": True}


# ------------------------------------------------------------------ Multi-platform Downloader API
@app.get("/api/downloads")
def api_list_downloads():
    return {
        "items": downloader.list_downloads(),
        "platforms": downloader.get_settings(),
    }


@app.post("/api/downloads/parse")
def api_parse_download(body: dict = Body(...)):
    return downloader.parse_input(str(body.get("text") or ""))


@app.post("/api/downloads")
def api_start_download(body: dict = Body(...)):
    raw = str(body.get("url") or body.get("text") or "")
    quality = str(body.get("quality") or "best")
    platform = str(body.get("platform") or "")
    try:
        item = downloader.start_download(raw, quality=quality, platform_override=platform)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"item": item}


@app.post("/api/downloads/{did}/cancel")
def api_cancel_download(did: str):
    try:
        item = downloader.cancel_download(did)
    except KeyError:
        raise HTTPException(404, "Download not found.")
    return {"item": item}


@app.delete("/api/downloads/{did}")
def api_delete_download(did: str):
    if not downloader.delete_download(did):
        raise HTTPException(404, "Download not found.")
    return {"ok": True}


@app.get("/api/downloads/{did}/file")
def api_download_file(did: str, download: int = 1):
    fp = downloader.file_path(did)
    if not fp:
        raise HTTPException(404, "File not ready.")
    path, dl_name = fp
    media_type = "audio/mpeg" if path.suffix.lower() == ".mp3" else "video/mp4"
    return FileResponse(
        path,
        filename=dl_name if download else None,
        media_type=media_type,
        headers={"Cache-Control": "private, no-cache"},
    )


@app.get("/api/downloads/{did}/thumb")
def api_download_thumb(did: str):
    tp = downloader.thumb_path(did)
    if not tp:
        raise HTTPException(404)
    return FileResponse(tp, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=300"})


@app.post("/api/downloads/{did}/to-eraser")
def api_download_to_eraser(did: str):
    try:
        meta = downloader.import_to_eraser(did)
    except ValueError as e:
        raise HTTPException(400, str(e))
    except FileNotFoundError as e:
        raise HTTPException(404, str(e))
    except Exception as e:
        raise HTTPException(500, str(e))
    return {"item": meta}


# ------------------------------------------------------------------ Platform Cookie / Session Settings API
@app.get("/api/settings/platforms")
def api_get_platforms():
    return {"platforms": downloader.get_settings()}


@app.put("/api/settings/platforms/{pid}")
def api_update_platform(pid: str, body: dict = Body(...)):
    try:
        updated = downloader.update_platform(pid, body)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"platform": updated, "platforms": downloader.get_settings()}


@app.post("/api/settings/platforms/{pid}/cookies")
def api_save_platform_cookies(pid: str, body: dict = Body(...)):
    content = str(body.get("content") or "")
    try:
        updated = downloader.save_cookies(pid, content)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"platform": updated, "platforms": downloader.get_settings()}


@app.delete("/api/settings/platforms/{pid}/cookies")
def api_clear_platform_cookies(pid: str):
    try:
        updated = downloader.clear_cookies(pid)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"platform": updated, "platforms": downloader.get_settings()}


if __name__ == "__main__":
    import uvicorn

    print(f"GhostEraser v{config.VERSION} running at http://{config.HOST}:{config.PORT}", flush=True)
    uvicorn.run(app, host=config.HOST, port=config.PORT, log_level="info")
