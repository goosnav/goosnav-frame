"use strict";
// Goosnav Frame GUI. All rendering happens on the server; this page edits the
// settings object, asks for exact preview frames, and drives exports.

const TOKEN = document.querySelector('meta[name="frame-token"]').content;
const $ = (id) => document.getElementById(id);
const STORE = "goosnav-frame/v2";

let workspaceReady = false;
let workspaceTimer = null;
let workspaceWrite = Promise.resolve();
let currentMode = "single";
let DEFAULTS = null;
let isLocal = false;
let exportDirectory = "";
let settings = null;
let mediaId = null;
let mediaItems = [];
let plan = { duration: 0, fps: 24 };

// ------------------------------------------------------------------ field schema
const FIELDS = {
  "f-title": [
    ["motion.bounce", "check", "Gentle headline bounce"],
    ["motion.columns", "check", "Shift headline columns"],
    ["motion.shine", "check", "Sweep a subtle shine across letters"],
    ["motion.particles", "check", "Animate headline pixels"],
    ["motion.aura_color", "select", "Pixel style", [["ink", "Radial decay in text colour"], ["ega", "EGA blue / cyan glow"], ["phosphor", "Phosphor green glow"], ["amber", "Amber terminal glow"]]],
    ["motion.aura_spread", "select", "Glow spread", [["tight", "Tight contour"], ["wide", "Wide highlight"]]],
    ["title.visible", "check", "Show title"],
    ["title.text", "textarea", "Text"],
    ["title.uppercase", "check", "All capitals"],
    ["title.font", "font", "Font"],
    ["title.size", "range", "Size", 12, 300, 1],
    ["title.autofit", "check", "Shrink to fit"],
    ["title.color", "color", "Colour"],
    ["title.line_height", "range", "Line height", 0.7, 2, 0.01],
    ["title.letter_spacing", "range", "Letter spacing", -20, 60, 1],
    ["title.top", "range", "Top margin", 0, 600, 1],
    ["title.outline", "range", "Outline", 0, 20, 1],
    ["title.outline_color", "color", "Outline colour"],
  ],
  "f-subtitle": [
    ["subtitle.mode", "select", "Subtitle", [["off", "Off"], ["custom", "Write a subtitle"], ["script", "Choose from Goosnav ad scripts"]]],
    ["subtitle.text", "text", "Custom subtitle"],
    ["subtitle.size", "range", "Size", 12, 200, 1],
  ],
  "f-link": [
    ["link.visible", "check", "Show link"],
    ["link.text", "text", "Text"],
    ["link.font", "font", "Font"],
    ["link.size", "range", "Size", 12, 300, 1],
    ["link.color", "color", "Colour"],
    ["link.underline", "check", "Underline"],
    ["link.underline_thickness", "range", "Line weight", 1, 30, 1],
    ["link.bottom", "range", "Bottom margin", 0, 600, 1],
    ["link.outline", "range", "Outline", 0, 20, 1],
    ["link.outline_color", "color", "Outline colour"],
  ],
  "f-retro": [
    ["retro.enabled", "check", "Retro text on"],
    ["retro.pixel", "range", "Pixel size", 1, 10, 1],
    ["retro.aliased", "check", "Hard edges"],
    ["retro.rgb_split", "range", "RGB split", 0, 10, 1],
    ["retro.scanlines", "select", "Scanlines", [["off", "Off"], ["text", "Text only"], ["frame", "Whole frame"]]],
    ["retro.scanline_strength", "range", "Scanline depth", 0, 100, 1],
    ["retro.shadow", "check", "Hard shadow"],
    ["retro.shadow_color", "color", "Shadow colour"],
    ["retro.jitter", "check", "Jitter (video)"],
    ["retro.typewriter", "check", "Type on"],
    ["retro.type_speed", "range", "Letters / sec", 2, 80, 1],
    ["retro.type_delay", "range", "Type delay (s)", 0, 5, 0.1],
    ["retro.cursor", "check", "Blinking cursor"],
  ],
  "f-media": [
    ["canvas.layout", "select", "Layout", [["overlay", "Text over full-frame media"], ["stacked", "Title / media / link stacked"]]],
    ["media.fit", "select", "Fit", [["contain", "Fit inside"], ["cover", "Fill and crop"], ["stretch", "Stretch"]]],
    ["media.scale", "range", "Scale %", 10, 300, 1],
    ["media.offset_x", "range", "Move left/right", -800, 800, 1],
    ["media.video_drop", "range", "Video drop (% of canvas height)", 0, 10, 0.5],
    ["media.offset_y", "range", "Move up/down", -800, 800, 1],
    ["media.border_enabled", "check", "Add image border"],
    ["media.border_auto_skip", "check", "Skip existing colored frames"],
    ["media.border_random", "check", "Random primary colour"],
    ["media.border", "range", "Border width", 0, 80, 1],
    ["media.border_color", "color", "Border colour"],
    ["media.gap", "range", "Gap to text (stacked)", 0, 300, 1],
    ["media.scaling", "select", "Resampling", [["auto", "Auto"], ["crisp", "Crisp pixels"], ["smooth", "Smooth"]]],
    ["media.trim_start", "number", "Start at (s)", 0, 36000, 0.1],
    ["media.trim_duration", "number", "Length (s, 0 = all)", 0, 36000, 0.1],
    ["media.image_duration", "number", "Image video length (s)", 0.5, 120, 0.5],
  ],
  "f-mediafx": [
    ["media_fx.mode", "select", "Effect", [["none", "Original — no effect"], ["ps1", "Early 3D — crunchy dither"], ["web216", "1996 web GIF — 216 colors"], ["crt", "CRT — phosphor scanlines"], ["handheld", "Handheld — 4 green tones"], ["zine", "Photocopied zine — ink & paper"], ["pixelate", "Clean pixel art"], ["posterize", "Poster color"]]],
    ["media_fx.strength", "range", "Effect strength %", 0, 100, 1],
    ["media_fx.pixel", "range", "Pixel size", 1, 12, 1],
    ["media_fx.levels", "range", "Colour levels", 2, 64, 1],
  ],
  "f-canvas": [
    ["canvas.preset", "select", "Shape", [["4:5", "4:5 portrait 1080×1350"], ["1:1", "1:1 square 1080×1080"], ["9:16", "9:16 story 1080×1920"], ["16:9", "16:9 wide 1920×1080"], ["custom", "Custom"]]],
    ["canvas.width", "number", "Width", 64, 4096, 2],
    ["canvas.height", "number", "Height", 64, 4096, 2],
    ["canvas.background", "color", "Background"],
    ["canvas.side_margin", "range", "Side margin", 0, 400, 1],
  ],
  "f-export": [
    ["export.format", "select", "Format", [["auto", "Automatic (photo PNG / video MP4)"], ["mp4", "MP4 video"], ["png", "PNG still (current time)"]]],
    ["export.duration", "number", "Video seconds (0 = source)", 0, 600, 0.1],
    ["music.start", "range", "Song start (s)", 0, 300, 0.1],
    ["music.fade", "range", "Song fade-out (s)", 0, 10, 0.1],
    ["music.mode", "select", "Soundtrack", [["source", "Original audio"], ["off", "Silent"], ["track", "Choose one song"], ["random", "Random library song"]]],
    ["export.quality", "select", "Quality", [["high", "High"], ["medium", "Medium"], ["small", "Small file"]]],
    ["export.fps", "number", "Frame rate (0 = source)", 0, 60, 1],
  ],
};

