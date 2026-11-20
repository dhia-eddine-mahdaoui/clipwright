// Clipwright Studio — a small, dependency-free single page app.

const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];
const view = $("#view");

const api = async (path, opts = {}) => {
  const init = { ...opts, headers: { ...(opts.headers || {}) } };
  if (opts.json !== undefined) {
    init.method = init.method || "POST";
    init.headers["Content-Type"] = "application/json";
    init.body = JSON.stringify(opts.json);
  }
  const res = await fetch(path, init);
  const text = await res.text();
  let data;
  try { data = text ? JSON.parse(text) : null; } catch { data = text; }
  if (!res.ok) throw new Error((data && data.detail) || res.statusText);
  return data;
};

const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const fmt = (t) => {
  t = Math.max(0, t || 0);
  const h = Math.floor(t / 3600), m = Math.floor((t % 3600) / 60), s = Math.floor(t % 60);
  return h ? `${h}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}` : `${m}:${String(s).padStart(2, "0")}`;
};
const fmtD = (t) => (t < 60 ? `${Math.round(t)}s` : `${Math.floor(t / 60)}m ${Math.round(t % 60)}s`);
const ago = (ts) => {
  const s = Date.now() / 1000 - ts;
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`;
  return new Date(ts * 1000).toLocaleDateString();
};

let toastTimer;
function toast(msg, isErr = false) {
  const el = $("#toast");
  el.textContent = msg;
  el.classList.toggle("err", isErr);
  el.classList.add("show");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.classList.remove("show"), 3200);
}

let system = null;
async function loadSystem() {
  const el = $("#sys");
  try {
    system = await api("/api/system");
    el.className = "sys " + (system.libass ? "ok" : "warn");
    $("#sysText").textContent = system.libass ? `Ready · v${system.version}` : "Captions limited (no libass)";
    el.title = `${system.ffmpeg}\nData: ${system.data_dir}`;
  } catch {
    el.className = "sys err";
    $("#sysText").textContent = "Offline";
  }
}

// ------------------------------------------------------------------ router
let cleanup = [];
function onLeave(fn) { cleanup.push(fn); }

async function route() {
  cleanup.forEach((fn) => { try { fn(); } catch {} });
  cleanup = [];
  const hash = location.hash.replace(/^#/, "") || "/";
  const parts = hash.split("/").filter(Boolean);
  $$(".nav a").forEach((a) => a.classList.toggle("active",
    (a.dataset.nav === "home" && parts.length === 0) || (a.dataset.nav === "projects" && parts[0] === "projects")));
  window.scrollTo(0, 0);
  if (parts[0] === "p" && parts[1]) return renderProject(parts[1], parts[2] || "moments");
  if (parts[0] === "projects") return renderProjects();
  return renderHome();
}
window.addEventListener("hashchange", route);

// ------------------------------------------------------------------ home
function projectCard(p) {
  const thumb = p.status === "ready" || p.moments ? `style="background-image:url('/api/projects/${p.id}/frame?t=5')"` : "";
  return `<a class="pcard" href="#/p/${p.id}">
    <div class="thumb" ${thumb}></div>
    <div class="t">${esc(p.title || p.source)}</div>
    <div class="meta"><span class="badge ${esc(p.status)}">${esc(statusLabel(p.status))}</span>
    <span>${p.clips ? `${p.clips} clips · ` : p.moments ? `${p.moments} moments · ` : ""}${ago(p.updated)}</span></div>
  </a>`;
}
const statusLabel = (s) => ({ ready: "Ready", running: "Working", rendering: "Rendering", queued: "Queued", error: "Failed" }[s] || s);

async function renderHome() {
  view.innerHTML = $("#tpl-home").innerHTML;
  let file = null;

  $$(".tab").forEach((t) => t.addEventListener("click", () => {
    $$(".tab").forEach((x) => x.classList.toggle("active", x === t));
    $$(".tab-body").forEach((b) => b.classList.toggle("hidden", b.dataset.body !== t.dataset.tab));
  }));

  const url = $("#url");
  const info = $("#linkInfo");
  const check = async () => {
    const value = url.value.trim();
    if (!value) return;
    info.className = "link-info";
    info.innerHTML = `<span class="s">Checking the link…</span>`;
    try {
      const d = await api("/api/check-link", { json: { url: value } });
      info.innerHTML = `${d.thumbnail ? `<img src="${esc(d.thumbnail)}" alt="">` : ""}
        <div><div class="t">${esc(d.title || "Video")}</div>
        <div class="s">${esc(d.uploader || d.extractor || "")}${d.duration ? " · " + fmt(d.duration) : ""}${d.is_live ? " · 🔴 live now" : ""}</div></div>`;
    } catch (e) {
      info.className = "link-info bad";
      info.textContent = e.message;
    }
  };
  $("#checkBtn").addEventListener("click", check);
  url.addEventListener("paste", () => setTimeout(check, 50));
  $("#linkForm").addEventListener("submit", (e) => { e.preventDefault(); start(); });

  const drop = $("#drop");
  const fileInput = $("#fileInput");
  const pick = (f) => { file = f; $("#fileName").textContent = f ? `${f.name} · ${(f.size / 1e6).toFixed(0)} MB` : ""; };
  fileInput.addEventListener("change", () => pick(fileInput.files[0]));
  ["dragenter", "dragover"].forEach((ev) => drop.addEventListener(ev, (e) => { e.preventDefault(); drop.classList.add("over"); }));
  ["dragleave", "drop"].forEach((ev) => drop.addEventListener(ev, (e) => { e.preventDefault(); drop.classList.remove("over"); }));
  drop.addEventListener("drop", (e) => { if (e.dataTransfer.files[0]) pick(e.dataTransfer.files[0]); });

  const opts = () => ({
    count: +$("#optCount").value || 6, min_len: +$("#optMin").value || 15, max_len: +$("#optMax").value || 60,
    model: $("#optModel").value, language: $("#optLang").value || null, layout: $("#optLayout").value,
    start: $("#optFrom").value.trim() || null, end: $("#optTo").value.trim() || null,
  });

  const btn = $("#startBtn");
  async function start() {
    const o = opts();
    if (o.min_len >= o.max_len) return toast("The shortest length must be below the longest.", true);
    const isFile = !$('[data-body="file"]').classList.contains("hidden");
    btn.disabled = true;
    try {
      let p;
      if (isFile) {
        if (!file) throw new Error("Choose a video file first.");
        btn.textContent = "Uploading…";
        const fd = new FormData();
        fd.append("file", file);
        fd.append("options", JSON.stringify(o));
        p = await api("/api/projects/upload", { method: "POST", body: fd });
      } else {
        if (!url.value.trim()) throw new Error("Paste a video link first.");
        p = await api("/api/projects", { json: { url: url.value.trim(), ...o } });
      }
      location.hash = `#/p/${p.id}`;
    } catch (e) {
      toast(e.message, true);
      btn.disabled = false;
      btn.textContent = "Find the moments";
    }
  }
  btn.addEventListener("click", start);

  try {
    const list = await api("/api/projects");
    $("#recent").innerHTML = list.length ? list.slice(0, 6).map(projectCard).join("")
      : `<div class="empty">Your projects will show up here.</div>`;
  } catch {}
}

