"""Automated smoke tests for GhostEraser standalone server, downloader, and platform settings."""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

# Use an isolated temporary data folder so tests never touch real data
_tmp = tempfile.TemporaryDirectory(prefix="ghosteraser_test_")
os.environ["GHOSTERASER_DATA"] = _tmp.name

from fastapi.testclient import TestClient

from ghosteraser import downloader, server


def run_tests():
    client = TestClient(server.app)

    # 1. Status endpoint
    r = client.get("/api/status")
    assert r.status_code == 200, r.text
    st = r.json()
    assert st["app"] == "GhostEraser"
    assert st["version"] == "0.1.0"
    assert "hardware" in st and "models" in st and "ffmpeg" in st
    print("[PASS] /api/status")

    # 2. SPA routes serve HTML
    for route in ("/", "/downloader", "/settings", "/editor/demo123"):
        rr = client.get(route)
        assert rr.status_code == 200, f"{route} -> {rr.status_code}"
        assert "GhostEraser" in rr.text
    print("[PASS] SPA routes (/, /downloader, /settings, /editor/*)")

    # 3. URL & platform extraction (including Chinese share captions)
    cases = [
        ("3.89 复制打开抖音，看看作品 https://v.douyin.com/iRNBho6u/ 复制此链接", "douyin", "https://v.douyin.com/iRNBho6u/"),
        ("小红书分享 http://xhslink.com/a/abc123XYZ，打开查看！", "rednote", "http://xhslink.com/a/abc123XYZ"),
        ("快手视频 https://v.kuaishou.com/9xK2Lp 复制口令", "kuaishou", "https://v.kuaishou.com/9xK2Lp"),
        ("【B站】https://b23.tv/BV1xx411c7mD 快来看看", "bilibili", "https://b23.tv/BV1xx411c7mD"),
        ("https://youtu.be/dQw4w9WgXcQ", "youtube", "https://youtu.be/dQw4w9WgXcQ"),
        ("https://www.instagram.com/reel/C8xYz123/", "instagram", "https://www.instagram.com/reel/C8xYz123/"),
        ("https://vt.tiktok.com/ZS2abc123/", "tiktok", "https://vt.tiktok.com/ZS2abc123/"),
    ]
    for raw, exp_pid, exp_url in cases:
        parsed = downloader.parse_input(raw)
        assert parsed["valid"], f"Failed to parse: {raw}"
        assert parsed["platform"] == exp_pid, f"Expected {exp_pid}, got {parsed['platform']} for {raw}"
        assert parsed["url"] == exp_url, f"Expected {exp_url}, got {parsed['url']}"
        rp = client.post("/api/downloads/parse", json={"text": raw})
        assert rp.status_code == 200 and rp.json()["platform"] == exp_pid
    print("[PASS] URL & Chinese share caption parser (all 7 platforms)")

    # 4. Per-platform settings CRUD + cookie save/clear + API key masking
    rp = client.get("/api/settings/platforms")
    assert rp.status_code == 200
    pids = {p["id"] for p in rp.json()["platforms"]}
    assert pids == {"youtube", "instagram", "tiktok", "rednote", "douyin", "kuaishou", "bilibili"}

    # Save RedNote cookies
    sample_ck = ".xiaohongshu.com\tTRUE\t/\tTRUE\t1999999999\tweb_session\tabc123\n"
    rc = client.post("/api/settings/platforms/rednote/cookies", json={"content": sample_ck})
    assert rc.status_code == 200, rc.text
    rn = rc.json()["platform"]
    assert rn["mode"] == "cookies" and rn["has_cookies"] is True and rn["cookie_lines"] == 1

    # Clear RedNote cookies
    rd = client.delete("/api/settings/platforms/rednote/cookies")
    assert rd.status_code == 200
    assert rd.json()["platform"]["has_cookies"] is False and rd.json()["platform"]["mode"] == "auto"

    # Save Douyin Extractor API & verify key masking
    ra = client.put(
        "/api/settings/platforms/douyin",
        json={"mode": "api", "api_url": "https://api.example.com/resolve", "api_key": "secret_key_9876"},
    )
    assert ra.status_code == 200, ra.text
    dy = ra.json()["platform"]
    assert dy["mode"] == "api" and dy["api_key_set"] is True and dy["api_key_masked"] == "****9876"
    assert "secret_key_9876" not in ra.text
    # Reset Douyin back to auto
    client.put("/api/settings/platforms/douyin", json={"mode": "auto", "clear_api_key": True})
    print("[PASS] Platform settings CRUD, cookie save/clear, and API key masking")

    # 5. Text Remover list & Downloads list
    assert client.get("/api/textremove").status_code == 200
    assert client.get("/api/downloads").status_code == 200
    # Invalid download input rejected cleanly
    assert client.post("/api/downloads", json={"text": "no link here"}).status_code == 400
    print("[PASS] /api/textremove and /api/downloads endpoints")

    print("\nALL TESTS PASSED")
    _tmp.cleanup()


if __name__ == "__main__":
    run_tests()