let FONTS = [];

function get(obj, path) { return path.split(".").reduce((o, k) => (o ? o[k] : undefined), obj); }
function set(obj, path, v) {
  const ks = path.split("."); let o = obj;
  for (const k of ks.slice(0, -1)) o = o[k] = o[k] || {};
  o[ks[ks.length - 1]] = v;
}
function clone(o) { return JSON.parse(JSON.stringify(o)); }
function merge(base, over) {
  const out = clone(base);
  for (const [k, v] of Object.entries(over || {})) {
    if (v && typeof v === "object" && !Array.isArray(v) && typeof out[k] === "object") out[k] = merge(out[k], v);
    else if (k in out) out[k] = v;
  }
  return out;
}

// ------------------------------------------------------------------ api
async function api(path, opts = {}) {
  const headers = Object.assign({ "X-Frame-Token": TOKEN }, opts.headers || {});
  if (opts.json !== undefined) { headers["Content-Type"] = "application/json"; opts.body = JSON.stringify(opts.json); }
  const res = await fetch(path, { method: opts.method || "GET", headers, body: opts.body, signal: opts.signal });
  if (!res.ok) {
    let msg = res.status + " " + res.statusText;
    try { const j = await res.json(); msg = j.error.message; } catch (e) { /* not json */ }
    const error = new Error(msg); error.status = res.status; throw error;
  }
  return opts.raw ? res : res.json();
}

function status(msg, err = false) {
  const el = $("status"); el.textContent = msg || ""; el.classList.toggle("err", !!err); delete el.dataset.src;
}

// ------------------------------------------------------------------ form
function buildForm() {
  for (const [boxId, fields] of Object.entries(FIELDS)) {
    const box = $(boxId); box.innerHTML = "";
    for (const [path, type, label, a, b, c] of fields) {
      const row = document.createElement("label");
      row.className = "field" + (type === "textarea" ? " wide" : "") + (type === "check" ? " check" : "");
      const cap = document.createElement("span"); cap.textContent = label; row.appendChild(cap);
      let input;
      if (type === "textarea") {
        input = document.createElement("textarea"); input.rows = 3;
      } else if (type === "select" || type === "font") {
        input = document.createElement("select");
        const opts = type === "font" ? FONTS.map((f) => [f.id, f.label]) : a;
        for (const [v, t] of opts) { const o = document.createElement("option"); o.value = v; o.textContent = t; input.appendChild(o); }
      } else if (type === "range") {
        const pair = document.createElement("div"); pair.className = "pair";
        const r = document.createElement("input"); r.type = "range"; r.min = a; r.max = b; r.step = c;
        const n = document.createElement("input"); n.type = "number"; n.min = a; n.max = b; n.step = c;
        r.dataset.path = n.dataset.path = path; r.dataset.kind = n.dataset.kind = "num";
        r.addEventListener("input", () => { n.value = r.value; onField(path, +r.value); });
        n.addEventListener("input", () => {
          if (!n.validity.valid || !n.value) return;
          r.value = n.value; onField(path, +n.value);
        });
        pair.append(r, n); row.appendChild(pair); box.appendChild(row);
        continue;
      } else {
        input = document.createElement("input");
        input.type = type === "check" ? "checkbox" : type === "number" ? "number" : type === "color" ? "color" : "text";
        if (type === "number") { input.min = a; input.max = b; input.step = c; }
      }
      input.setAttribute("aria-label", label);
      input.dataset.path = path;
      input.dataset.kind = type === "check" ? "bool" : type === "number" ? "num" : "str";
      const ev = ["text", "textarea", "color", "number"].includes(type) ? "input" : "change";
      input.addEventListener(ev, () => {
        if (type === "number" && (!input.validity.valid || !input.value)) return;
        const v = input.dataset.kind === "bool" ? input.checked : input.dataset.kind === "num" ? +input.value : input.value;
        onField(path, v);
      });
      row.appendChild(input); box.appendChild(row);
    }
  }
}

