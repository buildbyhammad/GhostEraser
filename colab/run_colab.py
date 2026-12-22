"""GhostEraser Google Colab GPU launcher (1-cell setup).

Usage in a Google Colab cell:
    !if [ -d /content/GhostEraser/.git ]; then git -C /content/GhostEraser pull --ff-only; else git clone https://github.com/buildbyhammad/GhostEraser.git /content/GhostEraser; fi
    %run /content/GhostEraser/colab/run_colab.py

(`!python /content/GhostEraser/colab/run_colab.py` also works and provides an `lhr.life` HTTPS link.)
"""
from __future__ import annotations

import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PORT = int(os.environ.get("GHOSTERASER_PORT", "8766"))
CF_BIN = Path("/usr/local/bin/cloudflared")
CF_URL = "https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-amd64"


def run(cmd: list[str], check: bool = True):
    print(f"  $ {' '.join(cmd)}", flush=True)
    return subprocess.run(cmd, check=check)


def ensure_ffmpeg():
    if shutil.which("ffmpeg"):
        return
    print("\n[+] Installing ffmpeg...", flush=True)
    run(["apt-get", "update", "-qq"], check=False)
    run(["apt-get", "install", "-y", "-qq", "ffmpeg"], check=False)


def ensure_cloudflared() -> str:
    if CF_BIN.is_file() or shutil.which("cloudflared"):
        return shutil.which("cloudflared") or str(CF_BIN)
    print("\n[+] Downloading cloudflared (free HTTPS tunnel, no account needed)...", flush=True)
    urllib.request.urlretrieve(CF_URL, str(CF_BIN))
    os.chmod(str(CF_BIN), 0o755)
    return str(CF_BIN)


