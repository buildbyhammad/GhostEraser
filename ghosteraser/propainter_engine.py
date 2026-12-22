"""ProPainter (ICCV 2023) true multi-frame video inpainting engine for GhostEraser.

Unlike single-frame image inpainters (LaMa), ProPainter uses:
  1. RAFT bidirectional optical flow
  2. Recurrent flow completion
  3. Dual-domain propagation (borrows real sharp pixels & features from neighboring frames)
  4. Sparse spatiotemporal video transformer

Result: zero blurriness, zero shimmer, and virtually invisible text/watermark removal.
"""
from __future__ import annotations

import os
import sys
import threading
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import cv2
import numpy as np

from . import config

_FLOW_MASK_KERNEL = cv2.getStructuringElement(cv2.MORPH_CROSS, (3, 3))
_vram_gb_cache: float | None = None


def _gpu_vram_gb() -> float:
    """Return total CUDA device 0 memory in GiB (cached; 0.0 when unavailable)."""
    global _vram_gb_cache
    if _vram_gb_cache is not None:
        return _vram_gb_cache
    try:
        import torch
        if torch.cuda.is_available():
            props = torch.cuda.get_device_properties(0)
            _vram_gb_cache = float(props.total_memory) / float(1024 ** 3)
        else:
            _vram_gb_cache = 0.0
    except Exception:
        _vram_gb_cache = 0.0
    return _vram_gb_cache


def recommended_chunk_size(width: int, height: int) -> int:
    """Choose temporal chunk size tuned for available GPU VRAM (64 frames on T4 16GB)."""
    return 64 if _gpu_vram_gb() >= 12.0 and max(width, height) <= 1920 else 32

PROPAINTER_ROOT = Path(__file__).resolve().parent / "propainter"
WEIGHTS_DIR = config.MODELS_DIR / "propainter"
BASE_URL = "https://github.com/sczhou/ProPainter/releases/download/v0.1.0/"
WEIGHT_FILES = {
    "raft": ("raft-things.pth", 20),
    "flow": ("recurrent_flow_completion.pth", 19),
    "inpaint": ("ProPainter.pth", 150),
}
TOTAL_SIZE_MB = sum(sz for _, sz in WEIGHT_FILES.values())
WAIT = 60

_dl_lock = threading.Lock()
_load_lock = threading.Lock()
_models: dict | None = None
dl_state = {"doing": False, "percent": 0, "error": ""}


def available() -> bool:
    """True when PyTorch CUDA + torchvision + einops + scipy are available for ProPainter."""
    try:
        import einops  # noqa: F401
        import torch
        import torchvision  # noqa: F401
        return bool(torch.cuda.is_available())
    except Exception:
        return False


def ready() -> bool:
    for fname, _ in WEIGHT_FILES.values():
        p = WEIGHTS_DIR / fname
        if not (p.is_file() and p.stat().st_size > 10_000_000):
            return False
    return True


def ensure_weights(start: bool = True) -> dict[str, Path]:
    if ready():
        return {k: WEIGHTS_DIR / v[0] for k, v in WEIGHT_FILES.items()}
    if not start:
        while dl_state["doing"] and not ready():
            time.sleep(0.5)
        if ready():
            return {k: WEIGHTS_DIR / v[0] for k, v in WEIGHT_FILES.items()}
        raise RuntimeError("ProPainter video inpainting models aren't downloaded yet.")
    with _dl_lock:
        if ready():
            return {k: WEIGHTS_DIR / v[0] for k, v in WEIGHT_FILES.items()}
        WEIGHTS_DIR.mkdir(parents=True, exist_ok=True)
        dl_state.update(doing=True, percent=0, error="")
        done_mb = 0
        try:
            for key, (fname, size_mb) in WEIGHT_FILES.items():
                dest = WEIGHTS_DIR / fname
                if dest.is_file() and dest.stat().st_size > 10_000_000:
                    done_mb += size_mb
                    continue
                part = dest.with_suffix(".pth.part")
                print(f"  Downloading ProPainter {fname} (~{size_mb} MB)...", flush=True)
                req = urllib.request.Request(BASE_URL + fname, headers={"User-Agent": "GhostEraser"})
                with urllib.request.urlopen(req, timeout=WAIT) as r, open(part, "wb") as f:
                    total = int(r.headers.get("Content-Length") or (size_mb * 1024 * 1024))
                    got = 0
                    while chunk := r.read(1 << 20):
                        f.write(chunk)
                        got += len(chunk)
                        frac = (done_mb + (got / (1024 * 1024))) / max(1, TOTAL_SIZE_MB)
                        dl_state["percent"] = min(99, int(frac * 100))
                part.replace(dest)
                done_mb += size_mb
            dl_state.update(doing=False, percent=100, error="")
            print("  ProPainter video inpainting models ready.", flush=True)
            return {k: WEIGHTS_DIR / v[0] for k, v in WEIGHT_FILES.items()}
        except Exception as e:
            dl_state.update(doing=False, percent=0, error=str(e))
            raise RuntimeError(f"Could not download ProPainter models: {e}") from e