function fillForm() {
  document.querySelectorAll("[data-path]").forEach((el) => {
    const v = get(settings, el.dataset.path);
    if (el.type === "checkbox") el.checked = !!v; else el.value = v;
  });
  const photo = settings.export.format === "png";
  document.querySelector('[data-path="motion.aura_spread"]').closest("label").hidden =
    !settings.motion.particles || settings.motion.aura_color === "ink";
  document.querySelector('[data-path="subtitle.text"]').closest("label").hidden = settings.subtitle.mode !== "custom";
  document.querySelector('[data-path="subtitle.size"]').closest("label").hidden = settings.subtitle.mode === "off";
  for (const path of ["music.mode", "export.duration", "export.fps", "export.quality"]) {
    document.querySelector(`[data-path="${path}"]`).closest("label").hidden = photo;
  }
  for (const path of ["music.start", "music.fade"]) {
    const field = document.querySelector('[data-path="' + path + '"]').closest(".field");
    field.hidden = photo || !["track", "random"].includes(settings.music.mode);
  }
  $("trackRow").hidden = photo || settings.music.mode !== "track";
  $("trackSelect").value = settings.music.track;
  const custom = settings.canvas.preset === "custom";
  document.querySelectorAll('[data-path="canvas.width"],[data-path="canvas.height"]').forEach((el) => (el.disabled = !custom));
}

const PRESETS = { "4:5": [1080, 1350], "1:1": [1080, 1080], "9:16": [1080, 1920], "16:9": [1920, 1080] };

function onField(path, value) {
  set(settings, path, value);
  if (path === "media.border_random" && value) { settings.media.border_enabled = true; fillForm(); }
  if (path === "canvas.preset" && PRESETS[value]) { settings.canvas.width = PRESETS[value][0]; settings.canvas.height = PRESETS[value][1]; fillForm(); }
  if (["canvas.preset", "export.format", "music.mode", "subtitle.mode", "motion.particles", "motion.aura_color"].includes(path)) fillForm();
  if (path.startsWith("media.trim") || path === "media.image_duration" || path.startsWith("export.")) refreshPlan();
  save(); schedulePreview();
}

function save() {
  localStorage.setItem(STORE, JSON.stringify({ settings, mediaId, xpTextDefaults: true, imageDefaults: true }));
  scheduleWorkspaceSave();
}
function workspaceSnapshot() {
  let batch = {};
  try { batch = JSON.parse(localStorage.getItem(STORE + "/batch") || "{}"); } catch (_) {}
  return { settings, mediaId, xpTextDefaults: true, imageDefaults: true, mode: currentMode, batch };
}
function scheduleWorkspaceSave() {
  if (!workspaceReady) return;
  clearTimeout(workspaceTimer);
  workspaceTimer = setTimeout(flushWorkspace, 250);
}
function flushWorkspace() {
  if (!workspaceReady) return Promise.resolve();
  clearTimeout(workspaceTimer);
  const snapshot = clone(workspaceSnapshot());
  workspaceWrite = workspaceWrite.catch(() => {}).then(() => api("/api/workspace", { method: "POST", json: snapshot }));
  workspaceWrite.catch(e => status("Could not save settings: " + e.message, true));
  return workspaceWrite;
}
window.addEventListener("pagehide", () => {
  if (!workspaceReady) return;
  const snapshot = workspaceSnapshot();
  if (JSON.stringify(snapshot).length > 55000) delete snapshot.batch.uploads;
  fetch("/api/workspace", { method: "POST", keepalive: true,
    headers: { "Content-Type": "application/json", "X-Frame-Token": TOKEN }, body: JSON.stringify(snapshot) }).catch(() => {});
});

// ------------------------------------------------------------------ preview
let pvTimer = null, pvBusy = false, pvAgain = false, pvUrl = null;
function schedulePreview(delay = 120) { clearTimeout(pvTimer); pvTimer = setTimeout(renderPreview, delay); }

async function renderPreview() {
  if (pvBusy) { pvAgain = true; return; }
  pvBusy = true; $("busy").hidden = false;
  settings.export.time = +$("time").value;
  try {
    const res = await api("/api/preview", { method: "POST", json: { settings, media_id: mediaId, t: +$("time").value }, raw: true });
    const blob = await res.blob();
    if (pvUrl) URL.revokeObjectURL(pvUrl);
    pvUrl = URL.createObjectURL(blob);
    $("preview").src = pvUrl;
    if ($("status").dataset.src === "preview") status("");
  } catch (e) {
    status("Preview failed: " + e.message, true); $("status").dataset.src = "preview";
  } finally {
    pvBusy = false; $("busy").hidden = true;
    if (pvAgain) { pvAgain = false; renderPreview(); }
  }
}

async function refreshPlan() {
  try {
    plan = await api("/api/plan", { method: "POST", json: { settings, media_id: mediaId } });
    const t = $("time"); t.max = Math.max(0.01, plan.duration - 1 / plan.fps).toFixed(2);
    if (+t.value > +t.max) t.value = t.max;
    $("tlabel").textContent = (+t.value).toFixed(2) + " s";
    const item = mediaItems.find((m) => m.id === mediaId);
    const what = !item ? "No media: text only" : item.info.kind === "image" ? "Image" : "Video";
    const png = settings.export.format === "png" || (settings.export.format === "auto" && (!item || item.info.kind === "image"));
    $("planInfo").textContent = png ? `${what} · PNG image, ${settings.canvas.width}×${settings.canvas.height}` : `${what} · MP4 will be ${plan.duration.toFixed(2)} s at ${+plan.fps.toFixed(2)} fps (${plan.frames} frames), ${settings.canvas.width}×${settings.canvas.height}`;
  } catch (e) { status(e.message, true); }
}

