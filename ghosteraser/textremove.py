"""AI video text, subtitle and watermark removal.

Combines:
1. RapidOCR (PP-OCRv4 DBNet++ ONNX) for automatic multi-language text detection.
2. LaMa (Large Mask Inpainting, Fourier convolutions in ONNX) on tight native-resolution crops so
   erased areas match surrounding textures with zero loss of video sharpness.
3. Optical-flow guided temporal stabilization + static-background caching so moving scenes don't
   flicker and static scenes process rapidly.
4. Gaussian feathered boundary compositing and FFmpeg H.264 + bit-exact audio copy.

The LaMa model (~198 MB) is downloaded once on first use into MODELS_DIR/lama/lama_fp32.onnx.
"""
from __future__ import annotations

import json
import math
import os
import queue
import re
import shutil
import subprocess
import threading
import time
import urllib.request
from pathlib import Path

import cv2
import numpy as np

from . import config, ctx, media, npu_ocr, propainter_engine

LAMA_URL = config.env("GHOSTERASER_LAMA_URL") or "https://huggingface.co/Carve/LaMa-ONNX/resolve/main/lama_fp32.onnx"
LAMA_PT_URL = config.env("GHOSTERASER_LAMA_PT_URL") or "https://github.com/enesmsahin/simple-lama-inpainting/releases/download/v0.1.0/big-lama.pt"
LAMA_DIR = config.MODELS_DIR / "lama"
LAMA_PATH = LAMA_DIR / "lama_fp32.onnx"
LAMA_PT_PATH = LAMA_DIR / "big-lama.pt"
LAMA_SIZE_MB = 198
WAIT = 60

_model_lock = threading.Lock()
model_state = {"doing": False, "percent": 0, "error": ""}

_lama_lock = threading.Lock()
_lama_sess = None
_lama_meta: dict = {}
_torch_cuda_avail: bool | None = None

_ocr_lock = threading.Lock()
_ocr_engine = None

_tasks_lock = threading.Lock()
_active_threads: dict[str, threading.Thread] = {}
_cancel_flags: set[str] = set()
_cuda_preloaded = False
_selected_vcodec: list[str] | None = None


def _preload_cuda_dlls():
    """Register pip-installed nvidia/*/bin DLL folders on Windows so CUDAExecutionProvider works out of the box."""
    global _cuda_preloaded
    if _cuda_preloaded:
        return
    _cuda_preloaded = True
    try:
        import onnxruntime as ort
        if hasattr(ort, "preload_dlls"):
            try:
                ort.preload_dlls()
            except Exception:
                pass
    except Exception:
        pass
    try:
        import sys
        sp = Path(sys.prefix) / "Lib" / "site-packages" / "nvidia"
        if sp.is_dir():
            extra = []
            for b in sp.glob("*/bin"):
                if b.is_dir():
                    s = str(b)
                    extra.append(s)
                    if hasattr(os, "add_dll_directory"):
                        try:
                            os.add_dll_directory(s)
                        except OSError:
                            pass
            if extra:
                os.environ["PATH"] = os.pathsep.join(extra) + os.pathsep + os.environ.get("PATH", "")
    except Exception:
        pass


def _select_vcodec() -> list[str]:
    """Probe FFmpeg video encoder args once and pick the fastest working H.264 encoder."""
    global _selected_vcodec
    if _selected_vcodec is not None:
        return _selected_vcodec
    candidates = [
        ["-c:v", "h264_nvenc", "-preset", "p4", "-rc", "vbr", "-cq", "19", "-b:v", "0", "-pix_fmt", "yuv420p"],
        ["-c:v", "h264_nvenc", "-preset", "fast", "-cq", "19", "-pix_fmt", "yuv420p"],
        ["-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p"],
    ]
    for args in candidates[:-1]:
        try:
            r = subprocess.run(
                ["ffmpeg", "-hide_banner", "-loglevel", "error",
                 "-f", "lavfi", "-i", "color=c=black:s=256x256:d=0.1",
                 *args, "-f", "null", "-"],
                capture_output=True, timeout=8,
            )
            if r.returncode == 0:
                _selected_vcodec = args
                return _selected_vcodec
        except Exception:
            pass
    _selected_vcodec = candidates[-1]
    return _selected_vcodec


def _has_nvenc() -> bool:
    """Check once whether FFmpeg + this NVIDIA GPU can encode with h264_nvenc."""
    return "nvenc" in _select_vcodec()[1]


# ================================================================ model management
def _has_torch_cuda() -> bool:
    global _torch_cuda_avail
    if _torch_cuda_avail is not None:
        return _torch_cuda_avail
    try:
        import torch
        _torch_cuda_avail = bool(torch.cuda.is_available())
    except Exception:
        _torch_cuda_avail = False
    return _torch_cuda_avail


def lama_ready() -> bool:
    if _has_torch_cuda():
        return LAMA_PT_PATH.is_file() and LAMA_PT_PATH.stat().st_size > 50_000_000
    return LAMA_PATH.is_file() and LAMA_PATH.stat().st_size > 50_000_000


def model_status() -> dict:
    use_pp = propainter_engine.available()
    has_npu = npu_ocr.available()
    provider = "CPU"
    try:
        if use_pp:
            provider = "ProPainter GPU + Intel NPU" if has_npu else "ProPainter CUDA GPU"
        elif _lama_meta.get("provider"):
            p = _lama_meta["provider"]
            base = "PyTorch CUDA GPU" if "PyTorch" in p else ("CUDA GPU" if "CUDA" in p else "CPU")
            provider = f"{base} + Intel NPU" if has_npu else base
        elif _has_torch_cuda():
            provider = "PyTorch CUDA GPU + Intel NPU" if has_npu else "PyTorch CUDA GPU"
        else:
            _preload_cuda_dlls()
            import onnxruntime as ort
            provs = ort.get_available_providers()
            if "CUDAExecutionProvider" in provs:
                provider = "CUDA GPU + Intel NPU" if has_npu else "CUDA GPU"
            elif has_npu:
                provider = "CPU + Intel NPU"
    except Exception:
        pass
    if use_pp:
        return {
            "ready": propainter_engine.ready(),
            "doing": bool(propainter_engine.dl_state["doing"]),
            "percent": int(propainter_engine.dl_state["percent"]),
            "error": str(propainter_engine.dl_state["error"] or ""),
            "size_mb": propainter_engine.TOTAL_SIZE_MB,
            "provider": provider,
        }
    return {
        "ready": lama_ready(),
        "doing": bool(model_state["doing"]),
        "percent": int(model_state["percent"]),
        "error": str(model_state["error"] or ""),
        "size_mb": LAMA_SIZE_MB,
        "provider": provider,
    }