async function renderProjects() {
  view.innerHTML = `<div class="section-head"><h2>My clips</h2><a href="#/">+ New project</a></div><div id="all" class="project-grid"></div>`;
  const list = await api("/api/projects");
  $("#all").innerHTML = list.length ? list.map(projectCard).join("") : `<div class="empty">Nothing yet. <a href="#/">Start a project</a>.</div>`;
}

// ------------------------------------------------------------------ project
const STAGES = [
  ["source", "Getting the video"], ["audio", "Reading the audio"], ["transcribe", "Transcribing what is said"],
  ["moments", "Finding the best moments"], ["layout", "Looking for the facecam"],
];

async function renderProject(id, step) {
  let data;
  try { data = await api(`/api/projects/${id}`); } catch (e) {
    view.innerHTML = `<div class="empty">This project doesn't exist anymore. <a href="#/">Go back</a></div>`;
    return;
  }
  const state = { data, step, cur: null };

  const header = () => `
    <div class="phead">
      <div>
        <h1>${esc(state.data.title || "New project")}</h1>
        <div class="sub">${[state.data.uploader, state.data.info && fmt(state.data.info.duration),
          state.data.language && state.data.language.toUpperCase()].filter(Boolean).map(esc).join(" · ")}</div>
      </div>
      <div class="actions">
        <button class="btn small ghost" id="folderBtn">Open folder</button>
        <button class="btn small ghost danger" id="delBtn">Delete</button>
      </div>
    </div>`;

  const busy = () => ["running", "queued"].includes(state.data.status) ||
    (state.data.status === "error" && !state.data.moments?.length);

  function draw() {
    if (busy()) return drawProgress();
    const steps = [["moments", "Moments"], ["layout", "Layout"], ["export", "Captions & export"]];
    view.innerHTML = header() + `<div class="stepper">${steps.map(([k, l], i) =>
      `<button class="step ${state.step === k ? "active" : ""}" data-step="${k}"><span class="n">${i + 1}</span>${l}</button>`).join("")}</div>
      <div id="stepBody"></div>`;
    $$(".step").forEach((b) => b.addEventListener("click", () => { location.hash = `#/p/${id}/${b.dataset.step}`; }));
    bindHeader();
    if (state.step === "layout") return drawLayout();
    if (state.step === "export") return drawExport();
    return drawMoments();
  }

  function bindHeader() {
    $("#delBtn")?.addEventListener("click", async () => {
      if (!confirm("Delete this project and all its clips? This can't be undone.")) return;
      try { await api(`/api/projects/${id}`, { method: "DELETE" }); location.hash = "#/projects"; } catch (e) { toast(e.message, true); }
    });
    $("#folderBtn")?.addEventListener("click", () => api(`/api/projects/${id}/folder`).catch((e) => toast(e.message, true)));
  }

  // -------------------------------------------------------------- progress
  function drawProgress() {
    const d = state.data;
    const idx = STAGES.findIndex(([k]) => k === d.stage);
    const failed = d.status === "error";
    view.innerHTML = header() + `
      <div class="card progress-card">
        <h2>${failed ? "Something went wrong" : "Working on it…"}</h2>
        <div class="sub" style="color:var(--muted)">${esc(d.message || "")}</div>
        <div class="bar"><i style="width:${Math.round((d.progress || 0) * 100)}%"></i></div>
        <ul class="stages">${STAGES.map(([k, l], i) => {
          const cls = failed ? (i < idx ? "done" : "") : i < idx ? "done" : i === idx ? "now" : "";
          return `<li class="${cls}"><span class="s">${cls === "done" ? "✓" : ""}</span>${l}</li>`;
        }).join("")}</ul>
        ${failed ? `<div class="errbox">${esc(d.message)}<pre>${esc(d.error || "")}</pre>
          <button class="btn small" id="retryBtn">Try again</button></div>` : `<p class="hint">The first run downloads the speech model (about 150 MB for “base”). Long streams take a while on CPU — set a time range to go faster.</p>`}
      </div>`;
    bindHeader();
    $("#retryBtn")?.addEventListener("click", async () => { state.data = await api(`/api/projects/${id}/retry`, { method: "POST" }); draw(); });
  }

  // poll while a job runs
  let timer = null;
  const poll = async () => {
    try {
      const fresh = await api(`/api/projects/${id}`);
      const was = state.data.status;
      state.data = fresh;
      if (["running", "queued"].includes(fresh.status)) drawProgress();
      else if (["running", "queued"].includes(was)) draw();
      else if (state.step === "export") updateExport();
    } catch {}
  };
  timer = setInterval(() => {
    if (["running", "queued", "rendering"].includes(state.data.status)) poll();
  }, 1000);
  onLeave(() => clearInterval(timer));

  const saveMoments = async () => {
    try { state.data = await api(`/api/projects/${id}/moments`, { method: "PUT", json: { moments: state.data.moments } }); }
    catch (e) { toast(e.message, true); }
  };

  // -------------------------------------------------------------- moments
  function drawMoments() {
    const d = state.data;
    $("#stepBody").innerHTML = `
      <div class="moments-layout">
        <div class="player-wrap">
          <video id="player" class="player" src="/api/projects/${id}/media" preload="metadata" controls playsinline></video>
          <div class="timeline" id="tl"></div>
          <div class="player-tools">
            <span class="time" id="ptime">0:00</span>
            <button class="btn small" id="addBtn">+ Add a moment here</button>
          </div>
        </div>
        <div>
          <div class="list-head"><h2>${d.moments.length} moments</h2><span class="grow"></span>
            <button class="btn small primary" id="toLayout">Next: layout →</button></div>
          <div class="refind">Find
            <input id="rfCount" type="number" min="1" max="30" value="${d.options.count}"> clips of
            <input id="rfMin" type="number" min="5" value="${d.options.min_len}">–<input id="rfMax" type="number" min="10" value="${d.options.max_len}"> s
            <button class="btn small" id="rfBtn">Find again</button>
          </div>
          <div class="mlist" id="mlist"></div>
        </div>
      </div>`;
    const player = $("#player");
    const tl = $("#tl");
    const dur = () => player.duration || d.info?.duration || 1;
    let stopAt = null;

    const drawTimeline = () => {
      tl.innerHTML = state.data.moments.map((m) =>
        `<div class="seg ${m.selected === false ? "off" : ""} ${state.cur === m.id ? "cur" : ""}" data-id="${m.id}"
          style="left:${(m.start / dur()) * 100}%;width:${Math.max(0.4, ((m.end - m.start) / dur()) * 100)}%"></div>`).join("")
        + `<div class="head" id="head"></div>`;
    };
    tl.addEventListener("click", (e) => {
      const seg = e.target.closest(".seg");
      if (seg) return playMoment(seg.dataset.id);
      const r = tl.getBoundingClientRect();
      player.currentTime = ((e.clientX - r.left) / r.width) * dur();
    });
    player.addEventListener("loadedmetadata", drawTimeline);
    player.addEventListener("timeupdate", () => {
      $("#ptime").textContent = `${fmt(player.currentTime)} / ${fmt(dur())}`;
      const h = $("#head");
      if (h) h.style.left = `${(player.currentTime / dur()) * 100}%`;
      if (stopAt !== null && player.currentTime >= stopAt) { player.pause(); stopAt = null; }
    });

    function playMoment(mid) {
      const m = state.data.moments.find((x) => x.id === mid);
      if (!m) return;
      state.cur = mid;
      player.currentTime = m.start;
      stopAt = m.end;
      player.play().catch(() => {});
      $$(".moment").forEach((el) => el.classList.toggle("cur", el.dataset.id === mid));
      drawTimeline();
    }

    const list = $("#mlist");
    const drawList = () => {
      list.innerHTML = state.data.moments.map((m) => {
        const sc = m.score == null ? "–" : Math.round(m.score);
        const cls = m.score == null ? "low" : m.score >= 75 ? "" : m.score >= 55 ? "mid" : "low";
        return `<div class="moment ${m.selected === false ? "off" : ""} ${state.cur === m.id ? "cur" : ""}" data-id="${m.id}">
          <div class="row">
            <input type="checkbox" class="check" data-act="sel" ${m.selected !== false ? "checked" : ""} title="Export this moment">
            <span class="score ${cls}" title="How clip-worthy this moment is">${sc}</span>
            <input class="title" dir="auto" data-act="title" value="${esc(m.title)}">
            <button class="icon-btn" data-act="play" title="Play this moment">▶</button>
            <button class="icon-btn" data-act="del" title="Remove">✕</button>
          </div>
          <div class="times">
            <button class="icon-btn" data-act="s-">−1s</button><span class="tv">${fmt(m.start)}</span><button class="icon-btn" data-act="s+">+1s</button>
            <button class="icon-btn" data-act="sHere" title="Start at the playhead">⇤ here</button>
            <span class="sep">→</span>
            <button class="icon-btn" data-act="e-">−1s</button><span class="tv">${fmt(m.end)}</span><button class="icon-btn" data-act="e+">+1s</button>
            <button class="icon-btn" data-act="eHere" title="End at the playhead">here ⇥</button>
            <span class="dur">${fmtD(m.end - m.start)}</span>
          </div>
          <div class="chips">${(m.reasons || []).map((r) => `<span class="chip">${esc(r)}</span>`).join("")}</div>
          ${m.text ? `<p class="excerpt" dir="auto">“${esc(m.text)}”</p>` : ""}
        </div>`;
      }).join("") || `<div class="empty">No moments. Add one from the player, or find again with other lengths.</div>`;
    };

    let saveTimer;
    const queueSave = () => { clearTimeout(saveTimer); saveTimer = setTimeout(saveMoments, 400); };
    onLeave(() => { clearTimeout(saveTimer); });

    list.addEventListener("click", (e) => {
      const act = e.target.dataset.act;
      const card = e.target.closest(".moment");
      if (!card || !act || act === "title") return;
      const m = state.data.moments.find((x) => x.id === card.dataset.id);
      const total = d.info?.duration || dur();
      const t = player.currentTime;
      if (act === "play") return playMoment(m.id);
      if (act === "del") state.data.moments = state.data.moments.filter((x) => x !== m);
      if (act === "sel") m.selected = e.target.checked;
      if (act === "s-") m.start = Math.max(0, m.start - 1);
      if (act === "s+") m.start = Math.min(m.end - 1, m.start + 1);
      if (act === "e-") m.end = Math.max(m.start + 1, m.end - 1);
      if (act === "e+") m.end = Math.min(total, m.end + 1);
      if (act === "sHere") { if (t < m.end - 1) m.start = t; else return toast("The start must be before the end.", true); }
      if (act === "eHere") { if (t > m.start + 1) m.end = t; else return toast("The end must be after the start.", true); }
      m && (m.duration = m.end - m.start);
      drawList(); drawTimeline(); queueSave();
    });
    list.addEventListener("input", (e) => {
      if (e.target.dataset.act !== "title") return;
      const m = state.data.moments.find((x) => x.id === e.target.closest(".moment").dataset.id);
      const oldTitle = m.title;
      m.title = e.target.value;
      if (m.caption && m.caption.startsWith(oldTitle)) m.caption = m.title + m.caption.slice(oldTitle.length);
      queueSave();
    });

    $("#addBtn").addEventListener("click", () => {
      const t = player.currentTime;
      const total = d.info?.duration || dur();
      const n = state.data.moments.length + 1;
      let mid = `u${n}`;
      while (state.data.moments.some((x) => x.id === mid)) mid += "x";
      state.data.moments.unshift({ id: mid, start: t, end: Math.min(total, t + 30), score: null, title: `My moment ${n}`,
        text: "", reasons: ["Picked by you"], selected: true, caption: `My moment ${n}`, hook: "" });
      state.cur = mid;
      drawList(); drawTimeline(); saveMoments();
    });
    $("#rfBtn").addEventListener("click", async () => {
      const body = { count: +$("#rfCount").value, min_len: +$("#rfMin").value, max_len: +$("#rfMax").value };
      if (body.min_len >= body.max_len) return toast("The shortest length must be below the longest.", true);
      $("#rfBtn").disabled = true;
      try { state.data = await api(`/api/projects/${id}/refind`, { json: body }); drawList(); drawTimeline(); toast("Moments updated"); }
      catch (e) { toast(e.message, true); }
      $("#rfBtn").disabled = false;
    });
    $("#toLayout").addEventListener("click", () => { location.hash = `#/p/${id}/layout`; });
    drawList();
    drawTimeline();
  }

  // -------------------------------------------------------------- layout
  function drawLayout() {
    const d = state.data;
    if (!d.info?.has_video) { $("#stepBody").innerHTML = `<div class="empty">This file has no picture.</div>`; return; }
    const W = d.info.width, H = d.info.height;
    const target = state.layoutTarget && d.moments.some((m) => m.id === state.layoutTarget) ? state.layoutTarget : "all";
    const tm = d.moments.find((m) => m.id === target);
    const base = (tm && tm.layout) || d.layout || { mode: "fit", split: 0.4, game: [0, 0, 1, 1] };
    const lay = JSON.parse(JSON.stringify(base));
    const det = d.detection || {};
    const first = tm || d.moments[0];
    let frameT = first ? (first.start + first.end) / 2 : 5;
    const sceneName = { facecam: "facecam", fullcam: "camera", none: "no camera" };
    const targetOpts = `<option value="all">All clips (default)</option>` + d.moments.map((m) =>
      `<option value="${m.id}" ${m.id === target ? "selected" : ""}>${esc(m.title.slice(0, 48))} · ${fmt(m.start)}${m.layout ? " · own layout" : ""}${m.scene ? ` (${sceneName[m.scene] || m.scene})` : ""}</option>`).join("");
    const kind = (tm && tm.scene) || det.kind;
    const detText = tm && tm.scene === "facecam" && tm.layout ? "✅ A facecam was found in this clip, so it gets the camera on top. Scrub to a frame that shows it and check the green frame."
      : kind === "facecam" && !tm ? `✅ Facecam found (confidence ${Math.round((det.confidence || 0) * 100)}%). Check the green frame sits on the camera.`
      : kind === "facecam" ? "✅ A facecam was found in this clip. Check the green frame sits on the camera."
      : kind === "fullcam" ? "🎙️ The camera fills the frame (talking head), so the clip is cropped around the face."
      : "No facecam found. Pick “Facecam + game” and draw the frame yourself if there is one.";

    $("#stepBody").innerHTML = `
      <div class="layout-grid">
        <div>
          <label style="margin-bottom:12px">Layout for
            <select id="layTarget">${targetOpts}</select></label>
          ${tm && !tm.layout ? `<p class="hint" style="margin:-4px 0 12px">This clip uses the default layout. Change it below to give it its own.</p>` : ""}
          ${tm && tm.layout ? `<p class="hint" style="margin:-4px 0 12px">This clip has its own layout. <a href="#" id="useDefault">Use the default instead</a></p>` : ""}
          <div class="modes">
            <button class="mode" data-mode="split">Facecam + game</button>
            <button class="mode" data-mode="fill">Fill the screen</button>
            <button class="mode" data-mode="fit">Whole frame</button>
          </div>
          <div class="stage" id="stage"><img id="frame" alt="Video frame"></div>
          <div class="frame-picker">Frame <input type="range" id="frameT" min="0" max="${Math.floor(d.info.duration)}" step="1" value="${Math.floor(frameT)}"><span id="frameLbl">${fmt(frameT)}</span></div>
        </div>
        <div class="layout-side">
          <div class="phone"><canvas id="phone" width="540" height="960"></canvas></div>
          <label class="slider" id="splitWrap">Camera height <input type="range" id="split" min="0.25" max="0.55" step="0.01"></label>
          <div class="det">${detText}</div>
          <div style="display:flex;gap:8px">
            <button class="btn" id="resetLay">Reset</button>
            <button class="btn primary" style="flex:1" id="saveLay">${tm ? "Save for this clip" : "Save & continue →"}</button>
          </div>
        </div>
      </div>`;

    const img = $("#frame");
    const stage = $("#stage");
    const canvas = $("#phone");
    const ctx = canvas.getContext("2d");
    const loadFrame = () => { img.src = `/api/projects/${id}/frame?t=${frameT}`; };
    img.addEventListener("load", () => { drawRects(); paint(); });
    $("#frameT").addEventListener("change", (e) => { frameT = +e.target.value; $("#frameLbl").textContent = fmt(frameT); loadFrame(); });
    $("#frameT").addEventListener("input", (e) => { $("#frameLbl").textContent = fmt(+e.target.value); });

    // aspect (w/h, in source pixels) each box must keep so the preview is exactly what gets rendered
    const aspectOf = (key) => {
      if (lay.mode === "split") return key === "cam" ? 1080 / (1920 * lay.split) : 1080 / (1920 * (1 - lay.split));
      if (lay.mode === "fill") return 1080 / 1920;
      return null;
    };
    const fitAspect = (key, keepCenter = true) => {
      const a = aspectOf(key);
      const r = lay[key];
      if (!a || !r) return;
      const cx = r[0] + r[2] / 2, cy = r[1] + r[3] / 2;
      let w = r[2], h = (w * W) / (H * a);
      if (h > 1) { h = 1; w = (h * H * a) / W; }
      if (w > 1) { w = 1; h = (w * W) / (H * a); }
      let x = keepCenter ? cx - w / 2 : r[0], y = keepCenter ? cy - h / 2 : r[1];
      x = Math.min(Math.max(0, x), 1 - w); y = Math.min(Math.max(0, y), 1 - h);
      lay[key] = [x, y, w, h];
    };
    const defaults = (mode) => {
      lay.mode = mode;
      if (mode === "split") {
        lay.cam = lay.cam || det.cam || [0, 0, 0.3, 0.3];
        lay.game = lay.game && lay.game[2] < 1 ? lay.game : [0.3, 0, 0.4, 1];
        fitAspect("cam"); fitAspect("game");
      } else if (mode === "fill") {
        const fx = det.face ? det.face[0] + det.face[2] / 2 : 0.5;
        lay.game = [fx - 0.2, 0, 0.4, 1]; fitAspect("game");
      } else {
        lay.game = [0, 0, 1, 1];
      }
    };
    if (lay.mode === "split" && !lay.cam) defaults("split");

    function drawRects() {
      $$(".rect", stage).forEach((r) => r.remove());
      const keys = lay.mode === "split" ? ["cam", "game"] : lay.mode === "fill" ? ["game"] : [];
      keys.forEach((key) => {
        const r = lay[key];
        const el = document.createElement("div");
        el.className = `rect ${key}`;
        el.innerHTML = `<span class="lbl">${key === "cam" ? "Camera → top" : lay.mode === "split" ? "Game → bottom" : "Visible area"}</span><span class="h"></span>`;
        Object.assign(el.style, { left: `${r[0] * 100}%`, top: `${r[1] * 100}%`, width: `${r[2] * 100}%`, height: `${r[3] * 100}%` });
        stage.appendChild(el);
        el.addEventListener("pointerdown", (e) => startDrag(e, key, e.target.classList.contains("h")));
      });
      $("#splitWrap").classList.toggle("hidden", lay.mode !== "split");
      $("#split").value = lay.split;
      $$(".mode").forEach((b) => b.classList.toggle("active", b.dataset.mode === lay.mode));
    }

    function startDrag(e, key, resize) {
      e.preventDefault();
      const box = stage.getBoundingClientRect();
      const r0 = [...lay[key]];
      const x0 = e.clientX, y0 = e.clientY;
      const move = (ev) => {
        const dx = (ev.clientX - x0) / box.width, dy = (ev.clientY - y0) / box.height;
        if (resize) {
          let w = Math.max(0.05, Math.min(1 - r0[0], r0[2] + dx));
          const a = aspectOf(key);
          let h = a ? (w * W) / (H * a) : Math.max(0.05, Math.min(1 - r0[1], r0[3] + dy));
          if (r0[1] + h > 1) { h = 1 - r0[1]; if (a) w = (h * H * a) / W; }
          lay[key] = [r0[0], r0[1], w, h];
        } else {
          lay[key] = [Math.min(Math.max(0, r0[0] + dx), 1 - r0[2]), Math.min(Math.max(0, r0[1] + dy), 1 - r0[3]), r0[2], r0[3]];
        }
        const el = $(`.rect.${key}`, stage);
        const r = lay[key];
        Object.assign(el.style, { left: `${r[0] * 100}%`, top: `${r[1] * 100}%`, width: `${r[2] * 100}%`, height: `${r[3] * 100}%` });
        paint();
      };
      const up = () => { window.removeEventListener("pointermove", move); window.removeEventListener("pointerup", up); };
      window.addEventListener("pointermove", move);
      window.addEventListener("pointerup", up);
    }

    // live 9:16 preview, drawn exactly like the renderer composes the clip
    function paint() {
      if (!img.complete || !img.naturalWidth) return;
      const iw = img.naturalWidth, ih = img.naturalHeight;
      const CW = canvas.width, CH = canvas.height;
      ctx.filter = "none";
      ctx.fillStyle = "#000"; ctx.fillRect(0, 0, CW, CH);
      const cover = (r, dx, dy, dw, dh) => {
        let sx = r[0] * iw, sy = r[1] * ih, sw = r[2] * iw, sh = r[3] * ih;
        const a = dw / dh;
        if (sw / sh > a) { const nw = sh * a; sx += (sw - nw) / 2; sw = nw; } else { const nh = sw / a; sy += (sh - nh) / 2; sh = nh; }
        ctx.drawImage(img, sx, sy, sw, sh, dx, dy, dw, dh);
      };
      if (lay.mode === "split") {
        const th = Math.round(CH * lay.split);
        cover(lay.cam, 0, 0, CW, th);
        cover(lay.game, 0, th, CW, CH - th);
      } else if (lay.mode === "fill") {
        cover(lay.game, 0, 0, CW, CH);
      } else {
        ctx.filter = "blur(14px) brightness(0.8)";
        cover([0, 0, 1, 1], -20, -20, CW + 40, CH + 40);
        ctx.filter = "none";
        const h = (CW * ih) / iw;
        ctx.drawImage(img, 0, (CH - h) / 2, CW, h);
      }
      // caption position guide
      const y = (lay.mode === "split" ? lay.split + 0.02 : 0.7) * CH;
      ctx.font = "900 44px 'Arial Black', sans-serif";
      ctx.textAlign = "center"; ctx.textBaseline = "middle";
      ctx.lineWidth = 9; ctx.strokeStyle = "#000"; ctx.lineJoin = "round";
      ctx.strokeText("YOUR CAPTIONS", CW / 2, y);
      ctx.fillStyle = "#ffd21f"; ctx.fillText("YOUR CAPTIONS", CW / 2, y);
    }

    $$(".mode").forEach((b) => b.addEventListener("click", () => { defaults(b.dataset.mode); drawRects(); paint(); }));
    $("#split").addEventListener("input", (e) => { lay.split = +e.target.value; fitAspect("cam"); fitAspect("game"); drawRects(); paint(); });
    $("#resetLay").addEventListener("click", () => {
      Object.assign(lay, JSON.parse(JSON.stringify(base)));
      if (!lay.mode) defaults("fit");
      drawRects(); paint();
    });
    $("#saveLay").addEventListener("click", async () => {
      try {
        if (tm) {
          tm.layout = lay;
          await saveMoments();
          toast("Layout saved for this clip");
          drawLayout();
        } else {
          state.data = await api(`/api/projects/${id}/layout`, { method: "PUT", json: { layout: lay } });
          location.hash = `#/p/${id}/export`;
        }
      } catch (e) { toast(e.message, true); }
    });
    $("#layTarget").addEventListener("change", (e) => { state.layoutTarget = e.target.value; drawLayout(); });
    $("#useDefault")?.addEventListener("click", async (e) => {
      e.preventDefault();
      tm.layout = null;
      await saveMoments();
      drawLayout();
    });
    window.addEventListener("resize", drawRects);
    onLeave(() => window.removeEventListener("resize", drawRects));
    loadFrame();
  }

  // -------------------------------------------------------------- export
  let style = state.data.options?.caption_style || "bold";
  function drawExport() {
    const d = state.data;
    const styles = [["bold", "Bold"], ["clean", "Clean"], ["neon", "Neon"], ["karaoke", "Karaoke"], ["none", "None"]];
    const sample = (k) => k === "none" ? `<span class="cap cap-none">No captions</span>`
      : `<span class="cap cap-${k}">THIS IS <b>${k === "clean" ? "insane" : "INSANE"}</b></span>`.replace("THIS IS", k === "clean" ? "This is" : "THIS IS");
    const selected = d.moments.filter((m) => m.selected !== false);
    $("#stepBody").innerHTML = `
      <h2 style="margin:0 0 12px;font-size:17px">Caption style</h2>
      <div class="styles">${styles.map(([k, l]) => `<button class="style-card ${style === k ? "active" : ""}" data-style="${k}">${sample(k)}<span class="name">${l}</span></button>`).join("")}</div>
      ${system && !system.libass ? `<div class="errbox" style="margin-bottom:16px">Your ffmpeg can't burn captions (no libass). Clips get a separate .srt file instead.</div>` : ""}
      <div class="list-head"><h2>${selected.length} clip${selected.length === 1 ? "" : "s"} to export</h2><span class="grow"></span>
        <span class="hint" style="margin:0">Hook text shows big at the top for the first 3 seconds (optional).</span></div>
      <div class="export-list">${d.moments.map((m) => `
        <div class="xrow" data-id="${m.id}">
          <input type="checkbox" class="check" ${m.selected !== false ? "checked" : ""}>
          <div><div class="t" dir="auto">${esc(m.title)}</div><div class="s">${fmt(m.start)} → ${fmt(m.end)} · ${fmtD(m.end - m.start)}</div></div>
          <input type="text" class="hook" placeholder="Hook, e.g. “He did NOT see that coming”" value="${esc(m.hook || "")}" maxlength="120">
          <button class="icon-btn" data-copy="${m.id}" title="Copy the post caption">Copy caption</button>
        </div>`).join("")}
      </div>
      <button class="btn primary big" id="renderBtn" style="max-width:360px">Export clips</button>
      <div class="bar hidden" id="rbar"><i></i></div><div class="hint" id="rmsg"></div>
      <div class="results" id="results"></div>`;

    $$(".style-card").forEach((b) => b.addEventListener("click", () => {
      style = b.dataset.style;
      $$(".style-card").forEach((x) => x.classList.toggle("active", x === b));
    }));
    let saveTimer;
    $(".export-list").addEventListener("input", (e) => {
      const row = e.target.closest(".xrow");
      const m = state.data.moments.find((x) => x.id === row.dataset.id);
      if (e.target.classList.contains("hook")) m.hook = e.target.value;
      if (e.target.classList.contains("check")) m.selected = e.target.checked;
      clearTimeout(saveTimer); saveTimer = setTimeout(saveMoments, 400);
    });
    $(".export-list").addEventListener("click", (e) => {
      const mid = e.target.dataset.copy;
      if (!mid) return;
      const m = state.data.moments.find((x) => x.id === mid);
      navigator.clipboard.writeText(m.caption || m.title).then(() => toast("Caption copied"));
    });
    $("#renderBtn").addEventListener("click", async () => {
      clearTimeout(saveTimer);
      await saveMoments();
      const ids = state.data.moments.filter((m) => m.selected !== false).map((m) => m.id);
      if (!ids.length) return toast("Select at least one moment.", true);
      try { state.data = await api(`/api/projects/${id}/render`, { json: { ids, style } }); updateExport(); }
      catch (e) { toast(e.message, true); }
    });
    updateExport();
  }

  function updateExport() {
    const d = state.data;
    const rendering = d.status === "rendering";
    const btn = $("#renderBtn");
    if (!btn) return;
    btn.disabled = rendering;
    btn.textContent = rendering ? "Rendering…" : "Export clips";
    $("#rbar").classList.toggle("hidden", !rendering);
    $("#rbar i").style.width = `${Math.round((d.progress || 0) * 100)}%`;
    $("#rmsg").textContent = d.status === "error" ? d.message : rendering || d.stage === "done" ? d.message : "";
    $("#rmsg").style.color = d.status === "error" ? "var(--err)" : "";
    const clips = d.clips || {};
    const shown = d.moments.filter((m) => clips[m.id]);
    const box = $("#results");
    const sig = shown.map((m) => m.id + clips[m.id].rendered).join("|");
    if (box.dataset.sig === sig) return;
    box.dataset.sig = sig;
    box.innerHTML = shown.map((m) => {
      const c = clips[m.id];
      const v = `?v=${Math.round(c.rendered)}`;
      return `<div class="result">
        <video src="/api/projects/${id}/clips/${c.mp4}${v}" ${c.thumb ? `poster="/api/projects/${id}/clips/${c.thumb}${v}"` : ""} controls preload="none" playsinline></video>
        <div class="body"><div class="t">${esc(m.title)}</div>
          <div class="btns">
            <a class="btn small primary" href="/api/projects/${id}/clips/${c.mp4}?download=1">Download MP4</a>
            <a class="btn small" href="/api/projects/${id}/clips/${c.srt}?download=1">SRT</a>
            <button class="btn small" data-copy2="${m.id}">Copy caption</button>
          </div></div></div>`;
    }).join("");
    $$("[data-copy2]", box).forEach((b) => b.addEventListener("click", () => {
      const m = state.data.moments.find((x) => x.id === b.dataset.copy2);
      navigator.clipboard.writeText(m.caption || m.title).then(() => toast("Caption copied"));
    }));
  }

  draw();
}

loadSystem();
route();