$("time").addEventListener("input", () => { $("tlabel").textContent = (+$("time").value).toFixed(2) + " s"; schedulePreview(60); });

// ------------------------------------------------------------------ jobs
async function runJob(quick, bar, onDone) {
  const job = await api("/api/export", { method: "POST", json: { settings, media_id: mediaId, quick } });
  bar.hidden = false; const fill = bar.querySelector("span"); fill.style.width = "0";
  return new Promise((resolve, reject) => {
    const tick = async () => {
      try {
        const j = await api("/api/jobs/" + job.id);
        fill.style.width = Math.round(j.progress * 100) + "%";
        if (j.state === "done") { bar.hidden = true; await onDone(j); resolve(j); return; }
        if (j.state === "failed") { bar.hidden = true; reject(new Error(j.error || "Render failed")); return; }
        if (j.state === "cancelled") { bar.hidden = true; reject(new Error("Cancelled")); return; }
        setTimeout(tick, 400);
      } catch (e) { bar.hidden = true; reject(e); }
    };
    tick();
    currentJob = job.id;
  });
}
let currentJob = null;

$("quick").addEventListener("click", async () => {
  $("quick").disabled = true; status("Rendering a quick half-size preview video…");
  try {
    await runJob(true, $("exportBar"), (j) => {
      const v = $("pvideo"); v.src = "/api/previews/" + encodeURIComponent(j.output) + "?inline=1";
      v.hidden = false; $("preview").hidden = true; $("backToFrame").hidden = false; v.play().catch(() => {});
      status("Preview video (half size). Export makes the full-quality file.");
    });
  } catch (e) { status(e.message, true); }
  $("quick").disabled = false;
});
$("backToFrame").addEventListener("click", () => {
  const v = $("pvideo"); v.pause(); v.hidden = true; $("preview").hidden = false; $("backToFrame").hidden = true;
});

$("exportBtn").addEventListener("click", async () => {
  $("exportBtn").disabled = true; $("cancelBtn").hidden = false; status("Exporting…");
  settings.export.time = +$("time").value;
  try {
    await runJob(false, $("exportBar"), async (j) => {
      await loadExports(); status("Exported " + j.output);
    });
  } catch (e) { status(e.message, e.message !== "Cancelled"); }
  $("exportBtn").disabled = false; $("cancelBtn").hidden = true;
});
$("cancelBtn").addEventListener("click", () => { if (currentJob) api("/api/jobs/" + currentJob + "/cancel", { method: "POST", json: {} }); });

async function loadExports() {
  const { items } = await api("/api/exports");
  const ul = $("exports"); ul.innerHTML = "";
  for (const it of items.slice(0, 30)) {
    const li = document.createElement("li");
    const name = document.createElement("span"); name.className = "name"; name.textContent = it.name; name.title = it.name;
    const size = document.createElement("span"); size.className = "muted"; size.textContent = (it.size / 1048576).toFixed(1) + " MB";
    const view = document.createElement("a"); view.href = "/api/exports/" + encodeURIComponent(it.name) + "?inline=1"; view.target = "_blank"; view.textContent = "View";
    const dl = document.createElement("a"); dl.href = "/api/exports/" + encodeURIComponent(it.name); dl.textContent = "Download"; dl.setAttribute("download", it.name);
    const del = document.createElement("button"); del.className = "ghost"; del.textContent = "×"; del.title = "Delete";
    del.addEventListener("click", async () => { if (confirm("Delete " + it.name + "?")) { await api("/api/exports/" + encodeURIComponent(it.name), { method: "DELETE" }); loadExports(); } });
    li.append(name, size, view, dl, del); ul.appendChild(li);
  }
  if (!items.length) ul.innerHTML = '<li class="muted">No exports yet.</li>';
}

// ------------------------------------------------------------------ media
async function loadMedia(refresh = false) {
  const { items } = await api("/api/media" + (refresh ? "?refresh=1" : ""));
  mediaItems = items; drawMedia();
}

function drawMedia() {
  const grid = $("mediaGrid"); grid.innerHTML = "";
  const f = $("mediaFilter").value.trim().toLowerCase();
  for (const it of mediaItems) {
    if (it.source === "product") continue;
    if (f && !(it.name + " " + it.folder).toLowerCase().includes(f)) continue;
    const b = document.createElement("button"); b.className = "tile" + (it.id === mediaId ? " on" : ""); b.type = "button";
    b.title = it.folder ? it.folder + " / " + it.name : it.name;
    const img = document.createElement("img"); img.loading = "lazy"; img.alt = ""; img.src = "/api/media/" + it.id + "/thumb";
    const cap = document.createElement("span"); cap.className = "cap"; cap.textContent = it.name;
    const kind = document.createElement("span"); kind.className = "kind";
    kind.textContent = it.info.kind === "video" ? it.info.duration.toFixed(1) + "s" : "IMG";
    b.append(img, cap, kind);
    if (it.source === "upload") {
      const del = document.createElement("span"); del.className = "del button"; del.textContent = "×"; del.title = "Remove upload";
      del.addEventListener("click", async (ev) => {
        ev.stopPropagation();
        if (!confirm("Remove " + it.name + " from uploads?")) return;
        await api("/api/media/" + it.id, { method: "DELETE" });
        if (mediaId === it.id) selectMedia(null);
        loadMedia();
      });
      b.appendChild(del);
    }
    b.addEventListener("click", () => selectMedia(it.id));
    grid.appendChild(b);
  }
  drawProducts();
  const cur = mediaItems.find((m) => m.id === mediaId);
  $("mediaInfo").textContent = cur
    ? `${cur.name} · ${cur.info.width}×${cur.info.height}` + (cur.info.kind === "video" ? ` · ${cur.info.duration.toFixed(2)} s · ${cur.info.fps} fps${cur.info.has_audio ? " · audio" : ""}` : "")
    : "";
}