def _get_models():
    global _models
    if _models is not None:
        return _models
    with _load_lock:
        if _models is not None:
            return _models
        import torch
        # Dynamic video resolutions hang cuDNN auto-tuner; keep benchmark off for fast predictable runs
        torch.backends.cudnn.benchmark = False
        torch.backends.cuda.matmul.allow_tf32 = True
        torch.backends.cudnn.allow_tf32 = True

        pp_str = str(PROPAINTER_ROOT)
        if pp_str not in sys.path:
            sys.path.insert(0, pp_str)

        # RAFT internal imports expect studio/propainter/RAFT on sys.path as well
        raft_str = str(PROPAINTER_ROOT / "RAFT")
        if raft_str not in sys.path:
            sys.path.insert(0, raft_str)

        from model.modules.flow_comp_raft import RAFT_bi
        from model.propainter import InpaintGenerator
        from model.recurrent_flow_completion import RecurrentFlowCompleteNet

        wpaths = ensure_weights(start=True)
        device = torch.device("cuda")

        fix_raft = RAFT_bi(str(wpaths["raft"]), device)

        fix_flow_complete = RecurrentFlowCompleteNet(str(wpaths["flow"]))
        for p in fix_flow_complete.parameters():
            p.requires_grad = False
        fix_flow_complete.to(device).eval().half()

        inpaint_net = InpaintGenerator(model_path=str(wpaths["inpaint"])).to(device).eval().half()

        _models = {
            "raft": fix_raft,
            "flow": fix_flow_complete,
            "inpaint": inpaint_net,
            "device": device,
        }
        return _models


