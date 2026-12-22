/* GhostEraser v0.1.0 - Standalone SPA Frontend */
"use strict";

const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];

function esc(s) {
  return String(s ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function fmt(sec) {
  const s = Math.max(0, Number(sec) || 0);
  const m = Math.floor(s / 60);
  const r = Math.floor(s % 60);
  return `${m}:${String(r).padStart(2, "0")}`;
}

function fmtBytes(b) {
  const n = Number(b) || 0;
  if (n <= 0) return "";
  if (n >= 1024 * 1024 * 1024) return (n / (1024 * 1024 * 1024)).toFixed(2) + " GB";
  if (n >= 1024 * 1024) return (n / (1024 * 1024)).toFixed(1) + " MB";
  return Math.max(1, Math.round(n / 1024)) + " KB";
}

function trFmtTc(sec) {
  const s = Math.max(0, Number(sec) || 0);
  const m = Math.floor(s / 60);
  const r = s - m * 60;
  return `${String(m).padStart(2, "0")}:${r < 10 ? "0" : ""}${r.toFixed(2)}`;
}

const ICONS = {
  eraser: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="m7 21-4.3-4.3a1 1 0 0 1 0-1.4l9.6-9.6a1 1 0 0 1 1.4 0l5.6 5.6a1 1 0 0 1 0 1.4L13 21"/><path d="M22 21H7"/><path d="m5 11 9 9"/></svg>`,
  download: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="7 10 12 15 17 10"/><line x1="12" y1="15" x2="12" y2="3"/></svg>`,
  settings: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09a1.65 1.65 0 0 0-1-1.51 1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09a1.65 1.65 0 0 0 1.51-1 1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9c.2.6.78 1 1.42 1H21a2 2 0 1 1 0 4h-.09c-.64 0-1.22.4-1.42 1z"/></svg>`,
  up: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="17 8 12 3 7 8"/><line x1="12" y1="3" x2="12" y2="15"/></svg>`,
  plus: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><line x1="12" y1="5" x2="12" y2="19"/><line x1="5" y1="12" x2="19" y2="12"/></svg>`,
  trash: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="3 6 5 6 21 6"/><path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6"/><path d="M10 11v6"/><path d="M14 11v6"/><path d="M9 6V4h6v2"/></svg>`,
  eye: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z"/><circle cx="12" cy="12" r="3"/></svg>`,
  sparkles: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="m12 3 1.9 5.8a2 2 0 0 0 1.3 1.3L21 12l-5.8 1.9a2 2 0 0 0-1.3 1.3L12 21l-1.9-5.8a2 2 0 0 0-1.3-1.3L3 12l5.8-1.9a2 2 0 0 0 1.3-1.3Z"/></svg>`,
  stop: `<svg viewBox="0 0 24 24" fill="currentColor"><rect x="6" y="6" width="12" height="12" rx="2"/></svg>`,
  play: `<svg viewBox="0 0 24 24" fill="currentColor"><polygon points="6 4 20 12 6 20 6 4"/></svg>`,
  pause: `<svg viewBox="0 0 24 24" fill="currentColor"><rect x="6" y="4" width="4" height="16" rx="1"/><rect x="14" y="4" width="4" height="16" rx="1"/></svg>`,
  check: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"><polyline points="20 6 9 17 4 12"/></svg>`,
  film: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="2" y="4" width="20" height="16" rx="2"/><line x1="7" y1="4" x2="7" y2="20"/><line x1="17" y1="4" x2="17" y2="20"/><line x1="2" y1="12" x2="22" y2="12"/></svg>`,
  sliders: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><line x1="4" y1="21" x2="4" y2="14"/><line x1="4" y1="10" x2="4" y2="3"/><line x1="12" y1="21" x2="12" y2="12"/><line x1="12" y1="8" x2="12" y2="3"/><line x1="20" y1="21" x2="20" y2="16"/><line x1="20" y1="12" x2="20" y2="3"/><line x1="1" y1="14" x2="7" y2="14"/><line x1="9" y1="8" x2="15" y2="8"/><line x1="17" y1="16" x2="23" y2="16"/></svg>`,
  folder: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z"/></svg>`,
  link: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M10 13a5 5 0 0 0 7.54.54l3-3a5 5 0 0 0-7.07-7.07l-1.72 1.71"/><path d="M14 11a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.71-1.71"/></svg>`,
  cookie: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 2a10 10 0 1 0 10 10 4 4 0 0 1-5-5 4 4 0 0 1-5-5"/><circle cx="8.5" cy="8.5" r="0.5" fill="currentColor"/><circle cx="11" cy="14" r="0.5" fill="currentColor"/><circle cx="15.5" cy="15.5" r="0.5" fill="currentColor"/></svg>`,
};
const ic = name => ICONS[name] || "";

function toast(msg, kind = "") {
  const wrap = $("#geToasts");
  if (!wrap) return;
  const el = document.createElement("div");
  el.className = `ge-toast ${kind}`;
  el.textContent = msg;
  wrap.appendChild(el);
  setTimeout(() => { el.remove(); }, 3400);
}

let _confirmResolve = null;
function confirmAsk(title, body, okLabel = "Delete") {
  const dlg = $("#geConfirmDlg");
  $("#geConfirmTitle").textContent = title;
  $("#geConfirmBody").textContent = body;
  $("#geConfirmOk").textContent = okLabel;
  dlg.showModal();
  return new Promise(res => { _confirmResolve = res; });
}

async function api(url, opts = {}) {
  const r = await fetch(url, opts);
  let data = null;
  try { data = await r.json(); } catch {}
  if (!r.ok) {
    throw new Error((data && (data.detail || data.error)) || `Request failed (${r.status})`);
  }
  return data;
}

async function sendJson(url, body = {}, method = "POST") {
  return api(url, {
    method,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

/* ============================================================ App State */
const S = {
  view: "eraser",
  status: null,
  downloads: [],
  platforms: [],
};

const DL = {
  rawText: "",
  quality: "best",
  parsed: null,
  platformFilter: "",
  submitting: false,
  pollTimer: null,
};

const TR = {
  items: [], activeId: null, model: null, boxes: [], selId: null, selIds: new Set(),
  mode: "hybrid", dilate: 2, viewKind: "input", compare: null,
  detecting: false, previewing: false, uploading: false, pollTimer: null,
  markers: [], zoom: 1, tlFilter: "", curTime: 0, mobTab: "timeline",
  leftW: 252, rightW: 290, tlH: 230, trimStart: 0, trimEnd: 0,
};

function trActive() { return TR.items.find(x => x.id === TR.activeId) || null; }
function trLoadMarkers(tid) {
  try {
    const arr = JSON.parse(localStorage.getItem("ge_mk_" + tid) || "[]");
    TR.markers = Array.isArray(arr) ? arr : [];
  } catch { TR.markers = []; }
}
function trSaveMarkers(tid) {
  if (!tid) return;
  try { localStorage.setItem("ge_mk_" + tid, JSON.stringify(TR.markers)); } catch {}
}

/* ============================================================ Router */
function routeFromPath() {
  const p = location.pathname;
  if (p.startsWith("/downloader")) return { view: "downloader", tid: null };
  if (p.startsWith("/settings")) return { view: "settings", tid: null };
  const m = p.match(/^\/editor\/([^/]+)/);
  if (m) return { view: "eraser", tid: decodeURIComponent(m[1]) };
  return { view: "eraser", tid: null };
}

function go(view, tid = null, replace = false) {
  S.view = view;
  let path = "/";
  if (view === "downloader") path = "/downloader";
  else if (view === "settings") path = "/settings";
  else if (tid) path = `/editor/${encodeURIComponent(tid)}`;
  if (location.pathname !== path) {
    history[replace ? "replaceState" : "pushState"]({}, "", path);
  }
  $$(".ge-nav-link").forEach(a => a.classList.toggle("on", a.dataset.nav === view));
  $("#view-eraser").hidden = view !== "eraser";
  $("#view-downloader").hidden = view !== "downloader";
  $("#view-settings").hidden = view !== "settings";
  document.body.classList.toggle("tr-editor", view === "eraser" && !!tid);

  if (view === "eraser") {
    TR.activeId = tid;
    loadEraser(tid);
  } else if (view === "downloader") {
    loadDownloader();
  } else if (view === "settings") {
    loadSettings();
  }
}

/* ============================================================ Status */
async function refreshStatus() {
  try {
    S.status = await api("/api/status");
    const ver = $("#geVer");
    if (ver) ver.textContent = "v" + (S.status.version || "0.1.0");
    const pill = $("#geHwPill");
    if (pill && S.status.hardware) {
      pill.textContent = S.status.hardware.label || "CPU";
      pill.classList.toggle("ok", !!(S.status.hardware.has_gpu || S.status.hardware.has_npu));
      const detail = [S.status.hardware.gpu_name, S.status.hardware.npu_name].filter(Boolean).join(" + ") || "CPU mode";
      pill.title = detail;
    }
  } catch {}
}

/* ============================================================ View 1: Text Remover */
async function loadEraser(selectId) {
  try {
    const [trRes, dlRes] = await Promise.all([
      api("/api/textremove"),
      api("/api/downloads").catch(() => ({ items: [] })),
    ]);
    TR.items = trRes.items || [];
    TR.model = trRes.model || null;
    S.downloads = dlRes.items || [];
    if (selectId && TR.items.some(x => x.id === selectId)) TR.activeId = selectId;
    else if (selectId && !TR.items.some(x => x.id === selectId)) TR.activeId = null;
    const cur = trActive();
    if (cur) {
      TR.boxes = (cur.boxes || []).map(b => ({ ...b }));
      TR.mode = cur.mode || "hybrid";
      TR.dilate = cur.dilate !== undefined && cur.dilate !== null ? Number(cur.dilate) : 2;
      TR.trimStart = Number(cur.trim_start || 0);
      TR.trimEnd = Number(cur.trim_end || cur.duration || 0);
      TR.selIds = new Set();
      trLoadMarkers(cur.id);
      if (cur.status === "done" && cur.has_output && selectId) TR.viewKind = "output";
    }
  } catch (e) { toast(e.message, "bad"); }
  document.body.classList.toggle("tr-editor", S.view === "eraser" && !!trActive());
  drawEraser();
  trEnsurePoll();
}

function trEnsurePoll() {
  if (TR.pollTimer) { clearTimeout(TR.pollTimer); TR.pollTimer = null; }
  const busy = TR.items.some(x => x.status === "running") || TR.model?.doing;
  if (S.view === "eraser" && busy) {
    TR.pollTimer = setTimeout(async () => {
      try {
        const r = await api("/api/textremove");
        const prev = trActive();
        TR.items = r.items || [];
        TR.model = r.model || null;
        const next = trActive();
        if (next && prev && prev.status === "running" && next.status === "done" && next.has_output) {
          TR.viewKind = "output";
          toast("Text removed. Preview or download your clean video.", "ok");
        }
        drawEraser(true);
      } catch {}
      trEnsurePoll();
    }, 1000);
  }
}

async function trUploadFile(file) {
  if (!file) return;
  TR.uploading = true;
  drawEraser();
  try {
    const fd = new FormData();
    fd.append("file", file);
    const item = await api("/api/textremove/upload", { method: "POST", body: fd });
    TR.uploading = false;
    TR.compare = null;
    TR.viewKind = "input";
    TR.selId = null;
    go("eraser", item.id);
    toast("Video loaded. Click Auto-detect or drag a box on the frame.", "ok");
  } catch (e) {
    TR.uploading = false;
    drawEraser();
    toast(e.message, "bad");
  }
}

function trUpdatePlayhead(t) {
  const cur = trActive();
  const dur = Math.max(0.1, ($("#trVid")?.duration || cur?.duration || 1));
  const clamped = Math.max(0, Math.min(dur, Number(t) || 0));
  TR.curTime = clamped;
  const ph = $("#trPlayhead");
  if (ph) ph.style.left = (clamped / dur) * 100 + "%";
  const tc = $("#trTime");
  if (tc) tc.innerHTML = `${trFmtTc(clamped)} <span>/ ${trFmtTc(dur)}</span>`;
  renderTrBoxes();
}

function drawEraser(onlyProgress = false) {
  const root = $("#view-eraser");
  if (!root || S.view !== "eraser") return;
  const cur = trActive();
  document.body.classList.toggle("tr-editor", !!cur);

  if (onlyProgress && cur && $("#trProgBox")) {
    if (cur.status === "running") {
      $("#trProgBox").innerHTML = `<span class="tr-tb-prog">${cur.progress || 1}% · ${esc(cur.message || "Processing...")}</span>`;
      return;
    }
  }

  if (!cur) {
    const readyDls = S.downloads.filter(x => x.status === "done" && !x.is_audio).slice(0, 6);
    root.innerHTML = `
      <div class="tr-shell tr-landing">
        <div class="ge-page">
          <div class="ge-page-head">
            <div class="ge-page-title">
              <span class="ge-page-dot"></span>
              <div>
                <h1>Text Remover</h1>
                <p>Frame-accurate AI text, subtitle, and watermark removal</p>
              </div>
            </div>
            <div class="row">
              <button type="button" class="btn sm" data-act="nav" data-v="downloader">${ic("download")}<span>Download from link</span></button>
              <button type="button" class="btn sm primary" data-act="tr-pick">${ic("up")}<span>Upload video</span></button>
            </div>
          </div>

          <div class="tr-drop" id="trDrop">
            <input type="file" id="trFile" accept="video/*,.mp4,.mov,.mkv,.webm" hidden>
            <div class="tr-drop-icon">${ic("eraser")}</div>
            <h2>${TR.uploading ? "Uploading video..." : "Drop a video to remove text"}</h2>
            <p>Drag in any MP4, MOV, MKV, or WebM file, or import a video downloaded from YouTube, Instagram, TikTok, RedNote, Douyin, Kuaishou, or Bilibili.</p>
            <div class="row" style="justify-content:center;flex-wrap:wrap;gap:10px">
              <button type="button" class="btn primary" data-act="tr-pick" ${TR.uploading ? "disabled" : ""}>${ic("up")}<span>${TR.uploading ? "Uploading..." : "Upload video"}</span></button>
              <button type="button" class="btn" data-act="nav" data-v="downloader">${ic("link")}<span>Download from link</span></button>
            </div>
            <div class="tr-drop-meta">ProPainter + LaMa inpainting · Tight margins · Hardware accelerated</div>
          </div>

          <div class="tr-steps">
            <div class="tr-step">
              <span class="tr-step-num">01</span>
              <div><b>Upload or download</b><span>Drop a local clip or fetch from 7 supported platforms in one paste.</span></div>
            </div>
            <div class="tr-step">
              <span class="tr-step-num">02</span>
              <div><b>Detect or draw masks</b><span>Auto-detect captions and logos, or drag timed mask bars on the timeline.</span></div>
            </div>
            <div class="tr-step">
              <span class="tr-step-num">03</span>
              <div><b>Clean and export</b><span>Preview before/after frames and export clean video with original audio.</span></div>
            </div>
          </div>

          ${TR.items.length ? `
            <div class="ge-card">
              <div class="ge-card-head">
                <div><h2>Recent projects</h2><p>Click any project to reopen its timeline workspace.</p></div>
                <span class="st-chip">${TR.items.length}</span>
              </div>
              <div class="tr-hist">
                ${TR.items.map(it => `
                  <div class="tr-hcard" data-act="tr-select" data-id="${esc(it.id)}">
                    <div class="tr-hthumb">${it.thumb_url ? `<img src="${it.thumb_url}" alt="">` : "No preview"}</div>
                    <div class="tr-hmeta">
                      <div style="min-width:0">
                        <b>${esc(it.name)}</b>
                        <small>${it.status === "done" ? "Cleaned" : it.status === "running" ? `${it.progress}%` : fmt(it.duration)}</small>
                      </div>
                      <button type="button" class="btn sm ghost" style="padding:4px;height:26px" data-act="tr-del" data-id="${esc(it.id)}" title="Delete">${ic("trash")}</button>
                    </div>
                  </div>
                `).join("")}
              </div>
            </div>
          ` : ""}

          ${readyDls.length ? `
            <div class="ge-card">
              <div class="ge-card-head">
                <div><h2>Downloaded videos</h2><p>Send any downloaded video straight into GhostEraser.</p></div>
                <button type="button" class="btn sm" data-act="nav" data-v="downloader">Open Downloader</button>
              </div>
              <div class="tr-hist">
                ${readyDls.map(d => `
                  <div class="tr-hcard" data-act="dl-to-eraser" data-id="${esc(d.id)}">
                    <div class="tr-hthumb">${d.has_thumb ? `<img src="/api/downloads/${esc(d.id)}/thumb" alt="">` : esc(d.platform_name)}</div>
                    <div class="tr-hmeta">
                      <div style="min-width:0">
                        <b>${esc(d.title)}</b>
                        <small>${esc(d.platform_name)} · Clean in GhostEraser</small>
                      </div>
                    </div>
                  </div>
                `).join("")}
              </div>
            </div>
          ` : ""}
        </div>
      </div>
    `;
    trBindDrop();
    return;
  }

  // Opened NLE Editor
  const running = cur.status === "running";
  const showCompare = TR.viewKind === "compare" && TR.compare;
  const videoSrc = TR.viewKind === "output" && cur.has_output
    ? `${cur.output_url}?v=${Math.floor((cur.created || 1) * 10)}`
    : cur.input_url;

  const prevVid = $("#trVid");
  const reuseVid = (!showCompare && prevVid && prevVid.dataset.srcKey === videoSrc) ? prevVid : null;
  if (reuseVid) {
    TR.curTime = reuseVid.currentTime || TR.curTime || 0;
    reuseVid.remove();
  }

  const dur = Math.max(0.1, Number(cur.duration) || 1);
  const selBox = TR.boxes.find(b => b.id === TR.selId) || null;
  const flt = (TR.tlFilter || "").trim().toLowerCase();
  const visibleBoxes = flt ? TR.boxes.filter((b, i) => (b.label || `Box ${i + 1}`).toLowerCase().includes(flt)) : TR.boxes;

  const tickCount = Math.min(24, Math.max(5, Math.round(8 * TR.zoom)));
  const ticksHtml = Array.from({ length: tickCount + 1 }, (_, i) => {
    const pct = (i / tickCount) * 100;
    const sec = (i / tickCount) * dur;
    return `<span class="tr-tl-tick" style="left:${pct.toFixed(2)}%">${fmt(sec)}</span>`;
  }).join("");

  const markersHtml = TR.markers.map(mk => {
    const pct = Math.max(0, Math.min(100, (mk.t / dur) * 100));
    return `<div class="tr-tl-marker" style="left:${pct.toFixed(2)}%" data-act="tr-mk-jump" data-mk-id="${esc(mk.id)}" data-id="${esc(mk.id)}" title="${esc(mk.label)} (${trFmtTc(mk.t)})"></div>`;
  }).join("");

  const markerLinesHtml = TR.markers.map(mk => {
    const pct = Math.max(0, Math.min(100, (mk.t / dur) * 100));
    return `<div class="tr-tl-mline" style="left:${pct.toFixed(2)}%"></div>`;
  }).join("");

  const curPct = Math.max(0, Math.min(100, ((TR.curTime || 0) / dur) * 100));
  const tStart = Math.max(0, Math.min(dur - 0.1, Number(TR.trimStart || 0)));
  const tEnd = (TR.trimEnd > tStart + 0.1 && TR.trimEnd <= dur) ? Number(TR.trimEnd) : dur;
  const isTrimmed = tStart > 0.04 || tEnd < dur - 0.04;
  const v1Left = (tStart / dur) * 100;
  const v1Width = Math.max(2, ((tEnd - tStart) / dur) * 100);
  const v1RightDim = Math.max(0, 100 - (v1Left + v1Width));
  const multiCount = TR.selIds.size;

  root.innerHTML = `
    <div class="tr-shell tr-workspace" id="trShell" data-mob="${esc(TR.mobTab)}" style="--tr-left:${TR.leftW}px;--tr-right:${TR.rightW}px;--tr-tl-h:${TR.tlH}px">
      <input type="file" id="trFile" accept="video/*,.mp4,.mov,.mkv,.webm" hidden>

      <aside class="tr-dock-left">
        <div class="tr-dock-head">
          <span>Projects (${TR.items.length})</span>
          <div class="row" style="gap:6px">
            <button type="button" class="btn sm" data-act="tr-home" title="All projects">Hub</button>
            <button type="button" class="btn sm" data-act="tr-pick">${ic("plus")}<span>New</span></button>
            <button type="button" class="tr-mob-sheet-close" data-act="tr-mob" data-m="timeline" aria-label="Close">×</button>
          </div>
        </div>
        <div class="tr-proj-list">
          ${TR.items.map(it => `
            <div class="tr-pitem ${it.id === cur.id ? "on" : ""}" data-act="tr-select" data-id="${esc(it.id)}">
              ${it.thumb_url ? `<img src="${it.thumb_url}" alt="">` : `<img alt="">`}
              <div class="pm">
                <b title="${esc(it.name)}">${esc(it.name)}</b>
                <small>${it.status === "done" ? "Cleaned" : it.status === "running" ? `${it.progress}%` : fmt(it.duration)}</small>
              </div>
              <button type="button" class="btn sm ghost" style="padding:4px;height:26px" data-act="tr-del" data-id="${esc(it.id)}" title="Delete">${ic("trash")}</button>
            </div>`).join("")}
        </div>
      </aside>

      <div class="tr-split-v" data-tr-split="left"></div>

      <div class="tr-center-col">
        <section class="tr-dock-center">
          <header class="tr-topbar">
            <div class="tr-tb-left">
              <span class="tr-tb-file" title="${esc(cur.name)}">${esc(cur.name)}</span>
              <div class="cc-seg" role="tablist">
                <button type="button" class="${TR.viewKind === "input" ? "on" : ""}" data-act="tr-view" data-k="input">Original</button>
                ${TR.compare ? `<button type="button" class="${TR.viewKind === "compare" ? "on" : ""}" data-act="tr-view" data-k="compare">Compare</button>` : ""}
                ${cur.has_output ? `<button type="button" class="${TR.viewKind === "output" ? "on" : ""}" data-act="tr-view" data-k="output">${ic("check")}Cleaned</button>` : ""}
              </div>
            </div>

            <div class="tr-tb-right">
              <div id="trProgBox">${running ? `<span class="tr-tb-prog">${cur.progress || 1}% · ${esc(cur.message || "Processing...")}</span>` : cur.status === "error" ? `<span class="tr-tb-prog err">${esc(cur.error || "Error")}</span>` : ""}</div>
              <button type="button" class="btn sm" data-act="tr-shortcuts" title="Keyboard shortcuts (?)">
                <span style="font-family:ui-monospace,monospace;font-weight:700">?</span>
              </button>
              <button type="button" class="btn sm" data-act="tr-preview" ${TR.previewing || running ? "disabled" : ""}>
                ${ic("eye")}<span class="t">${TR.previewing ? "Previewing..." : "Preview"}</span>
              </button>
              <button type="button" class="btn sm" data-act="tr-detect" ${TR.detecting || running ? "disabled" : ""}>
                ${ic("sparkles")}<span class="t">${TR.detecting ? "Scanning..." : "Auto-detect"}</span>
              </button>
              ${running
                ? `<button type="button" class="btn sm danger" data-act="tr-cancel">${ic("stop")}<span class="t">Cancel</span></button>`
                : `<button type="button" class="btn sm primary" data-act="tr-process">${ic("eraser")}<span>${cur.has_output ? "Re-process" : "Remove Text"}</span></button>`}
              ${cur.has_output && !running ? `<a class="btn sm" href="${cur.output_url}?download=1" download title="Download clean video">${ic("download")}<span class="t">Download</span></a>` : ""}
            </div>
          </header>

          <div class="tr-stage-wrap" id="trStageWrap">
            ${showCompare ? `
              <div class="tr-compare" id="trCompare">
                <img src="${TR.compare.before}" alt="Before">
                <div class="tr-compare-after" id="trCompAfter" style="clip-path:inset(0 0 0 ${TR.compare.pct}%)">
                  <img src="${TR.compare.after}" alt="After">
                </div>
                <div class="tr-compare-line" id="trCompLine" style="left:${TR.compare.pct}%"><div class="tr-compare-knob">↔</div></div>
                <span class="tr-tag" style="left:10px">Original</span>
                <span class="tr-tag" style="right:10px;border-color:rgba(212,255,0,0.4);color:#D4FF00">AI Cleaned</span>
              </div>
            ` : `
              ${reuseVid ? `<span id="trVidSlot"></span>` : `<video id="trVid" src="${videoSrc}" data-src-key="${esc(videoSrc)}" playsinline preload="metadata"></video>`}
              <div class="tr-overlay" id="trOverlay"></div>
            `}
          </div>

          ${!showCompare ? `
            <div class="tr-transport">
              <div class="tr-tc" id="trTime">${trFmtTc(TR.curTime)} <span>/ ${trFmtTc(dur)}</span></div>
              <div class="tr-tp-group">
                <button type="button" class="tr-tp-btn tr-tp-step" data-act="tr-step" data-d="-1" title="Previous frame">&lsaquo;</button>
                <button type="button" class="tr-tp-btn play" id="trPlayBtn" data-act="tr-play" title="Play / Pause">${ic("play")}</button>
                <button type="button" class="tr-tp-btn tr-tp-step" data-act="tr-step" data-d="1" title="Next frame">&rsaquo;</button>
              </div>
              <div class="tr-tp-group">
                <button type="button" class="tr-tp-btn marker tr-tp-mk" data-act="tr-mk-add" title="Drop marker (M)">&#9670; Marker</button>
                <button type="button" class="tr-tp-btn tr-tp-split ${selBox ? "" : "is-off"}" data-act="tr-box-split" ${!selBox ? "disabled" : ""}>Split</button>
              </div>
            </div>
          ` : `
            <div class="tr-transport">
              <span style="font-size:12px;color:var(--ge-ink-2)">Compare at ${fmt(TR.compare.t)}</span>
              <button type="button" class="btn sm" data-act="tr-view" data-k="input">Done</button>
            </div>
          `}
        </section>

        <div class="tr-split-h" data-tr-split="bottom"></div>

        <section class="tr-dock-bottom">
          <div class="tr-tl-card">
            <div class="tr-tl-bar">
              <div class="tr-tl-title">
                <span>Timeline</span>
                <span class="st-chip green">${TR.boxes.length} mask${TR.boxes.length === 1 ? "" : "s"}</span>
                ${isTrimmed ? `<span class="st-chip green">Trim ${fmt(tStart)}-${fmt(tEnd)}</span>` : ""}
                ${multiCount > 1 ? `<span class="st-chip green">${multiCount} sel</span>` : ""}
                <span class="st-chip">${TR.markers.length} marker${TR.markers.length === 1 ? "" : "s"}</span>
              </div>
              <div class="tr-tp-group">
                ${isTrimmed ? `<button type="button" class="tr-tp-btn" data-act="tr-trim-reset">Reset</button>` : ""}
                ${multiCount > 1 ? `<button type="button" class="tr-tp-btn danger-sm" data-act="tr-multi-del">Del ${multiCount}</button>` : ""}
                <input type="search" class="tr-tl-search" id="trTlSearch" value="${esc(TR.tlFilter)}" placeholder="Search tracks...">
                <button type="button" class="tr-tp-btn marker" data-act="tr-mk-add">◆ +Marker</button>
                ${TR.markers.length ? `<button type="button" class="tr-tp-btn danger-sm" data-act="tr-mk-clear">Clear</button>` : ""}
                <button type="button" class="tr-tp-btn" data-act="tr-tl-zoom" data-d="-1" ${TR.zoom <= 1 ? "disabled" : ""}>-</button>
                <span style="font-size:11px;color:var(--ge-ink-2);min-width:22px;text-align:center">${TR.zoom}x</span>
                <button type="button" class="tr-tp-btn" data-act="tr-tl-zoom" data-d="1" ${TR.zoom >= 4 ? "disabled" : ""}>+</button>
              </div>
            </div>

            <div class="tr-tl-body">
              <div class="tr-tl-gutter">
                <div class="tr-tl-gh"><span>TRACKS</span><span>${fmt(dur)}</span></div>
                <div class="tr-tl-grow"><span class="tcode v1">V1</span><span class="tname">Video Layer</span></div>
                ${visibleBoxes.map((b, i) => `
                  <div class="tr-tl-grow ${TR.selId === b.id ? "sel" : ""}" data-act="tr-box-sel" data-id="${esc(b.id)}">
                    <input type="checkbox" ${b.enabled !== false ? "checked" : ""} data-act="tr-box-toggle" data-id="${esc(b.id)}" style="accent-color:#D4FF00;margin:0">
                    <span class="tcode">M${i + 1}</span>
                    <span class="tname" title="${esc(b.label || `Box ${i + 1}`)}">${esc(b.label || `Box ${i + 1}`)}</span>
                  </div>`).join("")}
                ${!visibleBoxes.length ? `<div class="tr-tl-grow" style="color:var(--ge-ink-3);font-size:10.5px">Empty</div>` : ""}
              </div>

              <div class="tr-tl-scroll" id="trTlScroll">
                <div class="tr-tl-canvas" id="trTlCanvas" style="width:${TR.zoom * 100}%">
                  <div class="tr-tl-ruler" id="trTlRuler">${ticksHtml}${markersHtml}</div>
                  ${markerLinesHtml}
                  <div class="tr-tl-dim l" id="trDimL" style="width:${v1Left > 0.1 ? v1Left.toFixed(3) : 0}%"></div>
                  <div class="tr-tl-dim r" id="trDimR" style="width:${v1RightDim > 0.1 ? v1RightDim.toFixed(3) : 0}%"></div>
                  <div class="tr-tl-playhead" id="trPlayhead" style="left:${curPct.toFixed(2)}%"></div>

                  <div class="tr-tl-lane">
                    <div class="tr-tl-v1clip ${isTrimmed ? "trimmed" : ""}" id="trV1Clip" data-v1-clip="1" style="left:${v1Left.toFixed(3)}%;width:${v1Width.toFixed(3)}%">
                      <span class="tr-tl-hdl l" data-v1-hdl="left"></span>
                      <span class="clbl">${esc(cur.name)} · ${isTrimmed ? `Trim ${fmt(tStart)}-${fmt(tEnd)}` : `Full ${fmt(dur)}`}</span>
                      <span class="tr-tl-hdl r" data-v1-hdl="right"></span>
                    </div>
                  </div>

                  ${visibleBoxes.map((b, i) => {
                    const palette = ["#D4FF00", "#38BDF8", "#A78BFA", "#FBBF24", "#FB7185", "#2DD4BF"];
                    const st = Math.max(0, Math.min(dur, Number(b.start || 0)));
                    const en = Math.max(st + 0.05, Math.min(dur, Number(b.end > 0 ? b.end : dur)));
                    const lp = (st / dur) * 100;
                    const wp = Math.max(1.5, ((en - st) / dur) * 100);
                    const isSel = TR.selId === b.id || TR.selIds.has(b.id);
                    return `<div class="tr-tl-lane">
                      <div class="tr-tl-clip ${b.enabled === false ? "off" : ""} ${isSel ? "sel" : ""}"
                           data-tl-box="${esc(b.id)}" style="--tc:${palette[i % palette.length]};left:${lp.toFixed(3)}%;width:${wp.toFixed(3)}%">
                        <span class="tr-tl-hdl l" data-tl-hdl="left"></span>
                        <span class="cdot"></span>
                        <span class="clbl">${esc(b.label || `Box ${i + 1}`)} · ${fmt(st)}-${fmt(en)}</span>
                        <span class="tr-tl-hdl r" data-tl-hdl="right"></span>
                      </div>
                    </div>`;
                  }).join("")}
                  ${!visibleBoxes.length ? `<div class="tr-tl-lane tr-tl-empty">Click Auto-detect or drag on the video frame to add mask tracks.</div>` : ""}
                </div>
              </div>
            </div>

            ${TR.markers.length ? `
              <div class="tr-markers-strip">
                <span style="color:var(--ge-ink-3);font-weight:600">MARKERS:</span>
                ${TR.markers.map(mk => `<span class="tr-mk-chip" data-act="tr-mk-jump" data-id="${esc(mk.id)}">◆ ${esc(mk.label)} (${trFmtTc(mk.t)}) <i data-act="tr-mk-del" data-id="${esc(mk.id)}">×</i></span>`).join("")}
              </div>` : ""}
          </div>
        </section>
      </div>

      <div class="tr-split-v" data-tr-split="right"></div>

      <aside class="tr-dock-right">
        <div class="tr-dock-head">
          <span>Inspector</span>
          <button type="button" class="tr-mob-sheet-close" data-act="tr-mob" data-m="timeline" aria-label="Close">×</button>
        </div>
        <div class="tr-insp-body">
          ${selBox ? `
            <div class="tr-insp-sec hi">
              <h4>
                <span>Selected Mask</span>
                <label style="display:flex;align-items:center;gap:4px;font-size:11px;color:var(--ge-ink-2);text-transform:none;cursor:pointer">
                  <input type="checkbox" ${selBox.enabled !== false ? "checked" : ""} data-act="tr-box-toggle" data-id="${esc(selBox.id)}" style="accent-color:#D4FF00"> Active
                </label>
              </h4>
              <div class="tr-insp-f">
                <label>Label</label>
                <input type="text" id="trInspLabel" value="${esc(selBox.label || "")}" placeholder="Region label">
              </div>
              <div class="tr-insp-grid">
                <div class="tr-insp-f">
                  <label>Start (s)</label>
                  <input type="number" id="trInspStart" step="0.05" min="0" max="${dur.toFixed(2)}" value="${Number(selBox.start || 0).toFixed(2)}">
                </div>
                <div class="tr-insp-f">
                  <label>End (s)</label>
                  <input type="number" id="trInspEnd" step="0.05" min="0" max="${dur.toFixed(2)}" value="${Number(selBox.end || dur).toFixed(2)}">
                </div>
              </div>
              <div class="row">
                <button type="button" class="tr-tp-btn" style="flex:1" data-act="tr-box-start" data-id="${esc(selBox.id)}">In [</button>
                <button type="button" class="tr-tp-btn" style="flex:1" data-act="tr-box-end" data-id="${esc(selBox.id)}">Out ]</button>
                <button type="button" class="tr-tp-btn danger-sm" data-act="tr-box-del" data-id="${esc(selBox.id)}">Del</button>
              </div>
            </div>
          ` : `<div class="tr-insp-sec tr-insp-hint">Drag on the video to draw a mask, or click a bar on the timeline to edit its timing.</div>`}

          <div class="tr-insp-sec">
            <h4><span>Removal Mode</span>${TR.boxes.length ? `<button type="button" class="tr-clear-link" data-act="tr-clear-boxes">Clear boxes</button>` : ""}</h4>
            <div class="tr-modes">
              <button type="button" class="tr-mode ${TR.mode === "hybrid" ? "on" : ""}" data-act="tr-mode" data-m="hybrid"><b>Auto AI + Boxes</b><small>AI tracks + masks</small></button>
              <button type="button" class="tr-mode ${TR.mode === "regions" ? "on" : ""}" data-act="tr-mode" data-m="regions"><b>Timeline Only</b><small>Only mask tracks</small></button>
            </div>
          </div>

          <div class="tr-insp-sec">
            <h4><span>Feather &amp; Halo</span><span id="trDilateVal" style="color:var(--ge-lime)">${TR.dilate < 0 ? "Auto" : TR.dilate + "px"}</span></h4>
            <input type="range" id="trDilate" min="1" max="14" step="1" value="${TR.dilate < 0 ? 2 : TR.dilate}" style="--p:${(((TR.dilate < 0 ? 2 : TR.dilate) - 1) / 13 * 100).toFixed(1)}%">
            <div class="tr-presets">
              <button type="button" class="tr-preset ${TR.dilate >= 0 && TR.dilate <= 2 ? "on" : ""}" data-act="tr-dilate-set" data-v="2">2px</button>
              <button type="button" class="tr-preset ${TR.dilate > 2 && TR.dilate <= 5 ? "on" : ""}" data-act="tr-dilate-set" data-v="4">4px</button>
              <button type="button" class="tr-preset ${TR.dilate > 5 ? "on" : ""}" data-act="tr-dilate-set" data-v="8">8px</button>
              <button type="button" class="tr-preset ${TR.dilate < 0 ? "on" : ""}" data-act="tr-dilate-set" data-v="-1">Auto</button>
            </div>
          </div>
        </div>
      </aside>

      <nav class="tr-mob-dock" aria-label="Editor tools">
        <button type="button" class="tr-mob-ic ${TR.mobTab === "timeline" ? "on" : ""}" data-act="tr-mob" data-m="timeline"><i>${ic("film")}</i><span>Timeline</span></button>
        <button type="button" class="tr-mob-ic" data-act="tr-detect" ${TR.detecting || running ? "disabled" : ""}><i>${ic("sparkles")}</i><span>Detect</span></button>
        <button type="button" class="tr-mob-ic ${TR.mobTab === "inspector" ? "on" : ""}" data-act="tr-mob" data-m="inspector"><i>${ic("sliders")}</i><span>Inspector</span></button>
        <button type="button" class="tr-mob-ic" data-act="tr-preview" ${TR.previewing || running ? "disabled" : ""}><i>${ic("eye")}</i><span>Preview</span></button>
        <button type="button" class="tr-mob-ic ${TR.mobTab === "projects" ? "on" : ""}" data-act="tr-mob" data-m="projects"><i>${ic("folder")}</i><span>Projects</span></button>
      </nav>
    </div>
  `;

  if (reuseVid) {
    const slot = $("#trVidSlot");
    if (slot) slot.replaceWith(reuseVid);
  }
  trBindStage();
}

function trBindDrop() {
  const drop = $("#trDrop"), inp = $("#trFile");
  if (!drop || !inp) return;
  inp.onchange = () => { if (inp.files?.[0]) trUploadFile(inp.files[0]); };
  drop.ondragover = e => { e.preventDefault(); drop.classList.add("over"); };
  drop.ondragleave = () => drop.classList.remove("over");
  drop.ondrop = e => {
    e.preventDefault();
    drop.classList.remove("over");
    if (e.dataTransfer?.files?.[0]) trUploadFile(e.dataTransfer.files[0]);
  };
}

function syncTrOverlay() {
  const vid = $("#trVid"), ov = $("#trOverlay"), wrap = $("#trStageWrap");
  if (!vid || !ov || !wrap) return;
  const vr = vid.getBoundingClientRect(), wr = wrap.getBoundingClientRect();
  if (!vr.width || !vr.height) return;
  const cur = trActive();
  const natW = vid.videoWidth || Number(cur?.width) || vr.width;
  const natH = vid.videoHeight || Number(cur?.height) || vr.height;
  const natAspect = natW / Math.max(1, natH);
  const boxAspect = vr.width / Math.max(1, vr.height);
  let pw = vr.width, ph = vr.height;
  if (natAspect > boxAspect) ph = vr.width / natAspect;
  else pw = vr.height * natAspect;
  ov.style.left = ((vr.left - wr.left) + (vr.width - pw) / 2) + "px";
  ov.style.top = ((vr.top - wr.top) + (vr.height - ph) / 2) + "px";
  ov.style.width = pw + "px";
  ov.style.height = ph + "px";
  renderTrBoxes();
}

function renderTrBoxes() {
  const ov = $("#trOverlay");
  if (!ov) return;
  if (TR.viewKind === "output") {
    ov.innerHTML = "";
    ov.style.pointerEvents = "none";
    return;
  }
  ov.style.pointerEvents = "";
  const vid = $("#trVid");
  const t = vid ? (vid.currentTime || 0) : 0;
  ov.innerHTML = TR.boxes.map(b => {
    const activeAtT = !(b.end > b.start) || (t >= b.start - 0.1 && t <= b.end + 0.1);
    const cls = `tr-box ${b.kind === "auto" ? "auto" : ""} ${b.enabled === false || !activeAtT ? "off" : ""} ${TR.selId === b.id ? "sel" : ""}`;
    return `<div class="${cls}" data-box-id="${esc(b.id)}" style="left:${b.x * 100}%;top:${b.y * 100}%;width:${b.w * 100}%;height:${b.h * 100}%">
      <span class="tr-box-lbl">${esc(b.label || "Region")}</span>
      <button type="button" class="tr-box-del" data-act="tr-box-del" data-id="${esc(b.id)}">×</button>
      <span class="tr-box-rz" data-rz="${esc(b.id)}"></span>
    </div>`;
  }).join("");
}

function trBindStage() {
  const dil = $("#trDilate");
  if (dil) dil.oninput = () => {
    TR.dilate = Number(dil.value);
    dil.style.setProperty("--p", ((TR.dilate - 1) / 13 * 100).toFixed(1) + "%");
    const v = $("#trDilateVal");
    if (v) v.textContent = TR.dilate + "px";
    $$(".tr-preset").forEach((el, i) => {
      el.classList.toggle("on", i === 0 ? TR.dilate <= 2 : i === 1 ? (TR.dilate > 2 && TR.dilate <= 5) : i === 2 ? TR.dilate > 5 : false);
    });
  };

  const fInp = $("#trFile");
  if (fInp) fInp.onchange = () => { if (fInp.files?.[0]) trUploadFile(fInp.files[0]); };

  const comp = $("#trCompare");
  if (comp && TR.compare) {
    const move = e => {
      const r = comp.getBoundingClientRect();
      const x = (e.touches ? e.touches[0].clientX : e.clientX) - r.left;
      const pct = Math.max(0, Math.min(100, (x / r.width) * 100));
      TR.compare.pct = pct;
      if ($("#trCompAfter")) $("#trCompAfter").style.clipPath = `inset(0 0 0 ${pct}%)`;
      if ($("#trCompLine")) $("#trCompLine").style.left = pct + "%";
    };
    let dragging = false;
    comp.onpointerdown = e => { dragging = true; comp.setPointerCapture(e.pointerId); move(e); };
    comp.onpointermove = e => { if (dragging) move(e); };
    comp.onpointerup = () => { dragging = false; };
  }

  const shell = $("#trShell");
  if (shell) {
    shell.querySelectorAll("[data-tr-split]").forEach(sp => {
      sp.onpointerdown = e => {
        const which = sp.dataset.trSplit;
        sp.setPointerCapture(e.pointerId);
        sp.classList.add("drag");
        const sx = e.clientX, sy = e.clientY;
        const l0 = TR.leftW, r0 = TR.rightW, h0 = TR.tlH;
        sp.onpointermove = ev => {
          if (which === "left") {
            TR.leftW = Math.max(180, Math.min(360, l0 + (ev.clientX - sx)));
            shell.style.setProperty("--tr-left", TR.leftW + "px");
          } else if (which === "right") {
            TR.rightW = Math.max(240, Math.min(400, r0 - (ev.clientX - sx)));
            shell.style.setProperty("--tr-right", TR.rightW + "px");
          } else {
            TR.tlH = Math.max(150, Math.min(Math.round(window.innerHeight * 0.52), h0 - (ev.clientY - sy)));
            shell.style.setProperty("--tr-tl-h", TR.tlH + "px");
          }
          syncTrOverlay();
        };
        sp.onpointerup = () => { sp.classList.remove("drag"); sp.onpointermove = null; };
      };
    });
  }

  const cur = trActive();
  const dur = Math.max(0.1, Number(cur?.duration) || 1);
  const selBox = TR.boxes.find(b => b.id === TR.selId);
  if (selBox && $("#trInspLabel")) $("#trInspLabel").oninput = e => { selBox.label = e.target.value; };
  if (selBox && $("#trInspStart")) $("#trInspStart").onchange = e => {
    selBox.start = Math.max(0, Math.min(Number(selBox.end || dur) - 0.05, Number(e.target.value) || 0));
    drawEraser();
  };
  if (selBox && $("#trInspEnd")) $("#trInspEnd").onchange = e => {
    selBox.end = Math.max(Number(selBox.start || 0) + 0.05, Math.min(dur, Number(e.target.value) || dur));
    drawEraser();
  };

  const tlSearch = $("#trTlSearch");
  if (tlSearch) tlSearch.oninput = () => {
    TR.tlFilter = tlSearch.value;
    const pos = tlSearch.selectionStart;
    drawEraser();
    const again = $("#trTlSearch");
    if (again) { again.focus(); try { again.setSelectionRange(pos, pos); } catch {} }
  };

  const ruler = $("#trTlRuler"), canvas = $("#trTlCanvas");
  const vid = $("#trVid"), playBtn = $("#trPlayBtn"), ov = $("#trOverlay");
  if (ruler) {
    const delMk = ev => {
      const mkEl = ev.target.closest(".tr-tl-marker");
      if (!mkEl) return;
      ev.preventDefault();
      ev.stopPropagation();
      const id = mkEl.dataset.mkId || mkEl.dataset.id;
      TR.markers = TR.markers.filter(x => x.id !== id);
      if (cur) trSaveMarkers(cur.id);
      toast("Marker removed", "ok");
      drawEraser();
    };
    ruler.oncontextmenu = delMk;
    ruler.ondblclick = delMk;

    const scrubAt = e => {
      if (e.target.closest(".tr-tl-marker")) return;
      const r = canvas.getBoundingClientRect();
      const frac = Math.max(0, Math.min(1, (e.clientX - r.left) / Math.max(1, r.width)));
      const t = frac * (vid?.duration || dur);
      if (vid) vid.currentTime = t;
      trUpdatePlayhead(t);
    };
    let scrubbing = false;
    ruler.onpointerdown = e => {
      if (e.target.closest(".tr-tl-marker")) return;
      scrubbing = true;
      ruler.setPointerCapture(e.pointerId);
      scrubAt(e);
    };
    ruler.onpointermove = e => { if (scrubbing) scrubAt(e); };
    ruler.onpointerup = () => { scrubbing = false; };
  }

  if (canvas) {
    let tlDrag = null;
    canvas.onpointerdown = e => {
      if (e.target.closest("#trTlRuler")) return;
      const totalDur = vid?.duration || dur;
      const v1Hdl = e.target.closest("[data-v1-hdl]")?.dataset.v1Hdl;
      if (v1Hdl) {
        e.stopPropagation();
        canvas.setPointerCapture(e.pointerId);
        const st0 = Math.max(0, Math.min(totalDur - 0.1, Number(TR.trimStart || 0)));
        const en0 = (TR.trimEnd > st0 + 0.1 && TR.trimEnd <= totalDur) ? Number(TR.trimEnd) : totalDur;
        tlDrag = { kind: "v1", hdl: v1Hdl, sx: e.clientX, st0, en0, totalDur };
        return;
      }
      const clip = e.target.closest(".tr-tl-clip");
      if (clip) {
        const bid = clip.dataset.tlBox;
        const bx = TR.boxes.find(x => x.id === bid);
        if (!bx) return;
        e.stopPropagation();
        if (e.shiftKey || e.ctrlKey || e.metaKey) {
          if (TR.selIds.has(bid)) TR.selIds.delete(bid); else TR.selIds.add(bid);
          TR.selId = bid;
          return drawEraser();
        }
        if (!TR.selIds.has(bid)) TR.selIds = new Set([bid]);
        TR.selId = bid;
        const hdl = e.target.closest("[data-tl-hdl]")?.dataset.tlHdl || "move";
        const group = (hdl === "move" && TR.selIds.size > 1)
          ? TR.boxes.filter(x => TR.selIds.has(x.id)).map(x => ({
              bx: x, el: canvas.querySelector(`[data-tl-box="${x.id}"]`),
              st0: Math.max(0, Number(x.start || 0)),
              en0: Math.max(Math.max(0, Number(x.start || 0)) + 0.05, Number(x.end > 0 ? x.end : totalDur)),
            }))
          : [{ bx, el: clip, st0: Math.max(0, Number(bx.start || 0)), en0: Math.max(Math.max(0, Number(bx.start || 0)) + 0.05, Number(bx.end > 0 ? bx.end : totalDur)) }];
        canvas.setPointerCapture(e.pointerId);
        tlDrag = { kind: "clip", hdl, sx: e.clientX, totalDur, group, primary: group[0] };
        return;
      }
      if (e.target.closest(".tr-tl-lane") && !e.target.closest("[data-v1-clip]")) {
        const cr = canvas.getBoundingClientRect();
        const boxEl = document.createElement("div");
        boxEl.className = "tr-marquee";
        canvas.appendChild(boxEl);
        canvas.setPointerCapture(e.pointerId);
        tlDrag = { kind: "marquee", sx: e.clientX - cr.left, sy: e.clientY - cr.top, boxEl };
      }
    };
    canvas.onpointermove = e => {
      if (!tlDrag) return;
      const r = canvas.getBoundingClientRect();
      if (tlDrag.kind === "v1") {
        const dxSec = ((e.clientX - tlDrag.sx) / Math.max(1, r.width)) * tlDrag.totalDur;
        const minLen = Math.min(0.4, tlDrag.totalDur * 0.05);
        let ns = tlDrag.st0, ne = tlDrag.en0;
        if (tlDrag.hdl === "left") ns = Math.max(0, Math.min(tlDrag.en0 - minLen, tlDrag.st0 + dxSec));
        else ne = Math.max(tlDrag.st0 + minLen, Math.min(tlDrag.totalDur, tlDrag.en0 + dxSec));
        TR.trimStart = Number(ns.toFixed(2));
        TR.trimEnd = Number(ne.toFixed(2));
        const lp = (ns / tlDrag.totalDur) * 100, wp = Math.max(2, ((ne - ns) / tlDrag.totalDur) * 100);
        const v1 = $("#trV1Clip");
        if (v1) {
          v1.style.left = lp.toFixed(3) + "%";
          v1.style.width = wp.toFixed(3) + "%";
          v1.classList.add("trimmed");
        }
        if ($("#trDimL")) $("#trDimL").style.width = lp.toFixed(3) + "%";
        if ($("#trDimR")) $("#trDimR").style.width = Math.max(0, 100 - (lp + wp)).toFixed(3) + "%";
      } else if (tlDrag.kind === "marquee") {
        const cx = Math.max(0, Math.min(r.width, e.clientX - r.left));
        const cy = Math.max(30, Math.min(r.height, e.clientY - r.top));
        const x1 = Math.min(tlDrag.sx, cx), y1 = Math.min(tlDrag.sy, cy);
        const w = Math.abs(cx - tlDrag.sx), h = Math.abs(cy - tlDrag.sy);
        tlDrag.boxEl.style.cssText = `left:${x1}px;top:${y1}px;width:${w}px;height:${h}px`;
        const mRect = { left: r.left + x1, right: r.left + x1 + w, top: r.top + y1, bottom: r.top + y1 + h };
        const picked = new Set();
        canvas.querySelectorAll(".tr-tl-clip").forEach(el => {
          const br = el.getBoundingClientRect();
          const hit = !(br.right < mRect.left || br.left > mRect.right || br.bottom < mRect.top || br.top > mRect.bottom);
          el.classList.toggle("sel", hit);
          if (hit) picked.add(el.dataset.tlBox);
        });
        tlDrag.picked = picked;
      } else if (tlDrag.kind === "clip") {
        const dxSec = ((e.clientX - tlDrag.sx) / Math.max(1, r.width)) * tlDrag.totalDur;
        const minSpan = Math.min(0.15, tlDrag.totalDur * 0.02);
        if (tlDrag.hdl === "move") {
          const minDx = Math.max(...tlDrag.group.map(g => -g.st0));
          const maxDx = Math.min(...tlDrag.group.map(g => tlDrag.totalDur - g.en0));
          const clampedDx = Math.max(minDx, Math.min(maxDx, dxSec));
          for (const g of tlDrag.group) {
            const ns = Math.max(0, Math.min(tlDrag.totalDur - (g.en0 - g.st0), g.st0 + clampedDx));
            const ne = Math.min(tlDrag.totalDur, ns + (g.en0 - g.st0));
            g.bx.start = Number(ns.toFixed(2));
            g.bx.end = Number(ne.toFixed(2));
            if (g.el) {
              g.el.style.left = ((ns / tlDrag.totalDur) * 100).toFixed(3) + "%";
              g.el.style.width = Math.max(1.5, ((ne - ns) / tlDrag.totalDur) * 100).toFixed(3) + "%";
            }
          }
        } else {
          const g = tlDrag.primary;
          let ns = g.st0, ne = g.en0;
          if (tlDrag.hdl === "left") ns = Math.max(0, Math.min(g.en0 - minSpan, g.st0 + dxSec));
          else ne = Math.max(g.st0 + minSpan, Math.min(tlDrag.totalDur, g.en0 + dxSec));
          g.bx.start = Number(ns.toFixed(2));
          g.bx.end = Number(ne.toFixed(2));
          if (g.el) {
            g.el.style.left = ((ns / tlDrag.totalDur) * 100).toFixed(3) + "%";
            g.el.style.width = Math.max(1.5, ((ne - ns) / tlDrag.totalDur) * 100).toFixed(3) + "%";
          }
        }
        renderTrBoxes();
      }
    };
    canvas.onpointerup = () => {
      if (!tlDrag) return;
      if (tlDrag.kind === "marquee") {
        tlDrag.boxEl.remove();
        TR.selIds = tlDrag.picked || new Set();
        TR.selId = TR.selIds.size ? [...TR.selIds][0] : null;
      }
      tlDrag = null;
      drawEraser();
    };
  }

  if (!vid) return;
  vid.onloadedmetadata = () => { syncTrOverlay(); trUpdatePlayhead(vid.currentTime || 0); };
  vid.onloadeddata = () => syncTrOverlay();
  vid.ontimeupdate = () => trUpdatePlayhead(vid.currentTime || 0);
  vid.onplay = () => { if (playBtn) playBtn.innerHTML = ic("pause"); };
  vid.onpause = () => { if (playBtn) playBtn.innerHTML = ic("play"); };
  if (playBtn) playBtn.innerHTML = vid.paused ? ic("play") : ic("pause");
  window.onresize = () => syncTrOverlay();
  if (vid.readyState >= 1) syncTrOverlay();
  else setTimeout(syncTrOverlay, 80);

  if (!ov) return;
  let drag = null;
  ov.onpointerdown = e => {
    if (e.target.closest(".tr-box-del")) return;
    const r = ov.getBoundingClientRect();
    const px = (e.clientX - r.left) / r.width, py = (e.clientY - r.top) / r.height;
    const rzEl = e.target.closest(".tr-box-rz");
    const boxEl = e.target.closest(".tr-box");
    ov.setPointerCapture(e.pointerId);
    if (rzEl) {
      const b = TR.boxes.find(x => x.id === rzEl.dataset.rz);
      if (!b) return;
      TR.selId = b.id;
      drag = { type: "resize", b, sx: px, sy: py, ow: b.w, oh: b.h };
    } else if (boxEl) {
      const b = TR.boxes.find(x => x.id === boxEl.dataset.boxId);
      if (!b) return;
      TR.selId = b.id;
      drag = { type: "move", b, sx: px, sy: py, ox: b.x, oy: b.y };
      renderTrBoxes();
    } else {
      const el = document.createElement("div");
      el.className = "tr-draft";
      ov.appendChild(el);
      drag = { type: "draw", sx: Math.max(0, Math.min(1, px)), sy: Math.max(0, Math.min(1, py)), el };
    }
  };
  ov.onpointermove = e => {
    if (!drag) return;
    const r = ov.getBoundingClientRect();
    const px = Math.max(0, Math.min(1, (e.clientX - r.left) / r.width));
    const py = Math.max(0, Math.min(1, (e.clientY - r.top) / r.height));
    if (drag.type === "draw") {
      const x = Math.min(drag.sx, px), y = Math.min(drag.sy, py);
      const w = Math.abs(px - drag.sx), h = Math.abs(py - drag.sy);
      drag.rect = { x, y, w, h };
      drag.el.style.cssText = `left:${x * 100}%;top:${y * 100}%;width:${w * 100}%;height:${h * 100}%`;
    } else if (drag.type === "move") {
      drag.b.x = Math.max(0, Math.min(1 - drag.b.w, drag.ox + (px - drag.sx)));
      drag.b.y = Math.max(0, Math.min(1 - drag.b.h, drag.oy + (py - drag.sy)));
      renderTrBoxes();
    } else if (drag.type === "resize") {
      drag.b.w = Math.max(0.02, Math.min(1 - drag.b.x, drag.ow + (px - drag.sx)));
      drag.b.h = Math.max(0.02, Math.min(1 - drag.b.y, drag.oh + (py - drag.sy)));
      renderTrBoxes();
    }
  };
  ov.onpointerup = () => {
    if (!drag) return;
    if (drag.type === "draw") {
      drag.el.remove();
      if (drag.rect && drag.rect.w > 0.015 && drag.rect.h > 0.015) {
        const nb = {
          id: "man_" + Math.random().toString(36).slice(2, 8),
          kind: "manual",
          label: `Box ${TR.boxes.filter(x => x.kind === "manual").length + 1}`,
          x: Number(drag.rect.x.toFixed(4)), y: Number(drag.rect.y.toFixed(4)),
          w: Number(drag.rect.w.toFixed(4)), h: Number(drag.rect.h.toFixed(4)),
          start: 0, end: cur ? cur.duration : 0, enabled: true,
        };
        TR.boxes.push(nb);
        TR.selId = nb.id;
        drawEraser();
      }
    } else {
      drag.b.x = Number(drag.b.x.toFixed(4)); drag.b.y = Number(drag.b.y.toFixed(4));
      drag.b.w = Number(drag.b.w.toFixed(4)); drag.b.h = Number(drag.b.h.toFixed(4));
    }
    drag = null;
  };
}

/* ============================================================ View 2: Multi-Platform Downloader */
async function loadDownloader() {
  try {
    const r = await api("/api/downloads");
    S.downloads = r.items || [];
    S.platforms = r.platforms || [];
  } catch (e) { toast(e.message, "bad"); }
  drawDownloader();
  dlEnsurePoll();
}

function dlEnsurePoll() {
  if (DL.pollTimer) { clearTimeout(DL.pollTimer); DL.pollTimer = null; }
  const busy = S.downloads.some(x => ["queued", "downloading", "processing"].includes(x.status));
  if (S.view === "downloader" && busy) {
    DL.pollTimer = setTimeout(async () => {
      try {
        const r = await api("/api/downloads");
        S.downloads = r.items || [];
        S.platforms = r.platforms || S.platforms;
        drawDownloaderListOnly();
      } catch {}
      dlEnsurePoll();
    }, 900);
  }
}

let _parseTimer = null;
function scheduleDlParse(text) {
  clearTimeout(_parseTimer);
  _parseTimer = setTimeout(async () => {
    const t = (text || "").trim();
    if (!t) {
      DL.parsed = null;
      updateDlParseBar();
      return;
    }
    try {
      DL.parsed = await sendJson("/api/downloads/parse", { text: t });
    } catch {
      DL.parsed = null;
    }
    updateDlParseBar();
  }, 180);
}

function updateDlParseBar() {
  const bar = $("#dlParseBar");
  if (!bar) return;
  if (!DL.parsed) {
    bar.innerHTML = `<span>Paste a direct URL or full Chinese share caption (Douyin, RedNote, Kuaishou, Bilibili).</span>`;
    return;
  }
  if (!DL.parsed.valid) {
    bar.innerHTML = `<span class="st-chip red">No URL found</span><span>Include an http(s) link or short share URL.</span>`;
    return;
  }
  const p = S.platforms.find(x => x.id === DL.parsed.platform);
  const authTxt = p ? (p.mode === "auto" ? "Auto mode" : p.mode === "cookies" ? (p.has_cookies ? "Cookies ready" : "Cookies missing") : p.mode === "browser" ? `Browser: ${p.browser}` : "Extractor API") : "Auto mode";
  bar.innerHTML = `
    <span class="st-chip green">${esc(DL.parsed.platform_name)}</span>
    <span class="st-chip">${esc(authTxt)}</span>
    <span class="dl-parse-url" title="${esc(DL.parsed.url)}">${esc(DL.parsed.url)}</span>
  `;
}

function dlCardsHtml() {
  const list = DL.platformFilter
    ? S.downloads.filter(x => x.platform === DL.platformFilter)
    : S.downloads;
  if (!list.length) {
    return `<div style="padding:28px 12px;text-align:center;color:var(--ge-ink-3);font-size:13px">No downloads yet. Paste a video link above to save it here.</div>`;
  }
  return `<div class="dl-grid">${list.map(it => {
    const busy = ["queued", "downloading", "processing"].includes(it.status);
    const done = it.status === "done";
    const err = it.status === "error";
    const statusChip = done
      ? `<span class="st-chip green">Ready</span>`
      : err
      ? `<span class="st-chip red">Failed</span>`
      : it.status === "canceled"
      ? `<span class="st-chip">Canceled</span>`
      : `<span class="st-chip amber">${Math.round(it.percent || 0)}%</span>`;
    return `
      <article class="dl-card">
        <div class="dl-thumb">
          ${it.has_thumb ? `<img src="/api/downloads/${esc(it.id)}/thumb" alt="">` : `<span>${esc(it.is_audio ? "MP3 Audio" : it.platform_name)}</span>`}
          <span class="dl-badge-tl">${esc(it.platform_name)}</span>
          ${it.duration > 0 ? `<span class="dl-badge-br">${fmt(it.duration)}</span>` : ""}
        </div>
        <div class="dl-body">
          <div class="dl-title" title="${esc(it.title)}">${esc(it.title)}</div>
          <div class="dl-meta">
            <span>${esc(it.quality.toUpperCase())}${it.size_bytes ? " · " + fmtBytes(it.size_bytes) : ""}${it.speed ? " · " + esc(it.speed) : ""}</span>
            ${statusChip}
          </div>
          ${busy ? `<div class="dl-prog-track"><div class="dl-prog-fill" style="width:${Math.max(2, Number(it.percent || 0))}%"></div></div>` : ""}
          ${err && it.error ? `<div class="dl-err">${esc(it.error)}</div>` : ""}
          <div class="dl-actions">
            ${done && !it.is_audio ? `<button type="button" class="btn sm primary" style="flex:1" data-act="dl-to-eraser" data-id="${esc(it.id)}">${ic("eraser")}<span>Clean in GhostEraser</span></button>` : ""}
            ${done ? `<a class="btn sm" href="/api/downloads/${esc(it.id)}/file?download=1" download>${ic("download")}<span>${it.is_audio ? "Save MP3" : "Save"}</span></a>` : ""}
            ${busy ? `<button type="button" class="btn sm danger" data-act="dl-cancel" data-id="${esc(it.id)}">${ic("stop")}<span>Cancel</span></button>` : ""}
            <button type="button" class="btn sm ghost" style="padding:0 8px" data-act="dl-del" data-id="${esc(it.id)}" title="Delete">${ic("trash")}</button>
          </div>
        </div>
      </article>
    `;
  }).join("")}</div>`;
}

function drawDownloaderListOnly() {
  const box = $("#dlListBox");
  if (box) box.innerHTML = dlCardsHtml();
  const cnt = $("#dlCountChip");
  if (cnt) cnt.textContent = S.downloads.length;
}

function drawDownloader() {
  const root = $("#view-downloader");
  if (!root || S.view !== "downloader") return;
  const qualities = [
    ["best", "Best MP4"],
    ["1080p", "1080p"],
    ["720p", "720p"],
    ["audio", "MP3 Audio"],
  ];
  root.innerHTML = `
    <div class="ge-page">
      <div class="ge-page-head">
        <div class="ge-page-title">
          <span class="ge-page-dot"></span>
          <div>
            <h1>Downloader</h1>
            <p>Download from YouTube, Instagram, TikTok, RedNote, Douyin, Kuaishou, and Bilibili</p>
          </div>
        </div>
        <button type="button" class="btn sm" data-act="nav" data-v="settings">${ic("cookie")}<span>Platform cookies</span></button>
      </div>

      <div class="dl-plat-row">
        <button type="button" class="dl-plat-chip ${!DL.platformFilter ? "active" : ""}" data-act="dl-filter" data-p="">All platforms</button>
        ${S.platforms.map(p => `
          <button type="button" class="dl-plat-chip ${DL.platformFilter === p.id ? "active" : ""}" data-act="dl-filter" data-p="${esc(p.id)}" title="${esc(p.configured ? "Auth configured (" + p.mode + ")" : "Auto mode")}">
            <span class="dl-plat-dot ${p.configured ? "ok" : ""}"></span>
            <span>${esc(p.name)}</span>
          </button>
        `).join("")}
      </div>

      <div class="ge-card dl-form-card">
        <label class="ge-label" for="dlInput">Paste video link or share text</label>
        <textarea class="ge-textarea" id="dlInput" placeholder="https://v.douyin.com/... or paste the full Chinese share caption from RedNote, Douyin, or Kuaishou">${esc(DL.rawText)}</textarea>
        <div class="dl-parse-bar" id="dlParseBar"></div>
        <div class="dl-controls">
          <div class="dl-qual-pills">
            ${qualities.map(([k, lbl]) => `<button type="button" class="dl-qpill ${DL.quality === k ? "on" : ""}" data-act="dl-qual" data-q="${k}">${lbl}</button>`).join("")}
          </div>
          <button type="button" class="btn primary" id="dlStartBtn" data-act="dl-start" ${DL.submitting ? "disabled" : ""}>${ic("download")}<span>${DL.submitting ? "Starting..." : "Download Video"}</span></button>
        </div>
      </div>

      <div class="ge-card">
        <div class="ge-card-head">
          <div><h2>Downloads Library</h2><p>Click Clean in GhostEraser on any finished video to remove text and watermarks.</p></div>
          <span class="st-chip" id="dlCountChip">${S.downloads.length}</span>
        </div>
        <div id="dlListBox">${dlCardsHtml()}</div>
      </div>
    </div>
  `;
  const inp = $("#dlInput");
  if (inp) {
    inp.oninput = () => {
      DL.rawText = inp.value;
      scheduleDlParse(DL.rawText);
    };
  }
  updateDlParseBar();
}

/* ============================================================ View 3: Platform Settings */
async function loadSettings() {
  try {
    const [pRes, sRes] = await Promise.all([
      api("/api/settings/platforms"),
      api("/api/status"),
    ]);
    S.platforms = pRes.platforms || [];
    S.status = sRes;
  } catch (e) { toast(e.message, "bad"); }
  drawSettings();
}

function drawSettings() {
  const root = $("#view-settings");
  if (!root || S.view !== "settings") return;
  const st = S.status || {};
  const hw = st.hardware || {};
  const md = st.models || {};
  const ff = st.ffmpeg || {};
  const yd = st.ytdlp || {};
  const sg = st.storage || {};

  root.innerHTML = `
    <div class="ge-page">
      <div class="ge-page-head">
        <div class="ge-page-title">
          <span class="ge-page-dot"></span>
          <div>
            <h1>Settings</h1>
            <p>Configure cookies, browser sessions, or extractor APIs per platform</p>
          </div>
        </div>
        <button type="button" class="btn sm" data-act="nav" data-v="downloader">${ic("download")}<span>Back to Downloader</span></button>
      </div>

      <div class="set-grid">
        ${S.platforms.map(p => {
          const m = p.mode || "auto";
          const statusChip = m === "cookies"
            ? (p.has_cookies ? `<span class="st-chip green">${p.cookie_lines} cookies</span>` : `<span class="st-chip amber">No file</span>`)
            : m === "browser"
            ? `<span class="st-chip green">${esc(p.browser)}</span>`
            : m === "api"
            ? (p.api_url ? `<span class="st-chip green">API set</span>` : `<span class="st-chip amber">No URL</span>`)
            : `<span class="st-chip">Auto</span>`;
          return `
            <article class="set-plat-card ${p.configured ? "configured" : ""}" data-plat-card="${esc(p.id)}">
              <div class="set-plat-head">
                <div class="set-plat-id">
                  <span class="set-plat-badge">${esc(p.short)}</span>
                  <div>
                    <h3>${esc(p.name)}</h3>
                    <small>${esc(p.subtitle || p.domains[0])}</small>
                  </div>
                </div>
                ${statusChip}
              </div>

              <p class="set-plat-hint">${esc(p.hint)}</p>

              <div class="set-mode-tabs">
                <button type="button" class="set-mode-btn ${m === "auto" ? "on" : ""}" data-act="set-mode" data-p="${esc(p.id)}" data-m="auto">Auto</button>
                <button type="button" class="set-mode-btn ${m === "browser" ? "on" : ""}" data-act="set-mode" data-p="${esc(p.id)}" data-m="browser">Browser</button>
                <button type="button" class="set-mode-btn ${m === "cookies" ? "on" : ""}" data-act="set-mode" data-p="${esc(p.id)}" data-m="cookies">Cookies</button>
                <button type="button" class="set-mode-btn ${m === "api" ? "on" : ""}" data-act="set-mode" data-p="${esc(p.id)}" data-m="api">API</button>
              </div>

              ${m === "auto" ? `
                <div style="font-size:12px;color:var(--ge-ink-3)">Downloads public videos directly with no cookies saved.</div>
              ` : ""}

              ${m === "browser" ? `
                <div>
                  <label class="ge-label">Browser signed into ${esc(p.name)}</label>
                  <div class="row">
                    <select class="ge-select" id="setBrowser_${esc(p.id)}">
                      ${["edge", "firefox", "chrome", "brave"].map(b => `<option value="${b}" ${p.browser === b ? "selected" : ""}>${b[0].toUpperCase() + b.slice(1)}</option>`).join("")}
                    </select>
                    <button type="button" class="btn sm primary" data-act="set-browser-save" data-p="${esc(p.id)}">Save</button>
                  </div>
                </div>
              ` : ""}

              ${m === "cookies" ? `
                <div>
                  <label class="ge-label">${esc(p.cookie_help)}</label>
                  <textarea class="ge-textarea" id="setCkTxt_${esc(p.id)}" style="min-height:76px;font-family:ui-monospace,monospace;font-size:11px" placeholder="# Netscape HTTP Cookie File&#10;.example.com&#9;TRUE&#9;/&#9;TRUE&#9;..."></textarea>
                  <div class="row" style="margin-top:8px;flex-wrap:wrap">
                    <label class="btn sm" style="cursor:pointer">
                      ${ic("up")}<span>Upload .txt</span>
                      <input type="file" accept=".txt,text/plain" hidden data-ck-file="${esc(p.id)}">
                    </label>
                    <button type="button" class="btn sm primary" data-act="set-ck-save" data-p="${esc(p.id)}">Save cookies</button>
                    ${p.has_cookies ? `<button type="button" class="btn sm danger" data-act="set-ck-clear" data-p="${esc(p.id)}">Clear</button>` : ""}
                  </div>
                </div>
              ` : ""}

              ${m === "api" ? `
                <div style="display:flex;flex-direction:column;gap:8px">
                  <div>
                    <label class="ge-label">Extractor API URL</label>
                    <input type="url" class="ge-input" id="setApiUrl_${esc(p.id)}" value="${esc(p.api_url || "")}" placeholder="https://your-extractor.example/api/resolve">
                  </div>
                  <div>
                    <label class="ge-label">API Key ${p.api_key_set ? `(saved: ${esc(p.api_key_masked)})` : "(optional)"}</label>
                    <input type="password" class="ge-input" id="setApiKey_${esc(p.id)}" placeholder="${p.api_key_set ? "Leave blank to keep current key" : "Enter API key"}">
                  </div>
                  <div class="row">
                    <button type="button" class="btn sm primary" data-act="set-api-save" data-p="${esc(p.id)}">Save API</button>
                    ${p.api_key_set ? `<button type="button" class="btn sm" data-act="set-api-clrkey" data-p="${esc(p.id)}">Clear key</button>` : ""}
                  </div>
                </div>
              ` : ""}
            </article>
          `;
        }).join("")}
      </div>

      <div class="ge-card">
        <div class="ge-card-head">
          <div><h2>Engine &amp; Storage</h2><p>Local AI models, acceleration hardware, and disk usage.</p></div>
        </div>
        <div class="set-engine-grid">
          <div class="set-stat"><span>Acceleration</span><b class="${hw.has_gpu || hw.has_npu ? "ok" : ""}">${esc(hw.label || "CPU")}</b></div>
          <div class="set-stat"><span>ProPainter weights</span><b class="${md.propainter_ready ? "ok" : ""}">${md.propainter_ready ? "Ready" : "Missing"}</b></div>
          <div class="set-stat"><span>LaMa model</span><b class="${md.lama_ready ? "ok" : ""}">${md.lama_ready ? "Ready" : "Missing"}</b></div>
          <div class="set-stat"><span>FFmpeg</span><b class="${ff.ready ? "ok" : ""}">${ff.ready ? "Installed" : "Missing"}</b></div>
          <div class="set-stat"><span>yt-dlp</span><b class="${yd.ready ? "ok" : ""}">${yd.ready ? "v" + esc(yd.version) : "Missing"}</b></div>
          <div class="set-stat"><span>Models disk</span><b>${md.models_mb || 0} MB</b></div>
          <div class="set-stat"><span>Downloads disk</span><b>${sg.downloads_mb || 0} MB</b></div>
          <div class="set-stat"><span>Free space</span><b>${sg.free_gb || 0} GB</b></div>
        </div>
      </div>
    </div>
  `;

  $$("[data-ck-file]", root).forEach(inp => {
    inp.onchange = async () => {
      const f = inp.files?.[0];
      if (!f) return;
      const pid = inp.dataset.ckFile;
      try {
        const text = await f.text();
        const res = await sendJson(`/api/settings/platforms/${encodeURIComponent(pid)}/cookies`, { content: text });
        S.platforms = res.platforms || S.platforms;
        toast(`Saved cookies for ${res.platform.name}.`, "ok");
        drawSettings();
      } catch (e) { toast(e.message, "bad"); }
    };
  });
}

/* ============================================================ Global Click Handler */
document.addEventListener("click", async e => {
  const nav = e.target.closest("[data-nav]");
  if (nav) {
    e.preventDefault();
    return go(nav.dataset.nav, null);
  }
  const btn = e.target.closest("[data-act]");
  if (!btn) return;
  const act = btn.dataset.act;
  const d = btn.dataset;

  try {
    if (act === "nav") return go(d.v, null);
    if (act === "dlg-close") return $("#geShortcutsDlg").close();
    if (act === "confirm-no") {
      $("#geConfirmDlg").close();
      if (_confirmResolve) { _confirmResolve(false); _confirmResolve = null; }
      return;
    }
    if (act === "confirm-yes") {
      $("#geConfirmDlg").close();
      if (_confirmResolve) { _confirmResolve(true); _confirmResolve = null; }
      return;
    }

    // ---- Text Remover actions
    if (act === "tr-pick") return $("#trFile")?.click();
    if (act === "tr-home") return go("eraser", null);
    if (act === "tr-select") {
      if (e.target.closest('[data-act="tr-del"]')) return;
      TR.compare = null;
      TR.viewKind = "input";
      TR.selId = null;
      return go("eraser", d.id);
    }
    if (act === "tr-del") {
      e.stopPropagation();
      const ok = await confirmAsk("Delete project?", "This deletes the project and its cleaned video.", "Delete");
      if (!ok) return;
      await api(`/api/textremove/${encodeURIComponent(d.id)}`, { method: "DELETE" });
      if (TR.activeId === d.id) return go("eraser", null);
      return loadEraser(TR.activeId);
    }
    if (act === "tr-view") {
      TR.viewKind = d.k;
      return drawEraser();
    }
    if (act === "tr-mob") {
      TR.mobTab = d.m;
      const sh = $("#trShell");
      if (sh) sh.dataset.mob = d.m;
      $$(".tr-mob-ic[data-m]").forEach(el => el.classList.toggle("on", el.dataset.m === d.m));
      return;
    }
    if (act === "tr-shortcuts") return $("#geShortcutsDlg").showModal();
    if (act === "tr-play") {
      const vid = $("#trVid");
      if (!vid) return;
      if (vid.paused) vid.play().catch(() => {});
      else vid.pause();
      return;
    }
    if (act === "tr-step") {
      const vid = $("#trVid");
      if (!vid) return;
      vid.pause();
      const t = Math.max(0, Math.min(vid.duration || 0, (vid.currentTime || 0) + Number(d.d || 1) / 30));
      vid.currentTime = t;
      trUpdatePlayhead(t);
      return;
    }
    if (act === "tr-mk-add") {
      const cur = trActive();
      if (!cur) return;
      const t = Number((TR.curTime || 0).toFixed(2));
      TR.markers.push({ id: "mk_" + Math.random().toString(36).slice(2, 7), t, label: `M${TR.markers.length + 1}` });
      trSaveMarkers(cur.id);
      toast("Marker added at " + trFmtTc(t), "ok");
      return drawEraser();
    }
    if (act === "tr-mk-jump") {
      if (e.target.closest('[data-act="tr-mk-del"]')) return;
      const mk = TR.markers.find(x => x.id === d.id);
      if (!mk) return;
      const vid = $("#trVid");
      if (vid) vid.currentTime = mk.t;
      trUpdatePlayhead(mk.t);
      return;
    }
    if (act === "tr-mk-del") {
      e.stopPropagation();
      const cur = trActive();
      TR.markers = TR.markers.filter(x => x.id !== d.id);
      if (cur) trSaveMarkers(cur.id);
      return drawEraser();
    }
    if (act === "tr-mk-clear") {
      const cur = trActive();
      TR.markers = [];
      if (cur) trSaveMarkers(cur.id);
      return drawEraser();
    }
    if (act === "tr-tl-zoom") {
      TR.zoom = Math.max(1, Math.min(4, TR.zoom + Number(d.d || 0)));
      return drawEraser();
    }
    if (act === "tr-trim-reset") {
      const cur = trActive();
      TR.trimStart = 0;
      TR.trimEnd = cur ? Number(cur.duration || 0) : 0;
      return drawEraser();
    }
    if (act === "tr-box-sel") {
      if (e.target.closest('[data-act="tr-box-toggle"]')) return;
      TR.selId = d.id;
      TR.selIds = new Set([d.id]);
      return drawEraser();
    }
    if (act === "tr-box-toggle") {
      e.stopPropagation();
      const b = TR.boxes.find(x => x.id === d.id);
      if (b) { b.enabled = e.target.checked; renderTrBoxes(); }
      return;
    }
    if (act === "tr-box-del") {
      e.stopPropagation();
      TR.boxes = TR.boxes.filter(x => x.id !== d.id);
      TR.selIds.delete(d.id);
      if (TR.selId === d.id) TR.selId = null;
      return drawEraser();
    }
    if (act === "tr-multi-del") {
      TR.boxes = TR.boxes.filter(x => !TR.selIds.has(x.id));
      TR.selIds.clear();
      TR.selId = null;
      return drawEraser();
    }
    if (act === "tr-box-start") {
      const b = TR.boxes.find(x => x.id === d.id);
      if (b) { b.start = Number((TR.curTime || 0).toFixed(2)); if (b.end < b.start + 0.1) b.end = b.start + 0.5; drawEraser(); }
      return;
    }
    if (act === "tr-box-end") {
      const b = TR.boxes.find(x => x.id === d.id);
      if (b) { b.end = Number(Math.max(b.start + 0.1, TR.curTime || 0).toFixed(2)); drawEraser(); }
      return;
    }
    if (act === "tr-box-split") {
      const b = TR.boxes.find(x => x.id === TR.selId);
      const t = TR.curTime || 0;
      if (!b || t <= b.start + 0.1 || t >= b.end - 0.1) { toast("Move playhead inside the selected mask bar to split.", "bad"); return; }
      const right = { ...b, id: "spl_" + Math.random().toString(36).slice(2, 8), start: Number(t.toFixed(2)), label: (b.label || "Box") + " B" };
      b.end = Number(t.toFixed(2));
      TR.boxes.push(right);
      TR.selId = right.id;
      return drawEraser();
    }
    if (act === "tr-clear-boxes") {
      TR.boxes = [];
      TR.selId = null;
      TR.selIds.clear();
      return drawEraser();
    }
    if (act === "tr-mode") { TR.mode = d.m; return drawEraser(); }
    if (act === "tr-dilate-set") { TR.dilate = Number(d.v); return drawEraser(); }
    if (act === "tr-detect") {
      const cur = trActive();
      if (!cur || TR.detecting) return;
      TR.detecting = true;
      drawEraser();
      try {
        const res = await sendJson(`/api/textremove/${encodeURIComponent(cur.id)}/detect`, {});
        TR.boxes = (res.boxes || []).map(b => ({ ...b }));
        toast(`Detected ${TR.boxes.length} text region${TR.boxes.length === 1 ? "" : "s"}.`, "ok");
      } finally {
        TR.detecting = false;
        drawEraser();
      }
      return;
    }
    if (act === "tr-preview") {
      const cur = trActive();
      if (!cur || TR.previewing) return;
      TR.previewing = true;
      drawEraser();
      try {
        const res = await sendJson(`/api/textremove/${encodeURIComponent(cur.id)}/preview-frame`, {
          t: TR.curTime || 0, boxes: TR.boxes, mode: TR.mode, dilate: TR.dilate,
        });
        TR.compare = { before: res.before, after: res.after, t: res.t, pct: 50 };
        TR.viewKind = "compare";
      } finally {
        TR.previewing = false;
        drawEraser();
      }
      return;
    }
    if (act === "tr-process") {
      const cur = trActive();
      if (!cur) return;
      const res = await sendJson(`/api/textremove/${encodeURIComponent(cur.id)}/process`, {
        boxes: TR.boxes, mode: TR.mode, dilate: TR.dilate,
        trim_start: TR.trimStart || 0, trim_end: TR.trimEnd || 0,
      });
      const idx = TR.items.findIndex(x => x.id === cur.id);
      if (idx >= 0 && res.item) TR.items[idx] = res.item;
      drawEraser();
      trEnsurePoll();
      toast("Started removing text.", "ok");
      return;
    }
    if (act === "tr-cancel") {
      const cur = trActive();
      if (!cur) return;
      const res = await sendJson(`/api/textremove/${encodeURIComponent(cur.id)}/cancel`, {});
      const idx = TR.items.findIndex(x => x.id === cur.id);
      if (idx >= 0 && res.item) TR.items[idx] = res.item;
      drawEraser();
      toast("Processing canceled.", "ok");
      return;
    }

    // ---- Downloader actions
    if (act === "dl-filter") {
      DL.platformFilter = d.p || "";
      return drawDownloader();
    }
    if (act === "dl-qual") {
      DL.quality = d.q || "best";
      $$(".dl-qpill").forEach(el => el.classList.toggle("on", el.dataset.q === DL.quality));
      return;
    }
    if (act === "dl-start") {
      const text = ($("#dlInput")?.value || DL.rawText || "").trim();
      if (!text) return toast("Paste a video link or share caption first.", "bad");
      DL.submitting = true;
      drawDownloader();
      try {
        const res = await sendJson("/api/downloads", { text, quality: DL.quality });
        DL.rawText = "";
        DL.parsed = null;
        if (res.item) S.downloads.unshift(res.item);
        toast(`Downloading from ${res.item?.platform_name || "link"}...`, "ok");
      } finally {
        DL.submitting = false;
        drawDownloader();
        dlEnsurePoll();
      }
      return;
    }
    if (act === "dl-cancel") {
      await sendJson(`/api/downloads/${encodeURIComponent(d.id)}/cancel`, {});
      return loadDownloader();
    }
    if (act === "dl-del") {
      const ok = await confirmAsk("Delete download?", "Removes the downloaded file from disk.", "Delete");
      if (!ok) return;
      await api(`/api/downloads/${encodeURIComponent(d.id)}`, { method: "DELETE" });
      S.downloads = S.downloads.filter(x => x.id !== d.id);
      return drawDownloaderListOnly();
    }
    if (act === "dl-to-eraser") {
      const res = await sendJson(`/api/downloads/${encodeURIComponent(d.id)}/to-eraser`, {});
      if (res.item && res.item.id) {
        toast("Opened in GhostEraser.", "ok");
        return go("eraser", res.item.id);
      }
      return;
    }

    // ---- Settings actions
    if (act === "set-mode") {
      const res = await sendJson(`/api/settings/platforms/${encodeURIComponent(d.p)}`, { mode: d.m }, "PUT");
      S.platforms = res.platforms || S.platforms;
      return drawSettings();
    }
    if (act === "set-browser-save") {
      const browser = $(`#setBrowser_${d.p}`)?.value || "edge";
      const res = await sendJson(`/api/settings/platforms/${encodeURIComponent(d.p)}`, { mode: "browser", browser }, "PUT");
      S.platforms = res.platforms || S.platforms;
      toast(`Saved ${browser} session for ${res.platform.name}.`, "ok");
      return drawSettings();
    }
    if (act === "set-ck-save") {
      const content = $(`#setCkTxt_${d.p}`)?.value || "";
      const res = await sendJson(`/api/settings/platforms/${encodeURIComponent(d.p)}/cookies`, { content });
      S.platforms = res.platforms || S.platforms;
      toast(`Saved ${res.platform.cookie_lines} cookies for ${res.platform.name}.`, "ok");
      return drawSettings();
    }
    if (act === "set-ck-clear") {
      const ok = await confirmAsk("Clear cookies?", "This removes the saved cookies.txt file for this platform.", "Clear");
      if (!ok) return;
      const res = await api(`/api/settings/platforms/${encodeURIComponent(d.p)}/cookies`, { method: "DELETE" });
      S.platforms = res.platforms || S.platforms;
      toast(`Cleared cookies for ${res.platform.name}.`, "ok");
      return drawSettings();
    }
    if (act === "set-api-save") {
      const api_url = $(`#setApiUrl_${d.p}`)?.value || "";
      const api_key = $(`#setApiKey_${d.p}`)?.value || "";
      const res = await sendJson(`/api/settings/platforms/${encodeURIComponent(d.p)}`, { mode: "api", api_url, api_key }, "PUT");
      S.platforms = res.platforms || S.platforms;
      toast(`Saved Extractor API for ${res.platform.name}.`, "ok");
      return drawSettings();
    }
    if (act === "set-api-clrkey") {
      const res = await sendJson(`/api/settings/platforms/${encodeURIComponent(d.p)}`, { clear_api_key: true }, "PUT");
      S.platforms = res.platforms || S.platforms;
      toast("Cleared API key.", "ok");
      return drawSettings();
    }
  } catch (err) {
    toast(err.message || "Action failed.", "bad");
  }
});

/* ============================================================ Keyboard Shortcuts */
document.addEventListener("keydown", e => {
  if (e.target.matches("input, textarea, select")) return;
  if (e.key === "?") {
    e.preventDefault();
    $("#geShortcutsDlg").showModal();
    return;
  }
  if (e.key === "Escape") {
    if ($("#geShortcutsDlg").open) return $("#geShortcutsDlg").close();
    TR.selId = null;
    TR.selIds.clear();
    if (S.view === "eraser" && trActive()) drawEraser();
    return;
  }
  if (S.view !== "eraser" || !trActive()) return;
  const vid = $("#trVid");
  if (e.key === " ") {
    e.preventDefault();
    if (vid) vid.paused ? vid.play().catch(() => {}) : vid.pause();
  } else if (e.key === "ArrowLeft" && vid) {
    e.preventDefault();
    vid.pause();
    const t = Math.max(0, (vid.currentTime || 0) - 1 / 30);
    vid.currentTime = t;
    trUpdatePlayhead(t);
  } else if (e.key === "ArrowRight" && vid) {
    e.preventDefault();
    vid.pause();
    const t = Math.min(vid.duration || 0, (vid.currentTime || 0) + 1 / 30);
    vid.currentTime = t;
    trUpdatePlayhead(t);
  } else if (e.key.toLowerCase() === "m") {
    const cur = trActive();
    const t = Number((TR.curTime || 0).toFixed(2));
    TR.markers.push({ id: "mk_" + Math.random().toString(36).slice(2, 7), t, label: `M${TR.markers.length + 1}` });
    if (cur) trSaveMarkers(cur.id);
    toast("Marker added at " + trFmtTc(t), "ok");
    drawEraser();
  } else if (e.key === "Delete" && TR.selId) {
    TR.boxes = TR.boxes.filter(x => x.id !== TR.selId);
    TR.selIds.delete(TR.selId);
    TR.selId = null;
    drawEraser();
  }
});

/* ============================================================ Init */
window.addEventListener("popstate", () => {
  const r = routeFromPath();
  go(r.view, r.tid, true);
});

(function init() {
  $$("[data-ic]").forEach(el => { el.innerHTML = ic(el.dataset.ic); });
  refreshStatus();
  const r = routeFromPath();
  go(r.view, r.tid, true);
})();