def _download_file(url: str, dest: Path, label: str) -> Path:
    LAMA_DIR.mkdir(parents=True, exist_ok=True)
    part = dest.with_suffix(dest.suffix + ".part")
    model_state.update(doing=True, percent=0, error="")
    print(f"\n  Downloading {label} (one time, about {LAMA_SIZE_MB} MB)...\n", flush=True)
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "GhostEraser"})
        with urllib.request.urlopen(req, timeout=WAIT) as r, open(part, "wb") as f:
            total = int(r.headers.get("Content-Length") or 0)
            got = 0
            while chunk := r.read(1 << 20):
                f.write(chunk)
                got += len(chunk)
                if total > 0:
                    model_state["percent"] = min(99, got * 100 // total)
        part.replace(dest)
        model_state.update(doing=False, percent=100, error="")
        print(f"  {label} ready.\n", flush=True)
        return dest
    except Exception as e:
        part.unlink(missing_ok=True)
        model_state.update(doing=False, percent=0, error=str(e))
        raise RuntimeError(f"Could not download {label}: {e}") from e


def ensure_lama(start: bool = True) -> Path:
    """Download big-lama.pt (when PyTorch CUDA is available) or lama_fp32.onnx atomically."""
    use_pt = _has_torch_cuda()
    target = LAMA_PT_PATH if use_pt else LAMA_PATH
    if target.is_file() and target.stat().st_size > 50_000_000:
        return target
    if not start:
        while model_state["doing"] and not target.is_file():
            time.sleep(0.5)
        if target.is_file() and target.stat().st_size > 50_000_000:
            return target
        raise RuntimeError("The AI text-removal model isn't downloaded yet.")
    with _model_lock:
        if target.is_file() and target.stat().st_size > 50_000_000:
            return target
        if use_pt:
            return _download_file(LAMA_PT_URL, LAMA_PT_PATH, "LaMa GPU TorchScript model")
        return _download_file(LAMA_URL, LAMA_PATH, "LaMa ONNX inpainting model")


def _get_lama():
    global _lama_sess, _lama_meta
    if _lama_sess is not None:
        return _lama_sess, _lama_meta
    with _lama_lock:
        if _lama_sess is not None:
            return _lama_sess, _lama_meta

        # Fast path: Native PyTorch CUDA TorchScript big-lama.pt (TF32 Tensor Cores, ZERO Memcpy nodes!)
        if _has_torch_cuda():
            try:
                import torch
                torch.backends.cudnn.benchmark = True
                torch.backends.cuda.matmul.allow_tf32 = True
                torch.backends.cudnn.allow_tf32 = True
                path = ensure_lama(start=True)
                model = torch.jit.load(str(path), map_location="cuda")
                model.eval()
                # Warmup 384x384 (cuDNN TF32 sweet spot: ~35ms/patch vs ~170ms at 512px)
                with torch.inference_mode():
                    _ = model(
                        torch.zeros((1, 3, 384, 384), device="cuda", dtype=torch.float32),
                        torch.zeros((1, 1, 384, 384), device="cuda", dtype=torch.float32),
                    )
                torch.cuda.synchronize()
                _lama_meta = {
                    "backend": "torch_cuda",
                    "h": 384,
                    "w": 384,
                    "provider": "PyTorch CUDA GPU",
                }
                _lama_sess = model
                return _lama_sess, _lama_meta
            except Exception as e:
                print(f"  [!] PyTorch CUDA LaMa fallback to ONNX: {e}", flush=True)

        _preload_cuda_dlls()
        import onnxruntime as ort
        # Ensure ONNX model exists if falling back
        if not (LAMA_PATH.is_file() and LAMA_PATH.stat().st_size > 50_000_000):
            with _model_lock:
                if not (LAMA_PATH.is_file() and LAMA_PATH.stat().st_size > 50_000_000):
                    _download_file(LAMA_URL, LAMA_PATH, "LaMa ONNX inpainting model")
        path = LAMA_PATH
        avail = ort.get_available_providers()
        candidates = []
        if "CUDAExecutionProvider" in avail:
            cuda_opts = {
                "device_id": 0,
                "arena_extend_strategy": "kSameAsRequested",
                "cudnn_conv_algo_search": "HEURISTIC",
                "do_copy_in_default_stream": True,
            }
            candidates.append([("CUDAExecutionProvider", cuda_opts), "CPUExecutionProvider"])
        candidates.append(["CPUExecutionProvider"])

        opts = ort.SessionOptions()
        opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        last_err = None
        for provs in candidates:
            try:
                sess = ort.InferenceSession(str(path), sess_options=opts, providers=provs)
                ins = sess.get_inputs()
                img_in, msk_in = ins[0], ins[1]
                shape = img_in.shape
                h = int(shape[2]) if len(shape) == 4 and isinstance(shape[2], int) and shape[2] > 0 else 512
                w = int(shape[3]) if len(shape) == 4 and isinstance(shape[3], int) and shape[3] > 0 else 512
                active_prov = sess.get_providers()[0] if sess.get_providers() else "CPUExecutionProvider"
                if active_prov != "CPUExecutionProvider":
                    sess.run(None, {
                        img_in.name: np.zeros((1, 3, h, w), dtype=np.float32),
                        msk_in.name: np.zeros((1, 1, h, w), dtype=np.float32),
                    })
                _lama_meta = {
                    "backend": "onnx",
                    "image_name": img_in.name,
                    "mask_name": msk_in.name,
                    "h": h,
                    "w": w,
                    "provider": active_prov,
                }
                _lama_sess = sess
                return _lama_sess, _lama_meta
            except Exception as e:
                last_err = e
        raise RuntimeError(f"Could not initialize LaMa model: {last_err}")


def _get_ocr():
    global _ocr_engine
    if _ocr_engine is not None:
        return _ocr_engine
    with _ocr_lock:
        if _ocr_engine is not None:
            return _ocr_engine
        _preload_cuda_dlls()
        use_cuda = False
        try:
            import onnxruntime as ort
            use_cuda = "CUDAExecutionProvider" in ort.get_available_providers()
        except Exception:
            pass
        # Support both modern `rapidocr` (Python 3.10-3.14+) and legacy `rapidocr_onnxruntime`
        try:
            from rapidocr import RapidOCR
            params = {"EngineConfig.onnxruntime.use_cuda": True} if use_cuda else None
            try:
                _ocr_engine = RapidOCR(params=params) if params else RapidOCR()
            except Exception:
                _ocr_engine = RapidOCR()
            return _ocr_engine
        except ImportError:
            from rapidocr_onnxruntime import RapidOCR
            try:
                _ocr_engine = RapidOCR(det_use_cuda=use_cuda, cls_use_cuda=use_cuda, rec_use_cuda=use_cuda) if use_cuda else RapidOCR()
            except Exception:
                _ocr_engine = RapidOCR()
            return _ocr_engine


# ================================================================ storage & task state
def _root() -> Path:
    d = config.user_dir(ctx.uid()) / "textremove"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _tdir(tid: str) -> Path:
    if not re.fullmatch(r"[a-z0-9]{8,24}", tid or ""):
        raise ValueError("bad task id")
    return _root() / tid


def _meta_path(tid: str) -> Path:
    return _tdir(tid) / "meta.json"


_io_lock = threading.Lock()


def _save(meta: dict) -> dict:
    p = _meta_path(meta["id"])
    p.parent.mkdir(parents=True, exist_ok=True)
    data = json.dumps(meta, indent=1)
    with _io_lock:
        tmp = p.with_suffix(".tmp")
        tmp.write_text(data, encoding="utf-8")
        for attempt in range(10):
            try:
                tmp.replace(p)
                break
            except PermissionError:
                if attempt == 9:
                    p.write_text(data, encoding="utf-8")
                    tmp.unlink(missing_ok=True)
                else:
                    time.sleep(0.05 * (attempt + 1))
    ctx.bump()
    return meta


def get(tid: str) -> dict | None:
    try:
        p = _meta_path(tid)
    except ValueError:
        return None
    if not p.is_file():
        return None
    for attempt in range(5):
        try:
            with _io_lock:
                return json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            if attempt == 4:
                return None
            time.sleep(0.03)
    return None


def list_all() -> list[dict]:
    items = []
    for d in _root().iterdir():
        if not d.is_dir():
            continue
        m = get(d.name)
        if m:
            items.append(m)
    items.sort(key=lambda x: x.get("created", 0), reverse=True)
    return items


def public(m: dict) -> dict:
    d = _tdir(m["id"])
    has_out = (d / "output.mp4").is_file()
    has_thumb = (d / "thumb.jpg").is_file()
    return {
        "id": m["id"],
        "name": m.get("name") or "video.mp4",
        "status": m.get("status") or "ready",
        "progress": int(m.get("progress") or 0),
        "message": m.get("message") or "",
        "error": m.get("error") or "",
        "width": int(m.get("width") or 0),
        "height": int(m.get("height") or 0),
        "fps": float(m.get("fps") or 30.0),
        "duration": float(m.get("duration") or 0.0),
        "boxes": m.get("boxes") or [],
        "mode": m.get("mode") or "hybrid",
        "dilate": int(m["dilate"]) if m.get("dilate") is not None else 2,
        "trim_start": float(m.get("trim_start") or 0.0),
        "trim_end": float(m.get("trim_end") or 0.0),
        "created": float(m.get("created") or 0),
        "has_output": has_out,
        "input_url": f"/api/textremove/{m['id']}/video/input",
        "output_url": f"/api/textremove/{m['id']}/video/output" if has_out else None,
        "thumb_url": f"/api/textremove/{m['id']}/thumb" if has_thumb else None,
    }


def _probe_video(path: Path) -> tuple[int, int, float, float]:
    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        raise ValueError("Could not read that video file.")
    w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
    h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
    fps = float(cap.get(cv2.CAP_PROP_FPS) or 30.0)
    frames = float(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0.0)
    cap.release()
    if fps <= 0 or fps > 240:
        fps = 30.0
    dur = frames / fps if frames > 0 else 0.0
    if dur <= 0:
        try:
            info = media.probe(path)
            dur = float(info.get("duration") or 0.0)
            w = w or int(info.get("width") or 0)
            h = h or int(info.get("height") or 0)
        except Exception:
            pass
    if w <= 0 or h <= 0:
        raise ValueError("That file doesn't appear to have a valid video stream.")
    return w, h, fps, dur


def _write_thumb(src: Path, dst: Path):
    cap = cv2.VideoCapture(str(src))
    if not cap.isOpened():
        return
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    if total > 10:
        cap.set(cv2.CAP_PROP_POS_FRAMES, min(total // 4, 30))
    ok, frame = cap.read()
    cap.release()
    if not ok or frame is None:
        return
    h, w = frame.shape[:2]
    scale = min(1.0, 480.0 / max(w, h))
    if scale < 1.0:
        frame = cv2.resize(frame, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA)
    cv2.imwrite(str(dst), frame, [cv2.IMWRITE_JPEG_QUALITY, 82])


def create_from_file(src_path: Path, name: str, move: bool = False) -> dict:
    tid = os.urandom(6).hex()
    d = _tdir(tid)
    d.mkdir(parents=True, exist_ok=True)
    dst = d / "input.mp4"
    if move:
        shutil.move(str(src_path), str(dst))
    else:
        shutil.copy2(str(src_path), str(dst))
    try:
        w, h, fps, dur = _probe_video(dst)
    except Exception:
        shutil.rmtree(d, ignore_errors=True)
        raise
    _write_thumb(dst, d / "thumb.jpg")
    meta = {
        "id": tid,
        "name": name or "video.mp4",
        "status": "ready",
        "progress": 0,
        "message": "Ready. Run Auto-detect or draw boxes over text.",
        "error": "",
        "width": w,
        "height": h,
        "fps": round(fps, 3),
        "duration": round(dur, 2),
        "boxes": [],
        "mode": "hybrid",
        "dilate": 8,
        "created": time.time(),
    }
    return _save(meta)


def delete_task(tid: str) -> bool:
    m = get(tid)
    if not m:
        return False
    _cancel_flags.add(tid)
    d = _tdir(tid)
    shutil.rmtree(d, ignore_errors=True)
    ctx.bump()
    return True


# ================================================================ OCR text detection (overlay-only filter)
_WATERMARK_TOKENS = (
    "@", ".com", ".net", ".io", ".tv", "tiktok", "capcut", "shorts", "reels",
    "instagram", "youtube", "twitch", "kick", "snapchat", "watermark",
    "subscribe", "follow", "kinopyx", "vmake", "veed", "opus", "submagic",
)


def _is_watermark_text(txt: str) -> bool:
    low = (txt or "").lower().replace(" ", "")
    return any(tok in low for tok in _WATERMARK_TOKENS)


def _is_overlay_text(pts: list[list[float]], txt: str, img_w: int, img_h: int) -> bool:
    """Keep burned-in captions, subtitles, and watermarks while rejecting in-scene text
    (angled street signs, shirt prints, background posters, tiny distant labels)."""
    if not pts or len(pts) < 4 or img_w <= 0 or img_h <= 0:
        return False
    p = np.asarray(pts, dtype=np.float32).reshape(-1, 2)
    xs, ys = p[:, 0], p[:, 1]
    px1, py1, px2, py2 = float(xs.min()), float(ys.min()), float(xs.max()), float(ys.max())
    bw, bh = px2 - px1, py2 - py1
    if bw < 6.0 or bh < 6.0:
        return False

    # 1. Size check: reject tiny background signs (<1.2% height) or huge scene billboards (>19% height)
    h_ratio = bh / float(img_h)
    if h_ratio < 0.012 or h_ratio > 0.19:
        return False

    # 2. Strict horizontal orientation check (screen-space overlays have near-zero tilt & perspective skew)
    p0, p1, p2, p3 = p[0], p[1], p[2], p[3]
    top_dx, top_dy = float(p1[0] - p0[0]), float(p1[1] - p0[1])
    bot_dx, bot_dy = float(p2[0] - p3[0]), float(p2[1] - p3[1])
    if abs(top_dx) < 2.0 or abs(bot_dx) < 2.0:
        return False
    top_angle = abs(math.degrees(math.atan2(top_dy, top_dx)))
    bot_angle = abs(math.degrees(math.atan2(bot_dy, bot_dx)))
    if top_angle > 8.5 or bot_angle > 8.5:
        return False

    # Perspective trapezoid check: left and right vertical edges should match closely
    left_h = float(np.hypot(p3[0] - p0[0], p3[1] - p0[1]))
    right_h = float(np.hypot(p2[0] - p1[0], p2[1] - p1[1]))
    max_eh = max(left_h, right_h, 1.0)
    if abs(left_h - right_h) / max_eh > 0.25:
        return False

    # Reject vertical text (e.g. store signs on buildings) unless it's a known watermark
    is_wm = _is_watermark_text(txt)
    if not is_wm and (bw / max(bh, 1.0)) < 0.85:
        return False

    # 3. Zone check: known watermarks always pass; otherwise must sit in a caption or edge-watermark zone
    if is_wm:
        return True

    nx1, ny1, nx2, ny2 = px1 / img_w, py1 / img_h, px2 / img_w, py2 / img_h
    cx = (nx1 + nx2) * 0.5
    # Centered caption / subtitle (either center-aligned or spanning across horizontal center)
    in_caption_x = (0.20 <= cx <= 0.80) or (nx1 < 0.45 and nx2 > 0.55)
    in_caption_y = (0.04 <= ny1 <= 0.94)
    if in_caption_x and in_caption_y:
        return True

    # Edge / corner watermark zone (handles, platform logos, channel tags)
    near_edge = (nx1 < 0.22) or (nx2 > 0.78) or (ny1 < 0.16) or (ny2 > 0.84)
    if near_edge and h_ratio <= 0.085:
        return True

    return False


def _expand_for_punct_and_emoji(
    frame_bgr: np.ndarray,
    px1: float,
    py1: float,
    px2: float,
    py2: float,
) -> tuple[float, float, float, float]:
    """Check immediately right/left of a detected text box for trailing punctuation dots
    (., 。, !, ?) or colorful emojis that DBNet text detection sometimes leaves just outside."""
    h, w = frame_bgr.shape[:2]
    bh = max(8.0, py2 - py1)
    # Small guaranteed right margin for trailing period/comma/outline (~22% of text height)
    pad_r = max(4.0, min(14.0, bh * 0.24))
    new_x2 = min(float(w), px2 + pad_r)

    # Probe a tight horizontal window right of the text box for an attached emoji or trailing dot cluster
    probe_x1 = int(max(0, min(w - 1, round(px2 - 2))))
    probe_x2 = int(max(probe_x1 + 1, min(w, round(px2 + bh * 1.45))))
    probe_y1 = int(max(0, min(h - 1, round(py1 - bh * 0.12))))
    probe_y2 = int(max(probe_y1 + 1, min(h, round(py2 + bh * 0.12))))
    if probe_x2 - probe_x1 >= 4 and probe_y2 - probe_y1 >= 6:
        patch = frame_bgr[probe_y1:probe_y2, probe_x1:probe_x2]
        gray = cv2.cvtColor(patch, cv2.COLOR_BGR2GRAY)
        # Compare against a clean strip right above/below to detect high-contrast foreground blobs (dots/emojis)
        gx = cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3)
        gy = cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3)
        grad = cv2.magnitude(gx, gy)
        # Also detect saturated colorful emoji pixels (high HSV saturation)
        hsv = cv2.cvtColor(patch, cv2.COLOR_BGR2HSV)
        fg = (grad > 55.0) | ((hsv[:, :, 1] > 110) & (hsv[:, :, 2] > 90))
        col_hits = fg.sum(axis=0)
        # Scan left-to-right from the text edge; allow small gap (<= 0.45*bh) between word and dot/emoji
        max_gap = max(4, int(round(bh * 0.45)))
        gap = 0
        last_hit = -1
        for cx in range(len(col_hits)):
            if col_hits[cx] >= 2:
                last_hit = cx
                gap = 0
            else:
                gap += 1
                if gap > max_gap and last_hit >= 0:
                    break
        if last_hit >= 0:
            new_x2 = max(new_x2, min(float(w), float(probe_x1 + last_hit + max(4, int(bh * 0.18)))))
    return px1, py1, new_x2, py2


def detect_frame_polygons(frame_bgr: np.ndarray, min_conf: float = 0.45) -> list[dict]:
    """Run RapidOCR on a single BGR frame and return overlay-only polygons + text."""
    ocr = _get_ocr()
    h, w = frame_bgr.shape[:2]
    max_side = 960
    if max(h, w) > max_side:
        scale = float(max_side) / float(max(h, w))
        ocr_img = cv2.resize(frame_bgr, (int(round(w * scale)), int(round(h * scale))), interpolation=cv2.INTER_AREA)
        inv = 1.0 / scale
    else:
        ocr_img = frame_bgr
        inv = 1.0
    raw = ocr(ocr_img)
    items = []
    if raw is None:
        return []
    # Modern `rapidocr` v2/v3 returns a RapidOCROutput object with .boxes, .txts, .scores
    if hasattr(raw, "boxes") and hasattr(raw, "txts"):
        if raw.boxes is not None and raw.txts:
            scores = raw.scores if raw.scores is not None else [1.0] * len(raw.txts)
            for box, txt, sc in zip(raw.boxes, raw.txts, scores):
                pts = box.tolist() if hasattr(box, "tolist") else box
                items.append((pts, txt, sc))
    elif isinstance(raw, tuple):
        # Legacy `rapidocr_onnxruntime` returns (res_list, elapse)
        res = raw[0]
        if res:
            for it in res:
                items.append((it[0], it[1], it[2]))
    out = []
    if not items:
        return out
    for pts, raw_txt, raw_score in items:
        txt, score = str(raw_txt or "").strip(), float(raw_score or 0.0)
        if score < min_conf or not txt:
            continue
        if inv != 1.0 and pts is not None:
            pts = [[float(p[0]) * inv, float(p[1]) * inv] for p in pts]
        if not _is_overlay_text(pts, txt, w, h):
            continue
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        px1, py1, px2, py2 = float(min(xs)), float(min(ys)), float(max(xs)), float(max(ys))
        px1, py1, px2, py2 = _expand_for_punct_and_emoji(frame_bgr, px1, py1, px2, py2)
        pts = [[px1, py1], [px2, py1], [px2, py2], [px1, py2]]
        # Social watermarks like "TikTok" have a square logo icon immediately to the left of the text:
        # expand left automatically so the logo mark is erased cleanly along with the word.
        low = txt.lower().replace(" ", "")
        if any(k in low for k in ("tiktok", "capcut", "shorts", "reels", "instagram")):
            bh = py2 - py1
            icon_pad = bh * 1.75
            px1 = max(0.0, px1 - icon_pad)
            pts = [[px1, py1], [px2, py1], [px2, py2], [px1, py2]]
        x1 = max(0.0, px1 / w)
        y1 = max(0.0, py1 / h)
        x2 = min(1.0, px2 / w)
        y2 = min(1.0, py2 / h)
        if x2 <= x1 or y2 <= y1:
            continue
        out.append({
            "pts": [[float(p[0]), float(p[1])] for p in pts],
            "x": x1, "y": y1, "w": x2 - x1, "h": y2 - y1,
            "text": txt,
            "score": score,
            "is_watermark": _is_watermark_text(txt),
        })
    return out


def _iou(a: dict, b: dict) -> float:
    ax1, ay1, ax2, ay2 = a["x"], a["y"], a["x"] + a["w"], a["y"] + a["h"]
    bx1, by1, bx2, by2 = b["x"], b["y"], b["x"] + b["w"], b["y"] + b["h"]
    ix1, iy1 = max(ax1, bx1), max(ay1, by1)
    ix2, iy2 = min(ax2, bx2), min(ay2, by2)
    iw, ih = max(0.0, ix2 - ix1), max(0.0, iy2 - iy1)
    inter = iw * ih
    if inter <= 0:
        return 0.0
    union = a["w"] * a["h"] + b["w"] * b["h"] - inter
    return inter / union if union > 0 else 0.0


def _same_band(a: dict, b: dict) -> bool:
    """Group only text boxes that genuinely occupy the same tight text slot (prevents oversized union boxes)."""
    if _iou(a, b) > 0.32:
        return True
    cy_a = a["y"] + a["h"] * 0.5
    cy_b = b["y"] + b["h"] * 0.5
    # Same horizontal line & overlapping X span (e.g. changing subtitle words at the same spot)
    x_overlap = min(a["x"] + a["w"], b["x"] + b["w"]) - max(a["x"], b["x"])
    min_w = min(a["w"], b["w"])
    if abs(cy_a - cy_b) < min(a["h"], b["h"]) * 0.65 and min_w > 0 and (x_overlap / min_w) > 0.35:
        return True
    return False


def detect_video_regions(tid: str) -> list[dict]:
    """Sample frames densely across the video and build razor-tight, timeline-synced mask segments.
    Boxes only span the exact time range where that text actually appears (never stretched to full
    video unless the text is present throughout the clip)."""
    m = get(tid)
    if not m:
        raise ValueError("Task not found")
    src = _tdir(tid) / "input.mp4"
    cap = cv2.VideoCapture(str(src))
    if not cap.isOpened():
        raise ValueError("Could not open video")
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    fps = float(m.get("fps") or 30.0)
    dur = float(m.get("duration") or (total / fps if fps > 0 else 0.0))

    # Dense sampling (~every 0.35s, between 8 and 64 frames) so start/end times sync tightly to the timeline
    step_sec = max(0.25, min(0.5, dur / 36.0)) if dur > 0 else 0.35
    n_samples = min(64, max(8, int(round(dur / step_sec)) + 1)) if dur > 0 else 8
    sample_indices = sorted({int(i * max(1, total - 1) / max(1, n_samples - 1)) for i in range(n_samples)})
    max_gap_sec = max(0.75, step_sec * 2.2)

    # Active open segments: each tracks a tight text slot while continuously visible
    open_segs: list[dict] = []
    closed_segs: list[dict] = []

    for idx in sample_indices:
        cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
        ok, frame = cap.read()
        if not ok or frame is None:
            continue
        t = idx / fps
        dets = detect_frame_polygons(frame)

        used_seg_ids: set[int] = set()
        for det in dets:
            matched = None
            for si, seg in enumerate(open_segs):
                if si in used_seg_ids:
                    continue
                # Match same spatial slot AND continuous in time AND similar text (or watermark)
                if _same_band(seg, det) and (t - seg["t_max"]) <= max_gap_sec:
                    # If text changed completely (new subtitle line), split into a fresh timeline segment
                    # so each subtitle gets its own razor-tight box & exact [start, end]!
                    prev_txt = (seg["texts"][-1] if seg["texts"] else "").lower()
                    cur_txt = (det["text"] or "").lower()
                    same_txt = (prev_txt == cur_txt) or (prev_txt in cur_txt) or (cur_txt in prev_txt) or (
                        seg.get("is_watermark") and det.get("is_watermark")
                    )
                    if same_txt:
                        matched = (si, seg)
                        break
            if matched is not None:
                si, seg = matched
                used_seg_ids.add(si)
                seg["xs"].append((det["x"], det["x"] + det["w"]))
                seg["ys"].append((det["y"], det["y"] + det["h"]))
                seg["x"] = min(seg["x"], det["x"])
                seg["y"] = min(seg["y"], det["y"])
                seg["w"] = max(seg["x"] + seg["w"], det["x"] + det["w"]) - seg["x"]
                seg["h"] = max(seg["y"] + seg["h"], det["y"] + det["h"]) - seg["y"]
                seg["hits"] += 1
                seg["t_max"] = t
                seg["is_watermark"] = seg.get("is_watermark") or det.get("is_watermark", False)
                if det["text"] not in seg["texts"] and len(seg["texts"]) < 3:
                    seg["texts"].append(det["text"])
            else:
                open_segs.append({
                    "x": det["x"], "y": det["y"], "w": det["w"], "h": det["h"],
                    "xs": [(det["x"], det["x"] + det["w"])],
                    "ys": [(det["y"], det["y"] + det["h"])],
                    "hits": 1, "t_min": t, "t_max": t,
                    "texts": [det["text"]],
                    "is_watermark": bool(det.get("is_watermark", False)),
                })

        # Close any segments that haven't been seen recently so they get exact end times
        still_open = []
        for seg in open_segs:
            if (t - seg["t_max"]) > max_gap_sec:
                closed_segs.append(seg)
            else:
                still_open.append(seg)
        open_segs = still_open

    cap.release()
    all_segs = closed_segs + open_segs

    # Drop transient 1-frame off-center non-watermark noise (in-scene background text)
    if len(sample_indices) >= 6:
        kept = []
        for seg in all_segs:
            cx = seg["x"] + seg["w"] * 0.5
            centered = 0.22 <= cx <= 0.78
            if seg["hits"] >= 2 or seg.get("is_watermark") or centered:
                kept.append(seg)
        all_segs = kept

    # Sort chronologically by start time so timeline tracks read naturally top-to-bottom
    all_segs.sort(key=lambda s: (s["t_min"], s["y"]))

    # Keep manual boxes the user already drew, replace old auto boxes
    manual = [b for b in (m.get("boxes") or []) if b.get("kind") == "manual"]
    auto_boxes = []
    pad_x, pad_y = 0.002, 0.002
    half_step = step_sec * 0.55

    for i, seg in enumerate(all_segs[:32]):
        # Use 90th-percentile tight bounds so one noisy frame never bloats the box
        x1 = float(np.percentile([p[0] for p in seg["xs"]], 10))
        x2 = float(np.percentile([p[1] for p in seg["xs"]], 90))
        y1 = float(np.percentile([p[0] for p in seg["ys"]], 10))
        y2 = float(np.percentile([p[1] for p in seg["ys"]], 90))
        x = max(0.0, x1 - pad_x)
        y = max(0.0, y1 - pad_y)
        w = min(1.0 - x, max(0.015, (x2 - x1) + 2 * pad_x))
        h = min(1.0 - y, max(0.012, (y2 - y1) + 2 * pad_y))
        label = " / ".join(seg["texts"][:2])
        if len(label) > 30:
            label = label[:29] + "..."

        # Only span full video if actually present across >=85% of the video
        span = seg["t_max"] - seg["t_min"]
        full_video = dur > 0 and (span >= dur * 0.85)
        st_t = 0.0 if full_video else round(max(0.0, seg["t_min"] - half_step), 2)
        en_t = round(dur, 2) if full_video else round(min(dur, seg["t_max"] + half_step), 2)
        if en_t <= st_t + 0.15:
            en_t = round(min(dur, st_t + max(0.35, step_sec)), 2)

        auto_boxes.append({
            "id": f"auto_{os.urandom(3).hex()}",
            "kind": "auto",
            "label": label or f"Text {i + 1}",
            "x": round(x, 4),
            "y": round(y, 4),
            "w": round(w, 4),
            "h": round(h, 4),
            "start": st_t,
            "end": en_t,
            "enabled": True,
        })

    m["boxes"] = manual + auto_boxes
    m["message"] = (
        f"Found {len(auto_boxes)} timed text segment{'s' if len(auto_boxes) != 1 else ''}. Drag bars on the timeline to fine-tune."
        if auto_boxes else "No overlay text detected. Drag on the video to draw a mask box."
    )
    _save(m)
    return m["boxes"]


def detect_frame_fast(frame_bgr: np.ndarray) -> list[list[list[float]]]:
    """Ultra-fast detection-only OCR for overlays & watermarks.
    Runs on Intel AI Boost NPU (~18ms/frame, 0% GPU load) when available, else RapidOCR at <=480px."""
    h, w = frame_bgr.shape[:2]
    raw_polys: list[list[list[float]]] = []

    if npu_ocr.available():
        try:
            raw_polys = npu_ocr.detect_polygons(frame_bgr)
        except Exception:
            raw_polys = []

    if not raw_polys and not npu_ocr.available():
        ocr = _get_ocr()
        max_side = 480
        scale = min(1.0, max_side / max(h, w))
        small = cv2.resize(frame_bgr, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA) if scale < 1.0 else frame_bgr
        inv = 1.0 / scale

        try:
            raw = ocr(small, use_det=True, use_cls=False, use_rec=False)
        except TypeError:
            raw = ocr(small)

        boxes = []
        if raw is not None:
            if hasattr(raw, "boxes") and raw.boxes is not None:
                for b in raw.boxes:
                    pts = b.tolist() if hasattr(b, "tolist") else b
                    boxes.append(pts)
            elif isinstance(raw, tuple) and raw[0]:
                for it in raw[0]:
                    pts = it[0] if (isinstance(it, (list, tuple)) and len(it) == 3 and isinstance(it[1], str)) else it
                    boxes.append(pts)
        for pts in boxes:
            if pts and len(pts) >= 4:
                raw_polys.append([[float(p[0]) * inv, float(p[1]) * inv] for p in pts])

    polys = []
    for scaled in raw_polys:
        if not scaled or len(scaled) < 4:
            continue
        if not _is_overlay_text(scaled, "", w, h):
            continue
        xs = [p[0] for p in scaled]
        ys = [p[1] for p in scaled]
        px1, py1, px2, py2 = min(xs), min(ys), max(xs), max(ys)
        px1, py1, px2, py2 = _expand_for_punct_and_emoji(frame_bgr, px1, py1, px2, py2)
        scaled = [[px1, py1], [px2, py1], [px2, py2], [px1, py2]]
        bw, bh = px2 - px1, py2 - py1
        # Social watermarks (e.g. "TikTok" icon on left of word) sit near left/right edges with ~1.5-5x aspect:
        # expand left slightly when a compact box sits near the edge so its square logo mark is erased too.
        near_edge = (px1 / w > 0.62) or (px2 / w < 0.38)
        if near_edge and 1.3 <= (bw / bh) <= 5.2 and bh < h * 0.08:
            px1 = max(0.0, px1 - bh * 1.75)
            scaled = [[px1, py1], [px2, py1], [px2, py2], [px1, py2]]
        polys.append(scaled)
    return polys


# ================================================================ LaMa local-patch inpainting
def _lama_inpaint_patch(patch_bgr: np.ndarray, mask_u8: np.ndarray) -> np.ndarray:
    """Run LaMa (native PyTorch CUDA or ONNX) on a single BGR patch and binary mask (255 = erase)."""
    sess, meta = _get_lama()
    ph, pw = patch_bgr.shape[:2]
    rgb = cv2.cvtColor(patch_bgr, cv2.COLOR_BGR2RGB)

    if meta.get("backend") == "torch_cuda":
        import torch
        # 384x384 in TF32/FP32 hits cuDNN's fastest Tensor Core path (~35ms/patch, zero ComplexHalf overhead)
        side = 384
        rgb_in = cv2.resize(rgb, (side, side), interpolation=cv2.INTER_AREA if max(ph, pw) > side else cv2.INTER_LINEAR)
        msk_in = cv2.resize(mask_u8, (side, side), interpolation=cv2.INTER_NEAREST)

        img_t = torch.from_numpy(rgb_in).to(device="cuda", dtype=torch.float32).permute(2, 0, 1).unsqueeze(0).div_(255.0)
        msk_t = (torch.from_numpy(msk_in).to(device="cuda") > 127).to(dtype=torch.float32).unsqueeze(0).unsqueeze(0)
        with torch.inference_mode():
            out_t = sess(img_t, msk_t)[0]
            if float(out_t.max()) <= 1.5:
                out_t = out_t * 255.0
            out_rgb = out_t.clamp_(0, 255).byte().permute(1, 2, 0).cpu().numpy()
        out_bgr = cv2.cvtColor(out_rgb, cv2.COLOR_RGB2BGR)
        if (side, side) != (ph, pw):
            out_bgr = cv2.resize(out_bgr, (pw, ph), interpolation=cv2.INTER_LANCZOS4)
        return out_bgr

    th, tw = meta["h"], meta["w"]
    if (ph, pw) != (th, tw):
        rgb_in = cv2.resize(rgb, (tw, th), interpolation=cv2.INTER_AREA if ph > th else cv2.INTER_CUBIC)
        msk_in = cv2.resize(mask_u8, (tw, th), interpolation=cv2.INTER_NEAREST)
    else:
        rgb_in = rgb
        msk_in = mask_u8

    img_t = (rgb_in.astype(np.float32) / 255.0).transpose(2, 0, 1)[None, ...]
    msk_t = (msk_in > 127).astype(np.float32)[None, None, ...]

    out = sess.run(None, {meta["image_name"]: img_t, meta["mask_name"]: msk_t})[0][0]
    if float(out.max()) <= 1.5:
        out = out * 255.0
    out_rgb = np.clip(out, 0, 255).astype(np.uint8).transpose(1, 2, 0)
    out_bgr = cv2.cvtColor(out_rgb, cv2.COLOR_RGB2BGR)
    if (ph, pw) != (th, tw):
        out_bgr = cv2.resize(out_bgr, (pw, ph), interpolation=cv2.INTER_LANCZOS4)
    return out_bgr


def _lama_inpaint_batch(patches_bgr: list[np.ndarray], masks_u8: list[np.ndarray], max_batch: int = 8) -> list[np.ndarray]:
    """Run LaMa on a batch of patches in one TF32 CUDA Tensor Core pass (384x384 sweet spot)."""
    if not patches_bgr:
        return []
    sess, meta = _get_lama()
    if meta.get("backend") != "torch_cuda" or len(patches_bgr) == 1:
        return [_lama_inpaint_patch(p, m) for p, m in zip(patches_bgr, masks_u8)]

    import torch
    side = 384

    results: list[np.ndarray] = []
    for s in range(0, len(patches_bgr), max_batch):
        sub_p = patches_bgr[s:s + max_batch]
        sub_m = masks_u8[s:s + max_batch]
        imgs_np = np.empty((len(sub_p), side, side, 3), dtype=np.uint8)
        msks_np = np.empty((len(sub_p), side, side), dtype=np.uint8)
        orig_shapes = []
        for idx, (p, m) in enumerate(zip(sub_p, sub_m)):
            ph, pw = p.shape[:2]
            orig_shapes.append((ph, pw))
            rgb = cv2.cvtColor(p, cv2.COLOR_BGR2RGB)
            imgs_np[idx] = cv2.resize(rgb, (side, side), interpolation=cv2.INTER_AREA if max(ph, pw) > side else cv2.INTER_LINEAR)
            msks_np[idx] = cv2.resize(m, (side, side), interpolation=cv2.INTER_NEAREST)

        img_t = torch.from_numpy(imgs_np).to(device="cuda", dtype=torch.float32, non_blocking=True).permute(0, 3, 1, 2).div_(255.0)
        msk_t = (torch.from_numpy(msks_np).to(device="cuda", non_blocking=True) > 127).to(dtype=torch.float32).unsqueeze(1)
        with torch.inference_mode():
            out_t = sess(img_t, msk_t)
            if float(out_t.max()) <= 1.5:
                out_t = out_t * 255.0
            out_np = out_t.clamp_(0, 255).byte().permute(0, 2, 3, 1).cpu().numpy()

        for out_rgb, (ph, pw) in zip(out_np, orig_shapes):
            out_bgr = cv2.cvtColor(out_rgb, cv2.COLOR_RGB2BGR)
            if (side, side) != (ph, pw):
                out_bgr = cv2.resize(out_bgr, (pw, ph), interpolation=cv2.INTER_LANCZOS4)
            results.append(out_bgr)
    return results


def _mask_clusters(mask_u8: np.ndarray, merge_dist: int = 44) -> list[tuple[int, int, int, int]]:
    """Find merged bounding boxes of white regions in mask_u8."""
    if not np.any(mask_u8):
        return []
    # Dilate temporarily to merge nearby words/letters into cohesive context clusters
    k = max(3, merge_dist | 1)
    merged = cv2.dilate(mask_u8, np.ones((k, k), np.uint8), iterations=1)
    num, _, stats, _ = cv2.connectedComponentsWithStats(merged, connectivity=8)
    boxes = []
    for i in range(1, num):
        x, y, w, h, area = stats[i]
        if area < 4:
            continue
        boxes.append((int(x), int(y), int(x + w), int(y + h)))
    return boxes


def _context_crop_rect(box: tuple[int, int, int, int], img_w: int, img_h: int, target: int = 512) -> tuple[int, int, int, int]:
    """Compute a generous square context window around `box` at native resolution (<= target when possible)."""
    x1, y1, x2, y2 = box
    bw, bh = x2 - x1, y2 - y1
    cx, cy = (x1 + x2) // 2, (y1 + y2) // 2
    # Give LaMa rich surrounding context (~2.4x mask span), at least 256px and preferring native 512px
    side = max(bw, bh)
    win = int(max(256, min(max(side * 2.4, 384), max(img_w, img_h))))
    if side <= target - 96:
        win = min(win, target)
    win = min(win, img_w, img_h) if min(img_w, img_h) >= max(bw, bh) else max(bw + 64, bh + 64)
    win_w = min(img_w, max(win, bw + 64))
    win_h = min(img_h, max(win, bh + 64))

    rx1 = max(0, min(cx - win_w // 2, img_w - win_w))
    ry1 = max(0, min(cy - win_h // 2, img_h - win_h))
    return int(rx1), int(ry1), int(rx1 + win_w), int(ry1 + win_h)


def _feather_blend(orig: np.ndarray, filled: np.ndarray, mask_u8: np.ndarray, feather_px: int = 5) -> np.ndarray:
    """Seamlessly composite `filled` onto `orig` using a soft Gaussian feathered alpha border."""
    x, y, bw, bh = cv2.boundingRect(mask_u8)
    if bw == 0 or bh == 0:
        return orig
    h, w = mask_u8.shape[:2]
    margin = feather_px * 3 + 4
    rx1 = max(0, x - margin)
    ry1 = max(0, y - margin)
    rx2 = min(w, x + bw + margin)
    ry2 = min(h, y + bh + margin)

    sub_m = mask_u8[ry1:ry2, rx1:rx2]
    sub_o = orig[ry1:ry2, rx1:rx2]
    sub_f = filled[ry1:ry2, rx1:rx2]

    # Ensure full opacity inside the dilated mask, feather smoothly outside
    alpha = (sub_m > 127).astype(np.float32)
    k = max(3, (feather_px * 2) | 1)
    # Slightly expand alpha outward for smooth transition without shrinking the erased core
    outer = cv2.dilate(sub_m, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (feather_px + 2, feather_px + 2)))
    soft = cv2.GaussianBlur(outer.astype(np.float32) / 255.0, (k, k), 0)
    alpha = np.maximum(alpha, soft)[..., None]

    out = orig.copy()
    blended = sub_o.astype(np.float32) * (1.0 - alpha) + sub_f.astype(np.float32) * alpha
    out[ry1:ry2, rx1:rx2] = np.clip(blended, 0, 255).astype(np.uint8)
    return out


class _TemporalState:
    """Optical-flow guided temporal stabilization + static-scene cache per crop region."""
    def __init__(self):
        self.prev_frame: np.ndarray | None = None
        self.prev_gray: np.ndarray | None = None
        self.prev_clean: np.ndarray | None = None
        self.prev_mask: np.ndarray | None = None
        self.static_streak: int = 0
        self.flow_streak: int = 0

    def inpaint_frame(self, frame_bgr: np.ndarray, raw_mask_u8: np.ndarray, dilate_px: int = -1) -> np.ndarray:
        if not np.any(raw_mask_u8):
            self.prev_frame = frame_bgr
            self.prev_gray = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2GRAY)
            self.prev_clean = frame_bgr
            self.prev_mask = None
            self.static_streak = 0
            self.flow_streak = 0
            return frame_bgr

        if dilate_px < 0:
            dilate_px, eff_feather = propainter_engine.auto_halo_and_feather(frame_bgr, raw_mask_u8)
        else:
            eff_feather = max(3, min(8, int(dilate_px) // 2 + 2))

        h, w = frame_bgr.shape[:2]
        # Adaptive tight dilation: each connected text region is dilated proportionally to its own height
        # so small handles/captions aren't over-masked while bold outlined titles still erase cleanly.
        if dilate_px > 0:
            num, labels, stats, _ = cv2.connectedComponentsWithStats(raw_mask_u8, connectivity=8)
            mask_u8 = np.zeros_like(raw_mask_u8)
            for i in range(1, num):
                x, y, bw, bh, area = stats[i]
                if area < 4:
                    continue
                local_d = max(2, min(int(dilate_px), int(round(bh * 0.14)) + 2))
                pad = local_d + 2
                rx1, ry1 = max(0, x - pad), max(0, y - pad)
                rx2, ry2 = min(w, x + bw + pad), min(h, y + bh + pad)
                sub = (labels[ry1:ry2, rx1:rx2] == i).astype(np.uint8) * 255
                dk = max(3, (local_d * 2 + 1) | 1)
                sub_d = cv2.dilate(sub, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (dk, dk)), iterations=1)
                mask_u8[ry1:ry2, rx1:rx2] = np.maximum(mask_u8[ry1:ry2, rx1:rx2], sub_d)
        else:
            mask_u8 = raw_mask_u8

        result = frame_bgr.copy()
        curr_gray = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2GRAY)
        is_gpu = "CUDA" in str(_lama_meta.get("provider") or "")

        # Compute scene difference outside mask to detect static scenes vs motion vs scene cuts
        scene_diff = 999.0
        if self.prev_gray is not None and self.prev_gray.shape == curr_gray.shape:
            inv = (mask_u8 == 0)
            if np.any(inv):
                scene_diff = float(np.mean(np.abs(curr_gray[inv].astype(np.float32) - self.prev_gray[inv].astype(np.float32))))

        clusters = _mask_clusters(mask_u8, merge_dist=44)
        for box in clusters:
            rx1, ry1, rx2, ry2 = _context_crop_rect(box, w, h, target=512)
            crop_bgr = frame_bgr[ry1:ry2, rx1:rx2]
            crop_msk = mask_u8[ry1:ry2, rx1:rx2]

            # Local background difference inside this crop + check if mask is covered by previous clean frame
            local_diff = scene_diff
            mask_covered = False
            if self.prev_gray is not None and self.prev_gray.shape == curr_gray.shape:
                inv_c = (crop_msk == 0)
                if np.any(inv_c):
                    p_g = self.prev_gray[ry1:ry2, rx1:rx2]
                    c_g = curr_gray[ry1:ry2, rx1:rx2]
                    local_diff = float(np.mean(np.abs(c_g[inv_c].astype(np.float32) - p_g[inv_c].astype(np.float32))))
                if self.prev_mask is not None and self.prev_mask.shape == mask_u8.shape:
                    prev_crop_msk = self.prev_mask[ry1:ry2, rx1:rx2]
                    # Safe to reuse prev_clean if mask is unchanged (tolerates 1-2px OCR jitter on same text)
                    cur_b = crop_msk > 127
                    prv_b = prev_crop_msk > 127
                    inter = int(np.count_nonzero(cur_b & prv_b))
                    union = int(np.count_nonzero(cur_b | prv_b))
                    mask_covered = (union > 0 and (inter / union) >= 0.90)

            # Helper to warp previous clean crop via fast Farneback optical flow
            def _warp_prev():
                p_g = self.prev_gray[ry1:ry2, rx1:rx2]
                c_g = curr_gray[ry1:ry2, rx1:rx2]
                ch, cw = c_g.shape[:2]
                sw, sh = max(32, cw // 2), max(32, ch // 2)
                flow_small = cv2.calcOpticalFlowFarneback(
                    cv2.resize(c_g, (sw, sh)),
                    cv2.resize(p_g, (sw, sh)),
                    None, 0.5, 2, 13, 2, 5, 1.1, 0,
                )
                flow = cv2.resize(flow_small, (cw, ch)) * 2.0
                grid_x, grid_y = np.meshgrid(np.arange(cw, dtype=np.float32), np.arange(ch, dtype=np.float32))
                return cv2.remap(
                    self.prev_clean[ry1:ry2, rx1:rx2], grid_x + flow[..., 0], grid_y + flow[..., 1],
                    interpolation=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT_101,
                )

            # Case 1: Static background AND mask already cleanly filled - reuse directly (zero flicker, ultra fast!)
            if self.prev_clean is not None and mask_covered and local_diff < 2.2 and self.static_streak < 30:
                filled = self.prev_clean[ry1:ry2, rx1:rx2]
                self.static_streak += 1
                self.flow_streak = 0
            # Case 2: Smooth gentle motion AND mask already covered - propagate via fast optical flow for 2-3 frames
            elif self.prev_clean is not None and mask_covered and self.prev_gray is not None and 2.2 <= local_diff < 8.5 and self.flow_streak < (2 if is_gpu else 3):
                try:
                    filled = _warp_prev()
                    self.flow_streak += 1
                    self.static_streak = 0
                except Exception:
                    self.flow_streak = 0
                    filled = _lama_inpaint_patch(crop_bgr, crop_msk)
            else:
                self.static_streak = 0
                self.flow_streak = 0
                filled = _lama_inpaint_patch(crop_bgr, crop_msk)

                # Case 3: Motion keyframe - blend LaMa with motion-warped previous patch to kill shimmer
                if self.prev_clean is not None and mask_covered and self.prev_gray is not None and 1.8 <= local_diff < 24.0:
                    try:
                        warped_prev = _warp_prev()
                        t_weight = float(np.clip(0.40 * (1.0 - local_diff / 26.0), 0.10, 0.38))
                        filled = np.clip(
                            filled.astype(np.float32) * (1.0 - t_weight) + warped_prev.astype(np.float32) * t_weight,
                            0, 255,
                        ).astype(np.uint8)
                    except Exception:
                        pass

            result[ry1:ry2, rx1:rx2] = _feather_blend(crop_bgr, filled, crop_msk, feather_px=eff_feather)

        self.prev_frame = frame_bgr
        self.prev_gray = curr_gray
        self.prev_clean = result
        self.prev_mask = mask_u8
        return result

    def inpaint_chunk(self, frames_bgr: list[np.ndarray], raw_masks: list[np.ndarray], dilate_px: int = -1) -> list[np.ndarray]:
        """Batched GPU chunk processor: groups all fresh LaMa crops across a chunk of frames into a single
        FP16 CUDA Tensor Core batch call while keeping static-scene caching & temporal blending."""
        if not frames_bgr:
            return []
        if dilate_px < 0:
            si = next((i for i, rm in enumerate(raw_masks) if np.any(rm)), 0)
            dilate_px, eff_feather = propainter_engine.auto_halo_and_feather(frames_bgr[si], raw_masks[si])
        else:
            eff_feather = max(3, min(8, int(dilate_px) // 2 + 2))
        if _lama_meta.get("backend") != "torch_cuda" or len(frames_bgr) <= 1:
            return [self.inpaint_frame(f, m, dilate_px=dilate_px) for f, m in zip(frames_bgr, raw_masks)]

        h, w = frames_bgr[0].shape[:2]
        # 1. Pre-dilate masks & find which frames/clusters truly need fresh GPU LaMa vs static reuse
        dilated_masks = []
        grays = [cv2.cvtColor(f, cv2.COLOR_BGR2GRAY) for f in frames_bgr]
        for raw_m in raw_masks:
            if not np.any(raw_m):
                dilated_masks.append(None)
                continue
            if dilate_px > 0:
                num, labels, stats, _ = cv2.connectedComponentsWithStats(raw_m, connectivity=8)
                m8 = np.zeros_like(raw_m)
                for i in range(1, num):
                    x, y, bw, bh, area = stats[i]
                    if area < 4:
                        continue
                    local_d = max(2, min(int(dilate_px), int(round(bh * 0.14)) + 2))
                    pad = local_d + 2
                    rx1, ry1 = max(0, x - pad), max(0, y - pad)
                    rx2, ry2 = min(w, x + bw + pad), min(h, y + bh + pad)
                    sub = (labels[ry1:ry2, rx1:rx2] == i).astype(np.uint8) * 255
                    dk = max(3, (local_d * 2 + 1) | 1)
                    sub_d = cv2.dilate(sub, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (dk, dk)), iterations=1)
                    m8[ry1:ry2, rx1:rx2] = np.maximum(m8[ry1:ry2, rx1:rx2], sub_d)
                dilated_masks.append(m8)
            else:
                dilated_masks.append(raw_m)

        # 2. Identify keyframes inside the chunk that need fresh GPU LaMa
        #    (static frames reuse directly; smooth-motion frames warp via optical flow for up to 3 frames)
        batch_patches: list[np.ndarray] = []
        batch_masks: list[np.ndarray] = []
        # plan[f_idx] = list of (rect, crop_msk, kind: 'batch'|'reuse'|'flow', batch_idx)
        plan: list[list[tuple]] = [[] for _ in frames_bgr]
        ref_gray = self.prev_gray
        ref_mask = self.prev_mask
        streak = self.static_streak
        fstreak = self.flow_streak

        for fi, (fr, g, m8) in enumerate(zip(frames_bgr, grays, dilated_masks)):
            if m8 is None:
                ref_gray, ref_mask, streak, fstreak = g, None, 0, 0
                continue
            clusters = _mask_clusters(m8, merge_dist=44)
            all_static = True
            all_flow = True
            for box in clusters:
                rx1, ry1, rx2, ry2 = _context_crop_rect(box, w, h, target=384)
                crop_bgr = fr[ry1:ry2, rx1:rx2]
                crop_msk = m8[ry1:ry2, rx1:rx2]
                local_diff = 999.0
                mask_same = False
                if ref_gray is not None and ref_gray.shape == g.shape:
                    inv_c = (crop_msk == 0)
                    if np.any(inv_c):
                        local_diff = float(np.mean(np.abs(g[ry1:ry2, rx1:rx2][inv_c].astype(np.float32) - ref_gray[ry1:ry2, rx1:rx2][inv_c].astype(np.float32))))
                    if ref_mask is not None and ref_mask.shape == m8.shape:
                        cur_b = crop_msk > 127
                        prv_b = ref_mask[ry1:ry2, rx1:rx2] > 127
                        inter = int(np.count_nonzero(cur_b & prv_b))
                        union = int(np.count_nonzero(cur_b | prv_b))
                        mask_same = (union > 0 and (inter / union) >= 0.88)

                has_prev = (fi > 0 or self.prev_clean is not None)
                if mask_same and local_diff < 2.8 and streak < 24 and has_prev:
                    plan[fi].append(((rx1, ry1, rx2, ry2), crop_msk, "reuse", -1))
                    all_flow = False
                elif mask_same and 2.8 <= local_diff < 9.5 and fstreak < 3 and has_prev:
                    plan[fi].append(((rx1, ry1, rx2, ry2), crop_msk, "flow", -1))
                    all_static = False
                else:
                    all_static = False
                    all_flow = False
                    b_idx = len(batch_patches)
                    batch_patches.append(crop_bgr)
                    batch_masks.append(crop_msk)
                    plan[fi].append(((rx1, ry1, rx2, ry2), crop_msk, "batch", b_idx))
            if all_static:
                streak += 1
                fstreak = 0
            elif all_flow:
                fstreak += 1
                streak = 0
            else:
                streak = 0
                fstreak = 0
                ref_gray, ref_mask = g, m8

        # 3. ONE single TF32 CUDA Tensor Core batch call for the entire chunk!
        max_b = 16 if propainter_engine._gpu_vram_gb() >= 12.0 else 8
        filled_batch = _lama_inpaint_batch(batch_patches, batch_masks, max_batch=max_b)

        # 4. Composite all frames sequentially with feathered blending + fast optical-flow warp
        outputs: list[np.ndarray] = []
        last_clean = self.prev_clean
        last_gray = self.prev_gray
        for fi, (fr, g, m8) in enumerate(zip(frames_bgr, grays, dilated_masks)):
            if m8 is None:
                outputs.append(fr)
                last_clean, last_gray = fr, g
                continue
            res = fr.copy()
            for (rx1, ry1, rx2, ry2), crop_msk, kind, b_idx in plan[fi]:
                if kind == "reuse" and last_clean is not None:
                    filled = last_clean[ry1:ry2, rx1:rx2]
                elif kind == "flow" and last_clean is not None and last_gray is not None:
                    try:
                        p_g = last_gray[ry1:ry2, rx1:rx2]
                        c_g = g[ry1:ry2, rx1:rx2]
                        ch, cw = c_g.shape[:2]
                        sw, sh = max(32, cw // 2), max(32, ch // 2)
                        fl_s = cv2.calcOpticalFlowFarneback(
                            cv2.resize(c_g, (sw, sh)), cv2.resize(p_g, (sw, sh)),
                            None, 0.5, 2, 11, 2, 5, 1.1, 0,
                        )
                        fl = cv2.resize(fl_s, (cw, ch)) * 2.0
                        gx, gy = np.meshgrid(np.arange(cw, dtype=np.float32), np.arange(ch, dtype=np.float32))
                        filled = cv2.remap(
                            last_clean[ry1:ry2, rx1:rx2], gx + fl[..., 0], gy + fl[..., 1],
                            interpolation=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT_101,
                        )
                    except Exception:
                        filled = last_clean[ry1:ry2, rx1:rx2]
                else:
                    filled = filled_batch[b_idx]
                res[ry1:ry2, rx1:rx2] = _feather_blend(fr[ry1:ry2, rx1:rx2], filled, crop_msk, feather_px=eff_feather)
            outputs.append(res)
            last_clean, last_gray = res, g

        self.prev_frame = frames_bgr[-1]
        self.prev_gray = grays[-1]
        self.prev_clean = outputs[-1]
        self.prev_mask = dilated_masks[-1]
        self.static_streak = streak
        self.flow_streak = fstreak
        return outputs


# ================================================================ mask builder
def _build_frame_mask(
    frame_bgr: np.ndarray,
    t_sec: float,
    boxes: list[dict],
    mode: str,
    cached_ocr_polys: list[list[list[float]]] | None = None,
) -> np.ndarray:
    h, w = frame_bgr.shape[:2]
    mask = np.zeros((h, w), dtype=np.uint8)

    # 1. Draw enabled boxes whose time range includes t_sec.
    # In "hybrid" mode, per-frame OCR already masks exact tight text polygons, so only apply
    # manual boxes here (avoids masking huge union rectangles across the scene).
    for b in boxes:
        if not b.get("enabled", True):
            continue
        if mode == "hybrid" and b.get("kind") == "auto":
            continue
        bs = float(b.get("start") or 0.0)
        be = float(b.get("end") or 0.0)
        if be > bs and not (bs - 0.05 <= t_sec <= be + 0.05):
            continue
        x1 = int(max(0, min(w - 1, round(float(b["x"]) * w))))
        y1 = int(max(0, min(h - 1, round(float(b["y"]) * h))))
        x2 = int(max(x1 + 1, min(w, round((float(b["x"]) + float(b["w"])) * w))))
        y2 = int(max(y1 + 1, min(h, round((float(b["y"]) + float(b["h"])) * h))))
        cv2.rectangle(mask, (x1, y1), (x2, y2), 255, -1)

    # 2. If auto or hybrid mode, add tight OCR text polygons with proportional height-aware padding
    # (small text gets a tight 3-4px margin; large bold titles get enough margin for their drop shadow)
    if mode in ("auto", "hybrid") and cached_ocr_polys:
        for pts in cached_ocr_polys:
            arr = np.array(pts, dtype=np.float32).reshape((-1, 2))
            ys = arr[:, 1]
            xs = arr[:, 0]
            bh = max(4.0, float(ys.max() - ys.min()))
            bw = max(4.0, float(xs.max() - xs.min()))
            # Tight proportional expansion: ~8% of text height vertically, ~5% horizontally (capped cleanly)
            pad_y = max(1.5, min(6.0, bh * 0.09))
            pad_x = max(2.0, min(8.0, bh * 0.12))
            cx, cy = float(xs.mean()), float(ys.mean())
            sx = (bw + 2.0 * pad_x) / bw
            sy = (bh + 2.0 * pad_y) / bh
            exp = np.stack([(arr[:, 0] - cx) * sx + cx, (arr[:, 1] - cy) * sy + cy], axis=1)
            exp[:, 0] = np.clip(exp[:, 0], 0, w - 1)
            exp[:, 1] = np.clip(exp[:, 1], 0, h - 1)
            cv2.fillPoly(mask, [exp.astype(np.int32).reshape((-1, 1, 2))], 255)

    return mask


# ================================================================ instant single-frame preview
def preview_frame(tid: str, t_sec: float, boxes: list[dict], mode: str = "hybrid", dilate: int = 8) -> tuple[bytes, bytes]:
    """Return (before_jpeg_bytes, after_jpeg_bytes) for a single frame at `t_sec`."""
    m = get(tid)
    if not m:
        raise ValueError("Task not found")
    src = _tdir(tid) / "input.mp4"
    cap = cv2.VideoCapture(str(src))
    if not cap.isOpened():
        raise ValueError("Could not open video")
    fps = float(m.get("fps") or 30.0)
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    idx = int(max(0, min(max(0, total - 1), round(t_sec * fps))))

    use_pp = propainter_engine.available() and propainter_engine.ready()
    if use_pp and total >= 5:
        # Read a 7-frame window around `idx` so preview uses the exact same ProPainter multi-frame quality
        start_i = max(0, idx - 3)
        end_i = min(total, start_i + 7)
        cap.set(cv2.CAP_PROP_POS_FRAMES, start_i)
        win_frames: list[np.ndarray] = []
        for _ in range(end_i - start_i):
            ok, fr = cap.read()
            if not ok or fr is None:
                break
            win_frames.append(fr)
        cap.release()
        if not win_frames:
            raise ValueError("Could not read frame at that timestamp")
        center = min(len(win_frames) - 1, idx - start_i)
        frame = win_frames[center]
        win_masks = []
        for k, fr in enumerate(win_frames):
            ocr_polys = detect_frame_fast(fr) if mode in ("auto", "hybrid") else None
            win_masks.append(_build_frame_mask(fr, (start_i + k) / fps, boxes, mode, ocr_polys))
        clean = propainter_engine.inpaint_clip(win_frames, win_masks, dilate_px=dilate)[center]
    else:
        cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
        ok, frame = cap.read()
        cap.release()
        if not ok or frame is None:
            raise ValueError("Could not read frame at that timestamp")

        ocr_polys = None
        if mode in ("auto", "hybrid"):
            dets = detect_frame_polygons(frame)
            ocr_polys = [d["pts"] for d in dets]

        mask = _build_frame_mask(frame, t_sec, boxes, mode, ocr_polys)
        state = _TemporalState()
        clean = state.inpaint_frame(frame, mask, dilate_px=dilate)

    _, b_buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 90])
    _, a_buf = cv2.imencode(".jpg", clean, [cv2.IMWRITE_JPEG_QUALITY, 90])
    return b_buf.tobytes(), a_buf.tobytes()


# ================================================================ full video processing
def start_process(
    tid: str,
    boxes: list[dict],
    mode: str = "hybrid",
    dilate: int = 2,
    trim_start: float = 0.0,
    trim_end: float = 0.0,
) -> dict:
    m = get(tid)
    if not m:
        raise ValueError("Task not found")
    if m.get("status") == "running":
        raise RuntimeError("This video is already being processed.")

    dur = float(m.get("duration") or 0.0)
    ts = max(0.0, float(trim_start or 0.0))
    te = float(trim_end or 0.0)
    if dur > 0:
        ts = min(ts, max(0.0, dur - 0.1))
        if te <= 0 or te > dur:
            te = dur
        if te <= ts + 0.1:
            te = min(dur, ts + 0.1)

    m["boxes"] = boxes
    m["mode"] = mode if mode in ("auto", "regions", "hybrid") else "hybrid"
    d_val = int(dilate)
    m["dilate"] = -1 if d_val < 0 else max(0, min(24, d_val))
    m["trim_start"] = round(ts, 3)
    m["trim_end"] = round(te, 3)
    m["status"] = "running"
    m["progress"] = 1
    m["error"] = ""
    m["message"] = "Preparing AI text-removal engine…"
    _save(m)
    _cancel_flags.discard(tid)

    uid = ctx.uid()
    th = threading.Thread(target=_run_worker, args=(uid, tid), daemon=True, name=f"textremove-{tid}")
    with _tasks_lock:
        _active_threads[tid] = th
    th.start()
    return public(m)


def cancel_process(tid: str) -> dict:
    """Cancel an in-progress text removal job cleanly."""
    m = get(tid)
    if not m:
        raise ValueError("Task not found")
    _cancel_flags.add(tid)
    if m.get("status") == "running":
        m["status"] = "ready"
        m["progress"] = 0
        m["message"] = "Cancelled."
        m["error"] = ""
        _save(m)
    return public(m)


def _run_worker(uid: str, tid: str):
    with ctx.as_user(uid):
        m = get(tid)
        if not m:
            return
        d = _tdir(tid)
        src = d / "input.mp4"
        tmp_out = d / "output.tmp.mp4"
        final_out = d / "output.mp4"
        proc = None
        cap = None
        try:
            use_propainter = propainter_engine.available()
            if use_propainter:
                if not propainter_engine.ready():
                    m["message"] = f"Downloading ProPainter video inpainting models ({propainter_engine.TOTAL_SIZE_MB} MB, one time)..."
                    _save(m)
                    propainter_engine.ensure_weights(start=True)
                m["message"] = "Loading ProPainter video engine..."
                m["progress"] = 3
                _save(m)
                propainter_engine._get_models()
            else:
                if not lama_ready():
                    m["message"] = f"Downloading AI inpainting model ({LAMA_SIZE_MB} MB, one time)..."
                    _save(m)
                    ensure_lama(start=True)
                m["message"] = "Loading AI model..."
                m["progress"] = 3
                _save(m)
                _get_lama()

            cap = cv2.VideoCapture(str(src))
            if not cap.isOpened():
                raise RuntimeError("Could not open input video.")

            w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
            h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
            fps = float(cap.get(cv2.CAP_PROP_FPS) or m.get("fps") or 30.0)
            total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
            if total <= 0:
                total = max(1, int(float(m.get("duration") or 1.0) * fps))

            # Apply optional timeline video trim [trim_start, trim_end] so ONLY that slice is processed
            dur_s = total / fps if fps > 0 else float(m.get("duration") or 1.0)
            trim_s = max(0.0, min(dur_s - 0.1, float(m.get("trim_start") or 0.0)))
            trim_e = float(m.get("trim_end") or 0.0)
            if trim_e <= trim_s + 0.05 or trim_e > dur_s:
                trim_e = dur_s
            is_trimmed = (trim_s > 0.03) or (trim_e < dur_s - 0.03)
            start_frame = int(round(trim_s * fps)) if is_trimmed else 0
            end_frame = min(total, int(round(trim_e * fps))) if is_trimmed else total
            target_frames = max(1, end_frame - start_frame)
            if start_frame > 0:
                cap.set(cv2.CAP_PROP_POS_FRAMES, start_frame)

            # Ensure even dimensions for yuv420p H.264
            out_w = w - (w % 2)
            out_h = h - (h % 2)

            # Start FFmpeg pipe: raw BGR frames -> H.264 (NVENC GPU if available, else libx264) + synced audio
            vcodec = _select_vcodec()
            audio_in = (
                ["-ss", f"{trim_s:.6f}", "-t", f"{max(0.1, trim_e - trim_s):.6f}", "-i", str(src)]
                if is_trimmed
                else ["-i", str(src)]
            )
            acodec = ["-c:a", "aac", "-b:a", "192k"] if is_trimmed else ["-c:a", "copy"]
            cmd = [
                "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                "-f", "rawvideo", "-vcodec", "rawvideo",
                "-pix_fmt", "bgr24", "-s", f"{out_w}x{out_h}", "-r", f"{fps:.6f}",
                "-i", "-",
                *audio_in,
                "-map", "0:v:0", "-map", "1:a?",
                *vcodec,
                *acodec,
                "-shortest",
                "-movflags", "+faststart",
                str(tmp_out),
            ]
            proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)

            boxes = m.get("boxes") or []
            mode = m.get("mode") or "hybrid"
            dilate = int(m["dilate"]) if m.get("dilate") is not None else -1
            tstate = _TemporalState()

            def _polys_similar(pa: list, pb: list) -> bool:
                if len(pa) != len(pb):
                    return False
                if not pa:
                    return True
                for a, b in zip(pa, pb):
                    ax = [p[0] for p in a]; ay = [p[1] for p in a]
                    bx = [p[0] for p in b]; by = [p[1] for p in b]
                    if max(abs(min(ax) - min(bx)), abs(max(ax) - max(bx)), abs(min(ay) - min(by)), abs(max(ay) - max(by))) > 14.0:
                        return False
                return True

            def _detect_chunk_exact(cframes: list[np.ndarray], prev_polys: list | None) -> list[list]:
                """Exact-frame binary-search OCR: checks chunk endpoints first (1-2 calls when text is steady),
                and binary-searches any span where text appears, disappears or moves to pinpoint the exact frame."""
                n = len(cframes)
                out_p: list[list | None] = [None] * n
                out_p[0] = detect_frame_fast(cframes[0]) if prev_polys is None else prev_polys
                if n == 1:
                    return out_p  # type: ignore[return-value]
                out_p[n - 1] = detect_frame_fast(cframes[n - 1])

                def _fill(lo: int, hi: int):
                    if hi - lo <= 1:
                        return
                    if _polys_similar(out_p[lo], out_p[hi]):
                        for k in range(lo + 1, hi):
                            out_p[k] = out_p[lo]
                        return
                    mid = (lo + hi) // 2
                    out_p[mid] = detect_frame_fast(cframes[mid])
                    _fill(lo, mid)
                    _fill(mid, hi)

                _fill(0, n - 1)
                return out_p  # type: ignore[return-value]

            # 3-stage concurrent CPU + Intel NPU + NVIDIA GPU pipeline:
            #   Stage 1 (CPU + Intel NPU): decode 32-frame chunks + binary-search exact-frame OCR + mask build
            #   Stage 2 (NVIDIA GPU):      ROI-cropped keyframe ProPainter (or LaMa fallback)
            #   Stage 3 (NVENC / FFmpeg):  async H.264 hardware encode + audio copy
            is_torch_gpu = _lama_meta.get("backend") == "torch_cuda"
            chunk_size = propainter_engine.recommended_chunk_size(out_w, out_h) if use_propainter else (16 if is_torch_gpu else 8)

            q_in: queue.Queue = queue.Queue(maxsize=2)
            q_out: queue.Queue = queue.Queue(maxsize=2)
            stage_err: list[BaseException] = []
            stop_evt = threading.Event()

            def _stage1_decode_ocr():
                last_polys: list | None = None
                f_cursor = start_frame
                try:
                    while not stop_evt.is_set() and f_cursor < end_frame:
                        if tid in _cancel_flags:
                            break
                        cframes: list[np.ndarray] = []
                        want = min(chunk_size, end_frame - f_cursor)
                        for _ in range(want):
                            ok, frame = cap.read()
                            if not ok or frame is None:
                                break
                            if (out_w, out_h) != (w, h):
                                frame = frame[:out_h, :out_w]
                            cframes.append(frame)
                        if not cframes:
                            break
                        if mode in ("auto", "hybrid"):
                            cpolys = _detect_chunk_exact(cframes, last_polys)
                            last_polys = cpolys[-1]
                        else:
                            cpolys = [None] * len(cframes)
                        cmasks = [
                            _build_frame_mask(fr, (f_cursor + j) / fps, boxes, mode, cpolys[j])
                            for j, fr in enumerate(cframes)
                        ]
                        f_cursor += len(cframes)
                        while not stop_evt.is_set():
                            try:
                                q_in.put((cframes, cmasks), timeout=0.25)
                                break
                            except queue.Full:
                                if tid in _cancel_flags:
                                    return
                except BaseException as exc:
                    stage_err.append(exc)
                    stop_evt.set()
                finally:
                    while True:
                        try:
                            q_in.put(None, timeout=0.25)
                            break
                        except queue.Full:
                            if stop_evt.is_set():
                                break

            def _stage3_encode():
                try:
                    while True:
                        item = q_out.get()
                        if item is None:
                            break
                        for clean in item:
                            proc.stdin.write(clean.tobytes())
                except BaseException as exc:
                    stage_err.append(exc)
                    stop_evt.set()

            t_dec = threading.Thread(target=_stage1_decode_ocr, daemon=True, name=f"tr-dec-{tid}")
            t_enc = threading.Thread(target=_stage3_encode, daemon=True, name=f"tr-enc-{tid}")
            t_dec.start()
            t_enc.start()

            idx = 0
            last_save = time.time()
            t0 = time.time()
            try:
                while True:
                    if tid in _cancel_flags:
                        stop_evt.set()
                        raise RuntimeError("Cancelled.")
                    if stage_err:
                        raise stage_err[0]
                    try:
                        item = q_in.get(timeout=0.25)
                    except queue.Empty:
                        continue
                    if item is None:
                        break
                    chunk_frames, chunk_masks = item
                    if use_propainter:
                        clean_frames = propainter_engine.inpaint_clip(chunk_frames, chunk_masks, dilate_px=dilate)
                    else:
                        clean_frames = tstate.inpaint_chunk(chunk_frames, chunk_masks, dilate_px=dilate)

                    while not stop_evt.is_set():
                        try:
                            q_out.put(clean_frames, timeout=0.25)
                            break
                        except queue.Full:
                            if tid in _cancel_flags:
                                stop_evt.set()
                                raise RuntimeError("Cancelled.")

                    idx += len(clean_frames)
                    now = time.time()
                    if now - last_save >= 0.7 or idx >= target_frames:
                        pct = min(98, max(4, int(4 + (idx / max(1, target_frames)) * 94)))
                        elapsed = max(0.1, now - t0)
                        rate = idx / elapsed
                        rem = max(0, int((target_frames - idx) / max(0.1, rate)))
                        if rem >= 3600:
                            eta_str = f"~{rem // 3600}h {(rem % 3600) // 60}m left"
                        elif rem >= 60:
                            eta_str = f"~{rem // 60}m {rem % 60:02d}s left"
                        else:
                            eta_str = f"~{rem}s left"
                        m["progress"] = pct
                        m["message"] = f"Erasing text... frame {idx}/{target_frames} ({rate:.1f} fps, {eta_str})"
                        _save(m)
                        last_save = now
            finally:
                stop_evt.set()
                try:
                    q_out.put(None, timeout=1.0)
                except Exception:
                    pass
                t_dec.join(timeout=5.0)
                t_enc.join(timeout=10.0)

            if stage_err:
                raise stage_err[0]

            cap.release()
            cap = None
            proc.stdin.close()
            err = proc.stderr.read().decode("utf-8", errors="ignore")
            rc = proc.wait()
            proc = None
            if rc != 0:
                raise RuntimeError(f"FFmpeg failed while saving video: {err[:300]}")

            tmp_out.replace(final_out)
            m["status"] = "done"
            m["progress"] = 100
            m["message"] = f"Done! Clean video ready ({idx} frames processed)."
            m["error"] = ""
            _save(m)
        except Exception as e:
            if cap is not None:
                try:
                    cap.release()
                except Exception:
                    pass
            if proc is not None:
                try:
                    proc.kill()
                except Exception:
                    pass
            tmp_out.unlink(missing_ok=True)
            if tid not in _cancel_flags:
                m["status"] = "error"
                m["error"] = str(e)
                m["message"] = str(e)
                _save(m)
        finally:
            with _tasks_lock:
                _active_threads.pop(tid, None)
            _cancel_flags.discard(tid)