def _get_ref_index(mid_neighbor_id: int, neighbor_ids: list[int], length: int, ref_stride: int = 10, ref_num: int = -1) -> list[int]:
    ref_index = []
    if ref_num == -1:
        for i in range(0, length, ref_stride):
            if i not in neighbor_ids:
                ref_index.append(i)
    else:
        start_idx = max(0, mid_neighbor_id - ref_stride * (ref_num // 2))
        end_idx = min(length, mid_neighbor_id + ref_stride * (ref_num // 2))
        for i in range(start_idx, end_idx, ref_stride):
            if i not in neighbor_ids:
                if len(ref_index) > ref_num:
                    break
                ref_index.append(i)
    return ref_index


def _feather_composite(orig_bgr: np.ndarray, pred_bgr: np.ndarray, mask_u8: np.ndarray, feather_px: int = 4) -> np.ndarray:
    """Composite ONLY the masked pixels from ProPainter back onto the untouched original frame."""
    x, y, bw, bh = cv2.boundingRect(mask_u8)
    if bw == 0 or bh == 0:
        return orig_bgr
    h, w = mask_u8.shape[:2]
    margin = feather_px * 3 + 4
    rx1 = max(0, x - margin)
    ry1 = max(0, y - margin)
    rx2 = min(w, x + bw + margin)
    ry2 = min(h, y + bh + margin)

    sub_m = mask_u8[ry1:ry2, rx1:rx2]
    sub_o = orig_bgr[ry1:ry2, rx1:rx2]
    sub_p = pred_bgr[ry1:ry2, rx1:rx2]

    alpha = (sub_m > 127).astype(np.float32)
    k = max(3, (feather_px * 2) | 1)
    outer = cv2.dilate(sub_m, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (feather_px + 2, feather_px + 2)))
    soft = cv2.GaussianBlur(outer.astype(np.float32) / 255.0, (k, k), 0)
    alpha = np.maximum(alpha, soft)[..., None]

    out = orig_bgr.copy()
    blended = sub_o.astype(np.float32) * (1.0 - alpha) + sub_p.astype(np.float32) * alpha
    out[ry1:ry2, rx1:rx2] = np.clip(blended, 0, 255).astype(np.uint8)
    return out


def _adaptive_dilate(raw_mask: np.ndarray, dilate_px: int) -> np.ndarray:
    """Height-proportional dilation so small handles stay tight and bold outlined titles erase cleanly."""
    if dilate_px <= 0 or not np.any(raw_mask):
        return raw_mask
    h, w = raw_mask.shape[:2]
    num, labels, stats, _ = cv2.connectedComponentsWithStats(raw_mask, connectivity=8)
    out = np.zeros_like(raw_mask)
    for i in range(1, num):
        x, y, bw, bh, area = stats[i]
        if area < 4:
            continue
        local_d = max(1, min(int(dilate_px), int(round(bh * 0.14)) + 1))
        pad = local_d + 2
        rx1, ry1 = max(0, x - pad), max(0, y - pad)
        rx2, ry2 = min(w, x + bw + pad), min(h, y + bh + pad)
        sub = (labels[ry1:ry2, rx1:rx2] == i).astype(np.uint8) * 255
        dk = max(3, (local_d * 2 + 1) | 1)
        sub_d = cv2.dilate(sub, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (dk, dk)), iterations=1)
        out[ry1:ry2, rx1:rx2] = np.maximum(out[ry1:ry2, rx1:rx2], sub_d)
    return out


def _roi_clusters_for_clip(native_masks: list[np.ndarray], img_w: int, img_h: int) -> list[tuple[int, int, int, int]]:
    """Find independent spatial ROI crops around all masked text in the clip.
    Running ProPainter only on tight context ROIs (instead of 100% of the frame) is both
    3-5x faster and keeps 1:1 native pixel sharpness on the erased text."""
    union = np.zeros((img_h, img_w), dtype=np.uint8)
    for m in native_masks:
        if np.any(m):
            np.maximum(union, m, out=union)
    if not np.any(union):
        return []

    # Merge nearby text boxes (within ~72px) into cohesive ROI clusters
    merged = cv2.dilate(union, np.ones((73, 73), np.uint8), iterations=1)
    num, _, stats, _ = cv2.connectedComponentsWithStats(merged, connectivity=8)
    rois: list[tuple[int, int, int, int]] = []
    for i in range(1, num):
        x, y, bw, bh, area = stats[i]
        if area < 16:
            continue
        # Generous context margin so RAFT optical flow & ProPainter have rich background texture
        pad_x = max(96, int(bw * 0.45))
        pad_y = max(96, int(bh * 0.85))
        rx1 = max(0, int(x) - pad_x)
        ry1 = max(0, int(y) - pad_y)
        rx2 = min(img_w, int(x + bw) + pad_x)
        ry2 = min(img_h, int(y + bh) + pad_y)
        # Ensure minimum 128px side when frame allows
        if rx2 - rx1 < 128 and img_w >= 128:
            cx = (rx1 + rx2) // 2
            rx1 = max(0, min(img_w - 128, cx - 64))
            rx2 = rx1 + 128
        if ry2 - ry1 < 128 and img_h >= 128:
            cy = (ry1 + ry2) // 2
            ry1 = max(0, min(img_h - 128, cy - 64))
            ry2 = ry1 + 128
        rois.append((rx1, ry1, rx2, ry2))

    # If multiple ROIs overlap or together cover >65% of the frame, merge into one bounding ROI
    if len(rois) > 1:
        total_area = sum((r[2] - r[0]) * (r[3] - r[1]) for r in rois)
        if total_area > img_w * img_h * 0.65:
            rois = [(
                min(r[0] for r in rois),
                min(r[1] for r in rois),
                max(r[2] for r in rois),
                max(r[3] for r in rois),
            )]
    return rois


def _run_propainter_core(
    roi_frames: list[np.ndarray],
    roi_masks: list[np.ndarray],
    neighbor_length: int = 6,
    ref_stride: int = 10,
    raft_iters: int = 5,
    max_long_side: int = 448,
) -> list[np.ndarray]:
    """Run FP16 ProPainter on a sequence of already-dilated ROI crops and return reconstructed BGR ROIs."""
    n = len(roi_frames)
    if n == 0:
        return []
    import torch

    md = _get_models()
    fix_raft = md["raft"]
    fix_flow_complete = md["flow"]
    model = md["inpaint"]
    device = md["device"]

    orig_h, orig_w = roi_frames[0].shape[:2]
    scale = min(1.0, float(max_long_side) / float(max(orig_h, orig_w)))
    pw = max(64, int(round(orig_w * scale)) // 8 * 8)
    ph = max(64, int(round(orig_h * scale)) // 8 * 8)

    proc_rgb = []
    proc_masks = []
    flow_masks = []
    for fr, m_nat in zip(roi_frames, roi_masks):
        rgb = cv2.cvtColor(fr, cv2.COLOR_BGR2RGB)
        if (orig_w, orig_h) != (pw, ph):
            rgb = cv2.resize(rgb, (pw, ph), interpolation=cv2.INTER_AREA)
            m_s = cv2.resize(m_nat, (pw, ph), interpolation=cv2.INTER_NEAREST)
        else:
            m_s = m_nat
        m_bin = (m_s > 127).astype(np.uint8)
        # Wide flow mask (4 iterations) so RAFT never pulls zero-motion vectors from static text edges
        fm = cv2.dilate(m_bin, _FLOW_MASK_KERNEL, iterations=4)
        proc_rgb.append(rgb)
        proc_masks.append(m_bin)
        flow_masks.append(fm)

    frames_np = np.stack(proc_rgb, axis=0)
    frames_t = torch.from_numpy(frames_np).to(device, non_blocking=True).permute(0, 3, 1, 2).unsqueeze(0).float().mul_(1.0 / 127.5).sub_(1.0)
    masks_t = torch.from_numpy(np.stack(proc_masks, axis=0)).to(device, non_blocking=True).unsqueeze(1).unsqueeze(0).float()
    fmasks_t = torch.from_numpy(np.stack(flow_masks, axis=0)).to(device, non_blocking=True).unsqueeze(1).unsqueeze(0).float()

    with torch.inference_mode():
        if n == 1:
            frames_t = torch.cat([frames_t, frames_t], dim=1)
            masks_t = torch.cat([masks_t, masks_t], dim=1)
            fmasks_t = torch.cat([fmasks_t, fmasks_t], dim=1)
            t_len = 2
        else:
            t_len = n

        vram_gb = _gpu_vram_gb()
        short_len = 64 if (vram_gb >= 12.0 and max(pw, ph) <= 512) else (32 if max(pw, ph) <= 512 else 16)
        with torch.amp.autocast("cuda", dtype=torch.float16):
            if t_len > short_len:
                ff_list, fb_list = [], []
                for f in range(0, t_len, short_len):
                    end_f = min(t_len, f + short_len)
                    seg = frames_t[:, f:end_f] if f == 0 else frames_t[:, f - 1:end_f]
                    fl_f, fl_b = fix_raft(seg, iters=raft_iters)
                    ff_list.append(fl_f)
                    fb_list.append(fl_b)
                gt_flows_bi = (torch.cat(ff_list, dim=1), torch.cat(fb_list, dim=1))
            else:
                gt_flows_bi = fix_raft(frames_t, iters=raft_iters)

        frames_h = frames_t.half()
        masks_h = masks_t.half()
        fmasks_h = fmasks_t.half()
        gt_flows_bi_h = (gt_flows_bi[0].half(), gt_flows_bi[1].half())
        del frames_t, masks_t, fmasks_t, gt_flows_bi

        pred_flows_bi, _ = fix_flow_complete.forward_bidirect_flow(gt_flows_bi_h, fmasks_h)
        pred_flows_bi = fix_flow_complete.combine_flow(gt_flows_bi_h, pred_flows_bi, fmasks_h)
        del gt_flows_bi_h, fmasks_h

        masked_frames = frames_h * (1 - masks_h)
        b, t, _, _, _ = masks_h.size()
        prop_imgs, updated_local_masks = model.img_propagation(masked_frames, pred_flows_bi, masks_h, "nearest")
        updated_frames = frames_h * (1 - masks_h) + prop_imgs.view(b, t, 3, ph, pw) * masks_h
        updated_masks = updated_local_masks.view(b, t, 1, ph, pw)
        del masked_frames, prop_imgs, updated_local_masks

        comp_acc = torch.empty((t_len, 3, ph, pw), device=device, dtype=torch.float32)
        comp_seen = [False] * t_len
        neighbor_stride = max(1, neighbor_length // 2)
        for f in range(0, t_len, neighbor_stride):
            neighbor_ids = [i for i in range(max(0, f - neighbor_stride), min(t_len, f + neighbor_stride + 1))]
            if len(neighbor_ids) < 2 and t_len >= 2:
                neighbor_ids = [max(0, t_len - 2), t_len - 1]
            ref_ids = _get_ref_index(f, neighbor_ids, t_len, ref_stride, -1)
            sel_imgs = updated_frames[:, neighbor_ids + ref_ids]
            sel_masks = masks_h[:, neighbor_ids + ref_ids]
            sel_umasks = updated_masks[:, neighbor_ids + ref_ids]
            sel_flows = (pred_flows_bi[0][:, neighbor_ids[:-1]], pred_flows_bi[1][:, neighbor_ids[:-1]])
            l_t = len(neighbor_ids)

            pred_img = model(sel_imgs, sel_flows, sel_masks, sel_umasks, l_t)
            pred_img = ((pred_img.view(-1, 3, ph, pw).float() + 1.0) * 127.5).clamp_(0, 255)

            for i, idx in enumerate(neighbor_ids):
                if not comp_seen[idx]:
                    comp_acc[idx] = pred_img[i]
                    comp_seen[idx] = True
                else:
                    comp_acc[idx].mul_(0.5).add_(pred_img[i], alpha=0.5)

        comp_np = comp_acc[:n].clamp_(0, 255).byte().permute(0, 2, 3, 1).cpu().numpy()
        del comp_acc, frames_h, masks_h, pred_flows_bi, updated_frames, updated_masks

    out_rois: list[np.ndarray] = []
    for i in range(n):
        pred_bgr = cv2.cvtColor(comp_np[i], cv2.COLOR_RGB2BGR)
        if (pw, ph) != (orig_w, orig_h):
            pred_bgr = cv2.resize(pred_bgr, (orig_w, orig_h), interpolation=cv2.INTER_CUBIC)
        out_rois.append(pred_bgr)
    return out_rois


def _warp_roi_between(curr_gray: np.ndarray, ref_gray: np.ndarray, ref_clean: np.ndarray) -> np.ndarray:
    """Fast half-res Farneback optical flow warp of a ProPainter keyframe onto an adjacent intermediate frame."""
    h, w = curr_gray.shape[:2]
    sw, sh = max(24, w // 2), max(24, h // 2)
    fl_s = cv2.calcOpticalFlowFarneback(
        cv2.resize(curr_gray, (sw, sh)),
        cv2.resize(ref_gray, (sw, sh)),
        None, 0.5, 2, 9, 2, 5, 1.1, 0,
    )
    fl = cv2.resize(fl_s, (w, h)) * 2.0
    gx, gy = np.meshgrid(np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32))
    return cv2.remap(ref_clean, gx + fl[..., 0], gy + fl[..., 1], interpolation=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT_101)


def auto_halo_and_feather(frame_bgr: np.ndarray, raw_mask: np.ndarray) -> tuple[int, int]:
    """Analyze edge gradients and glow/drop-shadow contrast around masked text to pick
    the optimal (dilate_px, feather_px) automatically."""
    if not np.any(raw_mask):
        return 6, 4
    h, w = raw_mask.shape[:2]
    gray = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2GRAY).astype(np.float32)

    # Compare gradient energy in the immediate halo ring (2..9px outside raw text mask)
    # against the clean background ring (12..22px outside raw text mask).
    k_in = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (17, 17))
    k_mid = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (25, 25))
    k_out = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (43, 43))
    halo_ring = (cv2.dilate(raw_mask, k_in) > 127) & (raw_mask <= 127)
    bg_ring = (cv2.dilate(raw_mask, k_out) > 127) & (cv2.dilate(raw_mask, k_mid) <= 127)

    gx = cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3)
    grad = cv2.magnitude(gx, gy)

    halo_e = float(np.mean(grad[halo_ring])) if np.any(halo_ring) else 0.0
    bg_e = float(np.mean(grad[bg_ring])) if np.any(bg_ring) else 1.0
    ratio = halo_e / max(bg_e, 6.0)

    # Also factor in average text box height so big outlined titles get a bit more margin
    num, _, stats, _ = cv2.connectedComponentsWithStats(raw_mask, connectivity=8)
    max_bh = 0
    for i in range(1, num):
        if stats[i, cv2.CC_STAT_AREA] >= 12:
            max_bh = max(max_bh, int(stats[i, cv2.CC_STAT_HEIGHT]))

    # Keep default halo and feather on the lowest possible tight side
    if ratio >= 2.6 or max_bh >= int(h * 0.080):
        dilate_px = 7
        feather_px = 4
    elif ratio >= 1.7 or max_bh >= int(h * 0.050):
        dilate_px = 4
        feather_px = 3
    else:
        dilate_px = 2
        feather_px = 2
    return dilate_px, feather_px