def _ort_healthy() -> bool:
    r = subprocess.run(
        [sys.executable, "-c", "import onnxruntime as o; assert hasattr(o, 'GraphOptimizationLevel')"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return r.returncode == 0


def _ort_has_cuda() -> bool:
    r = subprocess.run(
        [sys.executable, "-c", "import onnxruntime as o; assert 'CUDAExecutionProvider' in o.get_available_providers()"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return r.returncode == 0


def install_deps():
    ver = (ROOT / "VERSION").read_text(encoding="utf-8").strip() if (ROOT / "VERSION").is_file() else "0.1.0"
    marker = ROOT / ".colab_deps_ok"
    if marker.is_file() and marker.read_text(encoding="utf-8").strip() == ver and _ort_healthy():
        print(f"[+] Dependencies already up to date (v{ver}).", flush=True)
        return
    print(f"\n[+] Installing GhostEraser v{ver} packages...", flush=True)
    run([sys.executable, "-m", "pip", "install", "-q", "-r", str(ROOT / "requirements.txt")])
    has_gpu = (
        shutil.which("nvidia-smi") is not None
        and subprocess.run(["nvidia-smi"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0
    )
    if has_gpu:
        if _ort_has_cuda():
            print("[+] CUDA ONNX runtime already active.", flush=True)
        else:
            print("[+] NVIDIA GPU detected! Enabling CUDA ONNX runtime for faster detection & inpainting...", flush=True)
            run([sys.executable, "-m", "pip", "uninstall", "-y", "-q", "onnxruntime", "onnxruntime-gpu"], check=False)
            run([sys.executable, "-m", "pip", "install", "-q", "--no-deps", "onnxruntime-gpu"], check=False)
            if not _ort_healthy():
                run([sys.executable, "-m", "pip", "install", "-q", "--force-reinstall", "onnxruntime-gpu"], check=False)
            if not _ort_healthy():
                print("[!] Falling back cleanly to standard onnxruntime...", flush=True)
                run([sys.executable, "-m", "pip", "uninstall", "-y", "-q", "onnxruntime-gpu", "onnxruntime"], check=False)
                run([sys.executable, "-m", "pip", "install", "-q", "--force-reinstall", "onnxruntime"])
    else:
        print("[i] No GPU detected (Tip: Runtime -> Change runtime type -> T4 GPU for faster processing).", flush=True)
    marker.write_text(ver, encoding="utf-8")


def _drain_stream(stream):
    try:
        for _ in stream:
            pass
    except Exception:
        pass


def get_colab_proxy_url() -> str:
    """Return Google Colab's native HTTPS proxy URL when running inside the Colab kernel."""
    try:
        from google.colab import output as colab_output  # type: ignore[import-not-found]
        url = colab_output.eval_js(f"google.colab.kernel.proxyPort({PORT})")
        return str(url or "").rstrip("/")
    except Exception:
        return ""


def start_localhost_run() -> tuple[subprocess.Popen, str] | None:
    """Open a free SSH reverse tunnel via localhost.run (*.lhr.life, no account needed)."""
    ssh_bin = shutil.which("ssh")
    if not ssh_bin:
        return None
    proc = subprocess.Popen(
        [
            ssh_bin, "-T",
            "-o", "StrictHostKeyChecking=no",
            "-o", "UserKnownHostsFile=/dev/null",
            "-o", "ServerAliveInterval=30",
            "-o", "ExitOnForwardFailure=yes",
            "-R", f"80:127.0.0.1:{PORT}",
            "nokey@localhost.run",
        ],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
    )
    url = ""
    deadline = time.time() + 20
    assert proc.stdout is not None
    while time.time() < deadline:
        line = proc.stdout.readline()
        if not line:
            if proc.poll() is not None:
                break
            time.sleep(0.1)
            continue
        m = re.search(r"https://[a-z0-9\-]+\.lhr\.life", line)
        if m:
            url = m.group(0)
            break
    if not url:
        proc.kill()
        return None
    threading.Thread(target=_drain_stream, args=(proc.stdout,), daemon=True, name="lhr-drain").start()
    return proc, url


def start_tunnel(cf_path: str) -> tuple[subprocess.Popen, str]:
    print("\n[+] Opening public HTTPS tunnel to GhostEraser...", flush=True)
    proc = subprocess.Popen(
        [cf_path, "tunnel", "--no-autoupdate", "--protocol", "http2", "--url", f"http://127.0.0.1:{PORT}"],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
    )
    url = ""
    deadline = time.time() + 45
    assert proc.stdout is not None
    while time.time() < deadline:
        line = proc.stdout.readline()
        if not line:
            if proc.poll() is not None:
                break
            time.sleep(0.1)
            continue
        m = re.search(r"https://[a-z0-9\-]+\.trycloudflare\.com", line)
        if m:
            url = m.group(0)
            break
    if not url:
        proc.kill()
        raise RuntimeError("Could not get a Cloudflare tunnel URL. Please re-run the cell.")

    # Wait briefly for cloudflared to register its edge connection so the tunnel is live
    reg_deadline = time.time() + 15
    while time.time() < reg_deadline:
        if proc.poll() is not None:
            raise RuntimeError("Cloudflare tunnel exited unexpectedly. Please re-run the cell.")
        line = proc.stdout.readline()
        if not line:
            time.sleep(0.1)
            continue
        if "registered" in line.lower():
            break

    # Keep draining stdout in the background so cloudflared never stalls on a full pipe buffer
    threading.Thread(target=_drain_stream, args=(proc.stdout,), daemon=True, name="cf-drain").start()

    # Wait for DNS propagation before displaying the link (prevents early NXDOMAIN caching)
    host = urllib.parse.urlparse(url).hostname or ""
    if host:
        dns_deadline = time.time() + 15
        while time.time() < dns_deadline:
            try:
                socket.getaddrinfo(host, 443)
                break
            except OSError:
                time.sleep(0.5)

    return proc, url


def main():
    os.chdir(str(ROOT))
    ver = (ROOT / "VERSION").read_text(encoding="utf-8").strip() if (ROOT / "VERSION").is_file() else "0.1.0"
    print("\n==============================================", flush=True)
    print(f"  GhostEraser v{ver} - Google Colab Launcher", flush=True)
    print("==============================================\n", flush=True)

    ensure_ffmpeg()
    cf_path = ensure_cloudflared()
    install_deps()
    print("\n[+] Downloading and verifying AI models...", flush=True)
    run([sys.executable, "-m", "ghosteraser.setup_models"])

    tunnel_procs: list[subprocess.Popen] = []
    links: list[tuple[str, str]] = []

    colab_url = get_colab_proxy_url()
    if colab_url:
        links.append(("Colab Direct HTTPS", colab_url))

    print("\n[+] Opening public HTTPS tunnels to GhostEraser...", flush=True)
    lhr = start_localhost_run()
    if lhr is not None:
        lhr_proc, lhr_url = lhr
        tunnel_procs.append(lhr_proc)
        links.append(("Public HTTPS (lhr.life)", lhr_url))

    try:
        cf_proc, cf_url = start_tunnel(cf_path)
        tunnel_procs.append(cf_proc)
        links.append(("Backup HTTPS (trycloudflare)", cf_url))
    except Exception as e:
        print(f"  [i] Cloudflare backup tunnel skipped: {e}", flush=True)

    if not links:
        raise RuntimeError("Could not open any public HTTPS tunnel. Please re-run the cell.")

    public_url = links[0][1]

    env = os.environ.copy()
    env.setdefault("GHOSTERASER_HOST", "0.0.0.0")
    env.setdefault("GHOSTERASER_PORT", str(PORT))
    env.setdefault("PYTORCH_CUDA_ALLOC_CONF", "expandable_segments:True")
    env["GHOSTERASER_PUBLIC_URL"] = public_url

    try:
        sys.path.insert(0, str(ROOT))
        import torch
        from ghosteraser import propainter_engine, textremove

        if torch.cuda.is_available():
            gpu_name = torch.cuda.get_device_name(0)
            vram_gb = propainter_engine._gpu_vram_gb()
            pp_ok = propainter_engine.available()
            nvenc_ok = textremove._has_nvenc()
            print(
                f"[+] GPU Engine: {gpu_name} ({vram_gb:.1f} GB VRAM) | "
                f"ProPainter FP16: {'ON' if pp_ok else 'OFF'} | "
                f"NVENC: {'ON' if nvenc_ok else 'OFF (libx264 veryfast)'}",
                flush=True,
            )
    except Exception:
        pass

    print("\n" + "=" * 62, flush=True)
    print("  GHOSTERASER IS READY! CLICK THE RECOMMENDED LINK BELOW:", flush=True)
    print(f"  >>>  {links[0][1]}  <<<", flush=True)
    for label, url in links[1:]:
        print(f"  - {label}: {url}", flush=True)
    print("=" * 62 + "\n", flush=True)

    try:
        subprocess.run([sys.executable, "-m", "ghosteraser.server"], cwd=str(ROOT), env=env)
    except KeyboardInterrupt:
        print("\nStopping GhostEraser...", flush=True)
    finally:
        for tp in tunnel_procs:
            try:
                tp.terminate()
            except Exception:
                pass


if __name__ == "__main__":
    main()