function drawProducts() {
  const products = mediaItems.filter(item => item.source === "product");
  const batch = currentMode === "batch";
  $("productCount").textContent = products.length ? `(${products.length})` : "";
  $("productActions").hidden = !batch;
  $("productGrid").replaceChildren(...products.map(item => {
    const chosen = batch ? batchUploads.some(i => i.id === item.id) : mediaId === item.id;
    const tile = document.createElement("button");
    tile.className = "tile" + (chosen ? " on" : "");
    tile.setAttribute("aria-pressed", String(chosen));
    tile.title = item.name;
    const img = document.createElement("img");
    img.alt = ""; img.loading = "lazy"; img.src = "/api/media/" + item.id + "/thumb";
    const name = document.createElement("span"); name.className = "cap"; name.textContent = item.name;
    tile.append(img, name);
    tile.onclick = () => {
      if (batch) {
        if (chosen) batchUploads = batchUploads.filter(i => i.id !== item.id);
        else batchUploads.push({id: item.id, name: item.name});
        drawBatchSelection(); saveBatch();
      }
      selectMedia(item.id);
    };
    return tile;
  }));
}
$("allProducts").onclick = () => {
  const products = mediaItems.filter(i => i.source === "product");
  batchUploads = [...batchUploads.filter(i => !i.id.startsWith("model-")), ...products.map(({id,name}) => ({id,name}))];
  drawBatchSelection(); saveBatch();
  if (products.length) selectMedia(products[0].id);
};
$("clearProducts").onclick = () => {
  batchUploads = batchUploads.filter(i => !i.id.startsWith("model-"));
  drawBatchSelection(); saveBatch();
};

function selectMedia(id) {
  mediaId = id; $("time").value = 0; $("tlabel").textContent = "0.00 s";
  save(); drawMedia(); refreshPlan(); schedulePreview(0);
}

function upload(file) {
  if (!file) return;
  const bar = $("uploadBar"); const fill = bar.querySelector("span"); bar.hidden = false; fill.style.width = "0";
  status("Uploading " + file.name + "…");
  const xhr = new XMLHttpRequest();
  xhr.open("PUT", "/api/upload?name=" + encodeURIComponent(file.name));
  xhr.setRequestHeader("X-Frame-Token", TOKEN);
  xhr.setRequestHeader("Content-Type", "application/octet-stream");
  xhr.upload.onprogress = (e) => { if (e.lengthComputable) fill.style.width = Math.round((e.loaded / e.total) * 100) + "%"; };
  xhr.onload = async () => {
    bar.hidden = true;
    if (xhr.status !== 200) {
      let msg = "Upload failed"; try { msg = JSON.parse(xhr.responseText).error.message; } catch (e) { /* keep */ }
      status(msg, true); return;
    }
    const item = JSON.parse(xhr.responseText);
    await loadMedia(); selectMedia(item.id); status("Uploaded " + file.name);
  };
  xhr.onerror = () => { bar.hidden = true; status("Upload failed: connection lost", true); };
  xhr.send(file);
}

$("file").addEventListener("change", (e) => { upload(e.target.files[0]); e.target.value = ""; });
$("noMedia").addEventListener("click", () => selectMedia(null));
$("refreshMedia").addEventListener("click", () => loadMedia(true));
$("mediaFilter").addEventListener("input", drawMedia);

let dragDepth = 0;
window.addEventListener("dragenter", (e) => { e.preventDefault(); dragDepth++; $("dropHint").hidden = false; });
window.addEventListener("dragleave", () => { if (--dragDepth <= 0) { dragDepth = 0; $("dropHint").hidden = true; } });
window.addEventListener("dragover", (e) => e.preventDefault());
window.addEventListener("drop", (e) => {
  e.preventDefault(); dragDepth = 0; $("dropHint").hidden = true;
  if (currentMode === "batch" || e.dataTransfer.files.length > 1) { uploadBatch(e.dataTransfer.files); return; }
  const f = e.dataTransfer.files[0];
  if (!f) return;
  if (/\.(ttf|otf|ttc)$/i.test(f.name)) uploadFont(f); else upload(f);
});

// ------------------------------------------------------------------ fonts
async function uploadFont(file) {
  try {
    const res = await api("/api/fonts?name=" + encodeURIComponent(file.name), { method: "PUT", body: file, headers: { "Content-Type": "application/octet-stream" } });
    FONTS = res.fonts; buildForm(); fillForm(); status("Added font " + res.font.label);
  } catch (e) { status(e.message, true); }
}
$("fontFile").addEventListener("change", (e) => { uploadFont(e.target.files[0]); e.target.value = ""; });

