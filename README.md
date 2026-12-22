# GhostEraser

Standalone AI video text, subtitle, and watermark remover paired with a multi-platform video downloader.

## What is included

- **Text Remover NLE (`/`)**: Frame-accurate timeline editor with auto-detection, manual box drawing, multi-row drag select, video trimming, markers, before/after comparison slider, and a fixed-height mobile layout.
- **Multi-Platform Downloader (`/downloader`)**: Download videos or MP3 audio from YouTube, Instagram, TikTok, RedNote (Xiaohongshu), Douyin, Kuaishou, and Bilibili. Paste plain URLs or full Chinese share captions and send finished downloads straight into GhostEraser in one click.
- **Per-Platform Cookie & Session Settings (`/settings`)**: Choose `Auto` (zero cookies), `Browser Session` (`edge`, `firefox`, `chrome`, `brave`), `Cookies.txt` (paste or upload), or an optional `Extractor API` independently for each platform.

## Run locally (Windows)

```powershell
.\install.ps1
.\start.bat
```

Open `http://127.0.0.1:8766`.

Requirements: Python 3.10+ and `ffmpeg` in your `PATH`.

## Run on Google Colab (1-Cell GPU)

Open `colab/GhostEraser_Colab.ipynb` in Colab (select **Runtime -> Change runtime type -> T4 GPU**), or run this single cell:

```python
!if [ -d /content/GhostEraser/.git ]; then git -C /content/GhostEraser pull --ff-only; else git clone https://github.com/buildbyhammad/GhostEraser.git /content/GhostEraser; fi
!python /content/GhostEraser/colab/run_colab.py
```

Click the generated `https://....trycloudflare.com` URL when it prints.

## Run tests

```powershell
python tests/test_ghosteraser.py
```

## Notes on platform cookies

Public videos on YouTube, TikTok, and Bilibili often work in `Auto` mode without cookies. Chinese apps (Douyin, RedNote, Kuaishou) and Instagram frequently require login cookies exported in Netscape `cookies.txt` format (or an Extractor API endpoint configured in **Settings**). Cookie files and API keys stay strictly inside `data/` and are ignored by Git.
