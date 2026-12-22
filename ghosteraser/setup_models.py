"""Pre-download and verify GhostEraser AI models (LaMa + ProPainter).

Usage:
    python -m ghosteraser.setup_models
"""
from __future__ import annotations

from . import propainter_engine, textremove


def main():
    print("[+] Verifying GhostEraser LaMa model...", flush=True)
    try:
        if textremove.lama_ready():
            p = textremove.LAMA_PT_PATH if textremove._has_torch_cuda() else textremove.LAMA_PATH
            print("  LaMa ready:", p, flush=True)
        else:
            p = textremove.ensure_lama(start=True)
            print("  LaMa downloaded:", p, flush=True)
    except Exception as e:
        print("  [!] LaMa warning:", e, flush=True)

    print("[+] Verifying ProPainter video inpainting models...", flush=True)
    try:
        if propainter_engine.ready():
            print("  ProPainter weights ready:", propainter_engine.WEIGHTS_DIR, flush=True)
        else:
            propainter_engine.ensure_weights(start=True)
            print("  ProPainter downloaded:", propainter_engine.WEIGHTS_DIR, flush=True)
    except Exception as e:
        print("  [!] ProPainter warning:", e, flush=True)


if __name__ == "__main__":
    main()