// ------------------------------------------------------------------ presets
let PRESET_DATA = {};
function drawPresets() {
  const sel = $("presetSelect"); sel.innerHTML = '<option value="">Saved presets…</option>';
  for (const name of Object.keys(PRESET_DATA).sort()) { const o = document.createElement("option"); o.value = o.textContent = name; sel.appendChild(o); }
}
$("presetSave").addEventListener("click", async () => {
  const name = $("presetName").value.trim(); if (!name) { status("Name the preset first", true); return; }
  PRESET_DATA = (await api("/api/presets", { method: "POST", json: { name, settings } })).presets;
  drawPresets(); $("presetSelect").value = name; status("Saved preset " + name);
});
$("presetLoad").addEventListener("click", () => {
  const p = PRESET_DATA[$("presetSelect").value]; if (!p) return;
  settings = merge(DEFAULTS, p); fillForm(); save(); refreshPlan(); schedulePreview(0); status("Loaded preset");
});
$("presetDelete").addEventListener("click", async () => {
  const name = $("presetSelect").value; if (!name || !confirm("Delete preset " + name + "?")) return;
  PRESET_DATA = (await api("/api/presets/" + encodeURIComponent(name), { method: "DELETE" })).presets; drawPresets();
});
$("resetAll").addEventListener("click", () => {
  if (!confirm("Reset every setting to the defaults?")) return;
  settings = clone(DEFAULTS); fillForm(); save(); refreshPlan(); schedulePreview(0);
});

// ------------------------------------------------------------------ host-only
$("quit").addEventListener("click", async () => {
  if (!confirm("Stop Goosnav Frame? Other devices will lose access too.")) return;
  await flushWorkspace();
  await api("/api/quit", { method: "POST", json: {} }).catch(() => {});
  document.body.innerHTML = "<p style='padding:24px'>Goosnav Frame has stopped. You can close this tab.</p>";
});
$("rootsSave").addEventListener("click", async () => {
  const roots = $("roots").value.split("\n").map((s) => s.trim()).filter(Boolean);
  const res = await api("/api/library", { method: "POST", json: { roots } });
  $("roots").value = res.roots.join("\n"); await loadMedia(true); status("Library folders saved (" + res.roots.length + ")");
});

function workflow(batch) {
  currentMode = batch ? "batch" : "single";
  drawProducts();
  scheduleWorkspaceSave();
  $("singleMedia").hidden = batch;
  $("singleExport").hidden = batch;
  $("batchBox").hidden = !batch;
  $("batchExport").hidden = !batch;
  $("singleMode").classList.toggle("primary", !batch);
  $("folderMode").classList.toggle("primary", batch);
  $("singleMode").setAttribute("aria-pressed", String(!batch));
  $("folderMode").setAttribute("aria-pressed", String(batch));
}
$("singleMode").addEventListener("click", () => workflow(false));
$("folderMode").addEventListener("click", () => workflow(true));
async function inspectFolder() {
  $("folderSummary").textContent = "Reading folder…";
  try {
    const data = await api("/api/folder", { method: "POST", json: { folder: $("batchFolder").value } });
    $("batchFolder").value = data.folder;
    $("folderSummary").textContent = `${data.images} images + ${data.videos} videos. ` + (data.sample ? `Preview: ${data.sample.name}.` : "No readable preview found.");
    if (data.sample) { await loadMedia(); selectMedia(data.sample.id); }
    else selectMedia(null);
    batchSource = "folder"; batchUploads = batchUploads.filter(i => i.id.startsWith("model-")); $("batchUploadStatus").textContent = ""; drawBatchSelection();
    saveBatch();
  } catch (e) { $("folderSummary").textContent = e.message; }
}
$("inspectFolder").addEventListener("click", inspectFolder);
async function choosePath(button, field, kind, inspect = false) {
  button.disabled = true;
  try {
    const result = await api("/api/choose-path", { method: "POST", json: { kind } });
    if (result.path) { $(field).value = result.path; saveBatch(); if (inspect) await inspectFolder(); }
  } catch (e) { $("folderSummary").textContent = e.message; }
  finally { button.disabled = false; }
}
$("chooseFolder").addEventListener("click", e => choosePath(e.currentTarget, "batchFolder", "folder", true));
$("chooseOutput").addEventListener("click", e => choosePath(e.currentTarget, "batchOutput", "folder"));


