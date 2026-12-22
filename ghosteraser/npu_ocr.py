"""Intel AI Boost NPU text detector using OpenVINO + RapidOCR's DBNet ONNX model.

Offloads frame-by-frame text detection to the dedicated Intel NPU (~10 ms/frame, 100+ fps),
keeping the NVIDIA GPU 100% free for ProPainter video inpainting and NVENC encoding.
Gracefully disables itself on machines without an OpenVINO NPU device (e.g. Colab, AMD, Mac).
"""
from __future__ import annotations

import threading
from pathlib import Path

import cv2
import numpy as np

from . import config

_lock = threading.Lock()
_compiled = None
_input_size = 480
_avail_checked = False
_avail_result = False
_device_name = ""

# Standard PaddleOCR DBNet normalization constants
_MEAN = np.array([0.485, 0.456, 0.406], dtype=np.float32).reshape(1, 1, 3)
_STD = np.array([0.229, 0.224, 0.225], dtype=np.float32).reshape(1, 1, 3)


def _find_det_onnx() -> Path | None:
    """Locate RapidOCR's DBNet detection ONNX model across installed packages."""
    for pkg_name in ("rapidocr_onnxruntime", "rapidocr"):
        try:
            mod = __import__(pkg_name)
            root = Path(mod.__file__).resolve().parent
            for p in root.rglob("*.onnx"):
                if "det" in p.name.lower():
                    return p
        except Exception:
            continue
    return None


def available() -> bool:
    """True if OpenVINO sees an Intel NPU and a RapidOCR det ONNX model is present."""
    global _avail_checked, _avail_result, _device_name
    if _avail_checked:
        return _avail_result
    with _lock:
        if _avail_checked:
            return _avail_result
        try:
            import openvino as ov
            core = ov.Core()
            devs = core.available_devices
            if "NPU" in devs and _find_det_onnx() is not None:
                try:
                    _device_name = str(core.get_property("NPU", "FULL_DEVICE_NAME") or "Intel NPU")
                except Exception:
                    _device_name = "Intel NPU"
                _avail_result = True
        except Exception:
            _avail_result = False
        _avail_checked = True
        return _avail_result


def device_name() -> str:
    available()
    return _device_name


def _get_compiled():
    global _compiled
    if _compiled is not None:
        return _compiled
    with _lock:
        if _compiled is not None:
            return _compiled
        import openvino as ov
        det_path = _find_det_onnx()
        if det_path is None:
            raise RuntimeError("RapidOCR detection ONNX model not found")
        core = ov.Core()
        cache_dir = config.MODELS_DIR / "ov_npu_cache"
        cache_dir.mkdir(parents=True, exist_ok=True)
        try:
            core.set_property({"CACHE_DIR": str(cache_dir)})
        except Exception:
            pass
        model = core.read_model(str(det_path))
        inp = model.input(0)
        model.reshape({inp: [1, 3, _input_size, _input_size]})
        _compiled = core.compile_model(model, "NPU")
        return _compiled


def _unclip_box(box: np.ndarray, unclip_ratio: float = 1.75) -> np.ndarray:
    """Expand a 4-point minAreaRect box using exact pyclipper DBNet offset (matches RapidOCR)."""
    area = cv2.contourArea(box)
    peri = cv2.arcLength(box, True)
    if peri <= 1e-5 or area <= 1e-5:
        return box
    dist = area * unclip_ratio / peri
    try:
        import pyclipper
        pco = pyclipper.PyclipperOffset()
        pco.AddPath(box.astype(np.int32).tolist(), pyclipper.JT_ROUND, pyclipper.ET_CLOSEDPOLYGON)
        expanded = pco.Execute(dist)
        if expanded:
            pts = np.array(expanded[0], dtype=np.float32)
            rect = cv2.minAreaRect(pts)
            return cv2.boxPoints(rect)
    except Exception:
        pass
    center = box.mean(axis=0)
    vecs = box - center
    norms = np.maximum(np.linalg.norm(vecs, axis=1, keepdims=True), 1e-5)
    return box + (vecs / norms) * (dist * 1.35)


def _order_quad(pts: np.ndarray) -> np.ndarray:
    """Order 4 points consistently as [top-left, top-right, bottom-right, bottom-left]."""
    pts = np.asarray(pts, dtype=np.float32).reshape(4, 2)
    s = pts.sum(axis=1)
    diff = np.diff(pts, axis=1).reshape(-1)
    ordered = np.zeros((4, 2), dtype=np.float32)
    ordered[0] = pts[np.argmin(s)]
    ordered[2] = pts[np.argmax(s)]
    ordered[1] = pts[np.argmin(diff)]
    ordered[3] = pts[np.argmax(diff)]
    return ordered


def detect_polygons(
    frame_bgr: np.ndarray,
    thresh: float = 0.26,
    box_thresh: float = 0.42,
    unclip_ratio: float = 1.75,
) -> list[list[list[float]]]:
    """Run DBNet text detection on the Intel AI Boost NPU and return 4-point polygons in original coords."""
    compiled = _get_compiled()
    h, w = frame_bgr.shape[:2]
    side = _input_size

    # Aspect-ratio-preserving resize + bottom-right zero-pad to static (480, 480)
    scale = min(float(side) / float(w), float(side) / float(h))
    nw = max(1, int(round(w * scale)))
    nh = max(1, int(round(h * scale)))
    resized = cv2.resize(frame_bgr, (nw, nh), interpolation=cv2.INTER_AREA if scale < 1.0 else cv2.INTER_LINEAR)

    canvas = np.zeros((side, side, 3), dtype=np.uint8)
    canvas[:nh, :nw] = resized

    # PaddleOCR DBNet expects BGR->RGB or BGR normalized (PP-OCRv4 det uses BGR / 255 - mean / std)
    x = (canvas.astype(np.float32) / 255.0 - _MEAN) / _STD
    tensor = np.ascontiguousarray(x.transpose(2, 0, 1)[None, ...])

    out = compiled([tensor])[0]
    prob = out[0, 0, :nh, :nw]
    bitmap = (prob > thresh).astype(np.uint8)

    contours, _ = cv2.findContours(bitmap, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
    inv = 1.0 / scale
    polys: list[list[list[float]]] = []

    for cnt in contours[:100]:
        if len(cnt) < 4:
            continue
        rect = cv2.minAreaRect(cnt)
        rw, rh = rect[1]
        if min(rw, rh) < 2.0:
            continue
        box = cv2.boxPoints(rect)
        # Fast box score: mean probability inside bounding rect
        bx1 = max(0, int(np.floor(box[:, 0].min())))
        bx2 = min(nw, int(np.ceil(box[:, 0].max())) + 1)
        by1 = max(0, int(np.floor(box[:, 1].min())))
        by2 = min(nh, int(np.ceil(box[:, 1].max())) + 1)
        if bx2 <= bx1 or by2 <= by1:
            continue
        sub_mask = np.zeros((by2 - by1, bx2 - bx1), dtype=np.uint8)
        shifted = (box - np.array([bx1, by1], dtype=np.float32)).astype(np.int32)
        cv2.fillPoly(sub_mask, [shifted], 1)
        score = float(cv2.mean(prob[by1:by2, bx1:bx2], sub_mask)[0])
        if score < box_thresh:
            continue

        expanded = _unclip_box(box, unclip_ratio=unclip_ratio)
        ordered = _order_quad(expanded)
        ordered[:, 0] = np.clip(ordered[:, 0] * inv, 0.0, float(w))
        ordered[:, 1] = np.clip(ordered[:, 1] * inv, 0.0, float(h))
        polys.append(ordered.tolist())

    return polys