def inpaint_clip(
    frames_bgr: list[np.ndarray],
    raw_masks_u8: list[np.ndarray],
    dilate_px: int = -1,
    neighbor_length: int = 8,
    ref_stride: int = 10,
    raft_iters: int = 8,
    max_long_side: int = 480,
) -> list[np.ndarray]:
    """Run full-frame-context FP16 ProPainter across a temporal clip of BGR frames.

    Full-frame optical flow gives RAFT complete scene/body/hand motion context (zero smearing
    when hands or faces cross behind subtitles), while only the masked pixels are feather-composited
    back onto the 100% untouched native-resolution video.
    """
    n = len(frames_bgr)
    if n == 0:
        return []
    if not any(np.any(m) for m in raw_masks_u8):
        return frames_bgr

    orig_h, orig_w = frames_bgr[0].shape[:2]
    if dilate_px < 0:
        sample_i = next((i for i, m in enumerate(raw_masks_u8) if np.any(m)), 0)
        eff_dilate, eff_feather = auto_halo_and_feather(frames_bgr[sample_i], raw_masks_u8[sample_i])
    else:
        eff_dilate = int(dilate_px)
        eff_feather = max(2, min(5, eff_dilate // 2 + 1))

    native_masks = [_adaptive_dilate(m, eff_dilate) for m in raw_masks_u8]
    active_indices = [i for i in range(n) if np.any(native_masks[i])]
    if not active_indices:
        return frames_bgr

    # Process only the active span (+1 neighbor frame on each side for clean flow), leaving empty frames untouched
    lo = max(0, active_indices[0] - 1)
    hi = min(n, active_indices[-1] + 2)
    try:
        clean_span = _run_propainter_core(
            frames_bgr[lo:hi],
            native_masks[lo:hi],
            neighbor_length=neighbor_length,
            ref_stride=ref_stride,
            raft_iters=raft_iters,
            max_long_side=max_long_side,
        )
    except RuntimeError as e:
        if "out of memory" not in str(e).lower():
            raise
        try:
            import torch
            torch.cuda.empty_cache()
        except Exception:
            pass
        fallback_side = max(320, int(max_long_side * 0.75))
        fallback_neighbors = max(4, neighbor_length - 2)
        print(f"  [!] ProPainter CUDA OOM; retrying with max_long_side={fallback_side}, neighbor_length={fallback_neighbors}...", flush=True)
        clean_span = _run_propainter_core(
            frames_bgr[lo:hi],
            native_masks[lo:hi],
            neighbor_length=fallback_neighbors,
            ref_stride=ref_stride,
            raft_iters=raft_iters,
            max_long_side=fallback_side,
        )

    outputs = list(frames_bgr)

    def _comp(idx: int):
        pred = clean_span[idx - lo]
        return idx, _feather_composite(frames_bgr[idx], pred, native_masks[idx], feather_px=eff_feather)

    if len(active_indices) >= 8:
        with ThreadPoolExecutor(max_workers=min(8, os.cpu_count() or 4)) as ex:
            for idx, comp_fr in ex.map(_comp, active_indices):
                outputs[idx] = comp_fr
    else:
        for idx in active_indices:
            _, comp_fr = _comp(idx)
            outputs[idx] = comp_fr

    return outputs