let batchUploads = [];
let captionUploads = [];
let batchSource = "uploads";
let batchUploading = false;
let batchLastJob = null;
let batchLastDestination = "";
function drawBatchSelection() {
  drawProducts();
  const hasFolder = batchSource === "folder" && $("batchFolder").value.trim() !== "";
  $("selectedFolder").hidden = !hasFolder;
  $("selectedFolderName").textContent = hasFolder ? $("batchFolder").value : "";
  $("clearSelection").hidden = batchUploads.length + Number(hasFolder) < 2;
  $("countRow").hidden = $("quantityMode").value !== "count";
  $("captionOptions").hidden = $("captionMode").value !== "random";
  $("batchSelection").replaceChildren(...batchUploads.map(item => {
    const row = document.createElement("li");
    const preview = document.createElement("button"); preview.className = "ghost batch-name";
    preview.textContent = item.name; preview.addEventListener("click", () => selectMedia(item.id));
    const remove = document.createElement("button"); remove.textContent = "×";
    remove.setAttribute("aria-label", "Remove " + item.name);
    remove.addEventListener("click", () => { batchUploads = batchUploads.filter(i => i.id !== item.id); drawBatchSelection(); saveBatch(); });
    row.append(preview, remove); return row;
  }));
  $("batchOutput").placeholder = batchSource === "folder" && $("batchFolder").value
    ? $("batchFolder").value
    : exportDirectory;
  if ($("quantityMode").value === "count") {
    $("batchBtn").textContent = "Export " + ($("postCount").value || "…") + " posts";
    return;
  }
  $("batchBtn").textContent = batchSource === "folder" ? "Export folder" : `Export batch${batchUploads.length ? " (" + batchUploads.length + ")" : ""}`;
}
function removeBatchFolder() {
  batchSource = "uploads"; $("batchFolder").value = ""; $("folderSummary").textContent = "";
  drawBatchSelection(); saveBatch();
}
$("removeFolder").onclick = removeBatchFolder;
$("clearSelection").onclick = () => {
  batchUploads = []; $("batchUploadStatus").textContent = "";
  removeBatchFolder(); selectMedia(null);
};
async function uploadBatch(files) {
  if (batchUploading) return;
  workflow(true); $("folderSummary").textContent = ""; batchSource = "uploads"; batchUploading = true; $("batchBtn").disabled = true;
  $("batchFiles").disabled = $("batchUploadFolder").disabled = true;
  const selected = Array.from(files).filter(f => /\.(png|jpe?g|webp|bmp|tiff?|mp4|mov|m4v|webm|mkv|avi|gif)$/i.test(f.name));
  let failed = 0;
  try {
    for (const [i, file] of selected.entries()) {
      $("batchUploadStatus").textContent = `Uploading ${i+1} / ${selected.length}`;
      try {
        const item = await api("/api/upload?name=" + encodeURIComponent(file.name), { method: "PUT", body: file,
          headers: { "Content-Type": "application/octet-stream" } });
        batchUploads.push(item); drawBatchSelection();
      } catch (e) { failed++; $("batchStatus").textContent = file.name + ": " + e.message; }
    }
    await loadMedia(); if (batchUploads.length) selectMedia(batchUploads[0].id);
    saveBatch();
    $("batchUploadStatus").textContent = `${batchUploads.length} files` + (failed ? ` · ${failed} failed` : "");
  } finally { batchUploading = false; $("batchBtn").disabled = false; $("batchFiles").disabled = $("batchUploadFolder").disabled = false; }
}
$("batchFiles").addEventListener("change", e => { uploadBatch(e.target.files); e.target.value = ""; });
$("batchUploadFolder").addEventListener("change", e => { uploadBatch(e.target.files); e.target.value = ""; });

// Folder batch state is separate from single-file previews and exports.
let batchJob = null;
function saveBatch() {
  const data = { job: batchJob, lastJob: batchLastJob, destination: batchLastDestination, uploads: batchUploads, captionUploads, source: batchSource };
  for (const id of ["batchFolder", "batchOutput", "captionMode", "captionFile", "quantityMode", "postCount"]) data[id] = $(id).value;
  localStorage.setItem(STORE + "/batch", JSON.stringify(data));
  scheduleWorkspaceSave();
}
async function watchBatch(id) {
  batchJob = id; batchLastJob = id; saveBatch();
  $("openBatchFolder").hidden = true;
  $("batchBtn").disabled = true; $("batchCancel").hidden = false; $("batchBar").hidden = false;
  try {
    while (true) {
      const j = await api("/api/jobs/" + id);
      $("batchBar").querySelector("span").style.width = Math.round(j.progress * 100) + "%";
      const successes = j.results.filter(r => !r.error).length;
      $("batchStatus").textContent = `${successes} / ${j.total} exported${j.results.length - successes ? ", " + (j.results.length - successes) + " failed" : ""}` + (j.error ? " — " + j.error : "");
      $("batchResults").replaceChildren(...j.results.map(r => {
        const li = document.createElement("li");
        li.textContent = r.error ? r.source.split(/[\\/]/).pop() + ": " + r.error : r.output.split(/[\\/]/).pop();
        return li;
      }));
      if (["done", "failed", "cancelled"].includes(j.state)) {
        if (successes) {
          batchLastDestination = j.destination;
          $("batchSavedTo").textContent = "Saved to " + j.destination;
          $("openBatchFolder").hidden = !isLocal;
        }
        break;
      }
      await new Promise(resolve => setTimeout(resolve, 600));
    }
  } catch (e) {
    $("batchStatus").textContent = e.status === 404 && batchLastDestination ? "" : e.message;
    if (batchLastDestination) $("batchSavedTo").textContent = "Last saved to " + batchLastDestination;
  }
  finally {
    batchJob = null; saveBatch(); $("batchBtn").disabled = false;
    $("batchCancel").hidden = true; $("batchBar").hidden = true;
  }
}
$("batchBtn").addEventListener("click", async () => {
  $("batchBtn").disabled = true;
  try {
    const job = await api(batchSource === "uploads" ? "/api/batch-uploads" : "/api/batch", { method: "POST", json: {
      media_ids: batchUploads.map(i => i.id),
      settings, folder: $("batchFolder").value, output: $("batchOutput").value,
      caption_mode: $("captionMode").value,
      caption_files: $("captionFile").value.split("\n").map(s => s.trim()).filter(Boolean),
      caption_ids: captionUploads.map(item => item.id),
      count: $("quantityMode").value === "count" ? Number($("postCount").value) : null
    }});
    batchLastDestination = ""; $("batchSavedTo").textContent = "";
    await watchBatch(job.id);
  } catch (e) { $("batchStatus").textContent = e.message; $("batchBtn").disabled = false; }
});
$("batchCancel").addEventListener("click", async () => {
  if (batchJob) await api("/api/jobs/" + batchJob + "/cancel", { method: "POST", json: {} });
});

for (const id of ["batchFolder", "batchOutput", "captionMode", "captionFile", "quantityMode", "postCount"]) {
  $(id).addEventListener("input", () => { drawBatchSelection(); drawCaptions(); saveBatch(); });
  $(id).addEventListener("change", saveBatch);
}

$("openBatchFolder").addEventListener("click", async () => {
  if (!batchLastJob) return;
  try { await api("/api/jobs/" + batchLastJob + "/open-folder", { method: "POST", json: {} }); }
  catch (e) { $("batchStatus").textContent = e.message; }
});

function drawCaptions() {
  $("captionList").replaceChildren(...captionUploads.map(item => {
    const row = document.createElement("li");
    const name = document.createElement("span"); name.className = "name"; name.textContent = item.name;
    const remove = document.createElement("button"); remove.textContent = "×"; remove.setAttribute("aria-label", "Remove " + item.name);
    remove.onclick = () => { captionUploads = captionUploads.filter(i => i.id !== item.id); drawCaptions(); saveBatch(); };
    row.append(name, remove); return row;
  }));
  $("captionHint").textContent = captionUploads.length || $("captionFile").value.trim() ? "" : "Using the Goosnav phrasebook.";
}
$("captionUpload").onchange = async e => {
  const input = e.target;
  try {
    for (const file of input.files) {
      const item = await api("/api/captions?name=" + encodeURIComponent(file.name), {method:"PUT", body:file});
      if (!captionUploads.some(source => source.id === item.id)) captionUploads.push(item);
    }
  } catch (err) { status(err.message, true); }
  finally { input.value = ""; drawCaptions(); saveBatch(); }
};
$("trackSelect").onchange = e => { settings.music.track = e.target.value; save(); };
$("audioFile").onchange = async e => {
  const input = e.target, file = input.files[0];
  if (!file) return;
  try {
    const item = await api("/api/audio?name=" + encodeURIComponent(file.name), {method:"PUT", body:file});
    if (!Array.from($("trackSelect").options).some(o => o.value === item.id)) $("trackSelect").add(new Option(item.name, item.id));
    settings.music.track = item.id; fillForm(); save();
  } catch (err) { status(err.message, true); }
  finally { input.value = ""; }
};

// ------------------------------------------------------------------ boot
(async function boot() {
  try {
    const st = await api("/api/state");
    isLocal = st.local; exportDirectory = st.export_directory || "";
    $("trackSelect").add(new Option("Select a song…", ""));
    for (const track of st.tracks) $("trackSelect").add(new Option(track.name, track.id));
    DEFAULTS = st.defaults; FONTS = st.fonts; PRESET_DATA = st.presets;
    let saved = {}; try { saved = JSON.parse(localStorage.getItem(STORE) || "{}"); } catch (e) { saved = {}; }
    saved = st.workspace || saved;
    settings = merge(DEFAULTS, saved.settings || {});
    if (!saved.xpTextDefaults && saved.settings?.title?.font === "heros-bold") {
      const legacyRetro = { ...DEFAULTS.retro, enabled: false, pixel: 3 };
      if (Object.entries(legacyRetro).every(([k, v]) => settings.retro[k] === v)) {
        settings.title.font = DEFAULTS.title.font;
        settings.retro = { ...DEFAULTS.retro };
      }
    }
    if (!saved.imageDefaults) {
      settings.canvas.layout = "stacked";
      settings.media.fit = "contain";
      settings.media.scale = 100;
      settings.media.offset_x = settings.media.offset_y = 0;
      settings.export.format = "auto";
    }
    mediaId = saved.mediaId || null;
    if (st.lan.length) $("lan").textContent = "Other devices: " + st.lan.join("  ");
    if (st.local) { $("quit").hidden = false; $("libraryBox").hidden = false; $("roots").value = (st.library_roots || []).join("\n"); }
    if (st.local) {
      $("chooseFolder").hidden = false;
      $("browserFolder").hidden = true;
      $("batchDestination").hidden = false;
      $("hostFolders").hidden = false;
      $("captionPaths").hidden = false;
    }
    let batchSaved = {};
    try { batchSaved = JSON.parse(localStorage.getItem(STORE + "/batch") || "{}"); } catch (_) {}
    batchSaved = st.workspace?.batch || batchSaved;
    batchUploads = Array.isArray(batchSaved.uploads) ? batchSaved.uploads : [];
    captionUploads = batchSaved.captionUploads || [];
    batchSource = st.local && batchSaved.source === "folder" ? "folder" : "uploads";
    for (const id of ["batchFolder", "batchOutput", "captionMode", "captionFile", "quantityMode", "postCount"]) {
      if (batchSaved[id]) $(id).value = batchSaved[id];
    }
    drawCaptions(); drawBatchSelection();
    batchLastJob = batchSaved.lastJob || null; batchLastDestination = batchSaved.destination || "";
    buildForm(); fillForm(); drawPresets();
    await loadMedia();
    batchUploads = batchUploads.filter(i => mediaItems.some(m => m.id === i.id)); drawBatchSelection();
    if (mediaId && !mediaItems.some((m) => m.id === mediaId)) mediaId = null;
    drawMedia(); await refreshPlan(); renderPreview(); loadExports();
    workflow(saved.mode ? saved.mode === "batch" : batchUploads.length > 0 || batchSource === "folder");
    workspaceReady = true; save(); saveBatch();
    document.querySelector(".panel").inert = false;
    if (batchSaved.job || batchLastJob) {
      if (batchSaved.job) workflow(true);
      watchBatch(batchSaved.job || batchLastJob);
    }
  } catch (e) { status("Could not start: " + e.message, true); }
})();
