"use strict";
const $ = (s, r = document) => r.querySelector(s);
const el = (tag, cls = "", html = "") => { const e = document.createElement(tag); e.className = cls; e.innerHTML = html; return e; };
const esc = s => String(s ?? "").replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const state = { plugins: [], active: "word", mode: "upload", file: null, job: null, timer: null };

const BADGE = {
  pass: "bg-emerald-100 text-emerald-800", warn: "bg-amber-100 text-amber-800", fail: "bg-red-100 text-red-800",
  skip: "bg-slate-100 text-slate-500", skipped: "bg-slate-100 text-slate-500",
  pending: "bg-slate-100 text-slate-500", running: "bg-blue-100 text-blue-800",
};
const ICON = { pass: "✅", warn: "⚠️", fail: "❌", skip: "⏭️", skipped: "⏭️", pending: "⏳", running: "🔄" };
const badge = s => `<span class="px-2 py-0.5 rounded text-xs font-semibold ${BADGE[s] || ""}">${ICON[s] || ""} ${s.toUpperCase()}</span>`;

async function api(path, opts = {}) {
  const r = await fetch(path, opts);
  if (!r.ok) { let m = r.statusText; try { m = (await r.json()).detail || m; } catch (_) {} throw new Error(m); }
  return r.json();
}

/* ------------------------------------------------------------------ tabs */
function renderTabs() {
  const nav = $("#tabs"); nav.innerHTML = "";
  state.plugins.forEach(p => {
    const b = el("button", "px-4 py-2 -mb-px border-b-2 text-sm font-medium " +
      (p.id === state.active ? "border-blue-600 text-blue-700" : "border-transparent text-slate-500 hover:text-slate-800"),
      `${p.icon} ${esc(p.name)} ` + (p.status !== "ready" ? '<span class="ml-1 text-[10px] bg-slate-200 rounded px-1.5 py-0.5">READY TO PLUG</span>' : ""));
    b.onclick = () => { state.active = p.id; state.job = null; stopPoll(); renderTabs(); renderPanel(); };
    nav.appendChild(b);
  });
}

/* ------------------------------------------------------------------ panel */
function renderPanel() {
  const p = state.plugins.find(x => x.id === state.active), root = $("#panel");
  root.innerHTML = "";
  if (!p) return;
  if (p.status !== "ready") return renderPlug(p, root);

  const grid = el("div", "grid md:grid-cols-2 gap-4");
  // ---- input card
  const inCard = el("div", "bg-white rounded-lg shadow p-4");
  inCard.innerHTML = `<h3 class="font-semibold mb-2">1. Đầu vào</h3>
    <div class="flex gap-2 mb-3" id="modeSw"></div><div id="inputArea"></div>`;
  grid.appendChild(inCard);
  // ---- pipeline card
  const stCard = el("div", "bg-white rounded-lg shadow p-4");
  stCard.innerHTML = `<h3 class="font-semibold mb-2">2. Pipeline (tích chọn từng bước)</h3><div id="stepList" class="space-y-3"></div>
    <button id="btnRun" class="mt-4 w-full py-2.5 rounded bg-blue-600 hover:bg-blue-500 text-white font-semibold disabled:opacity-40">▶ Chạy QA &amp; Format</button>`;
  grid.appendChild(stCard);
  root.appendChild(grid);
  root.appendChild(el("div", "mt-4", '<div id="result"></div>'));

  const sw = $("#modeSw");
  [["upload", "📁 Upload / Kéo-thả .docx"], ["code", "🐍 Dán mã python-docx"]].forEach(([m, label]) => {
    if (!p.input_modes.includes(m)) return;
    const b = el("button", "px-3 py-1.5 rounded text-sm " + (state.mode === m ? "bg-blue-600 text-white" : "bg-slate-200 hover:bg-slate-300"), label);
    b.onclick = () => { state.mode = m; renderPanel(); }; sw.appendChild(b);
  });
  renderInput(); renderSteps(p);
  $("#btnRun").onclick = () => runJob(p);
  if (state.job) renderResult(state.job);
}

function renderInput() {
  const a = $("#inputArea");
  if (state.mode === "upload") {
    a.innerHTML = `<label id="drop" class="block border-2 border-dashed border-slate-300 rounded-lg p-8 text-center cursor-pointer hover:border-blue-400 hover:bg-blue-50">
      <div class="text-3xl mb-1">📄</div><div id="dropText" class="text-sm text-slate-600">${state.file ? "<b>" + esc(state.file.name) + "</b> (" + (state.file.size / 1024).toFixed(0) + " KB)" : "Kéo-thả file .docx vào đây hoặc bấm để chọn"}</div>
      <input id="fileIn" type="file" accept=".docx" class="hidden"></label>`;
    const drop = $("#drop"), inp = $("#fileIn");
    inp.onchange = () => { state.file = inp.files[0] || null; renderInput(); };
    ["dragenter", "dragover"].forEach(ev => drop.addEventListener(ev, e => { e.preventDefault(); drop.classList.add("bg-blue-50", "border-blue-500"); }));
    ["dragleave", "drop"].forEach(ev => drop.addEventListener(ev, e => { e.preventDefault(); drop.classList.remove("bg-blue-50", "border-blue-500"); }));
    drop.addEventListener("drop", e => { const f = e.dataTransfer.files[0]; if (f) { state.file = f; renderInput(); } });
  } else {
    a.innerHTML = `<textarea id="code" spellcheck="false" class="w-full h-56 font-mono text-xs border border-slate-300 rounded p-2" placeholder="from docx import Document&#10;doc = Document()&#10;doc.add_heading('Báo cáo', 1)&#10;doc.save('baocao.docx')"></textarea>
      <p class="text-xs text-slate-500 mt-1">Mã chạy trong tiến trình riêng (timeout 60s, thư mục tạm, chặn mạng/subprocess). Cần gọi <code>doc.save('ten.docx')</code>. Đã có sẵn <code>python-docx</code>.</p>`;
    $("#code").value = state.code || "";
    $("#code").oninput = e => state.code = e.target.value;
  }
}

function renderSteps(p) {
  const box = $("#stepList");
  p.steps.forEach((s, i) => {
    const wrap = el("div", "border border-slate-200 rounded p-3");
    const checked = state.stepCfg?.[s.id]?.enabled ?? s.default;
    wrap.innerHTML = `<label class="flex items-start gap-2 cursor-pointer"><input type="checkbox" data-step="${s.id}" class="mt-1" ${checked ? "checked" : ""}>
      <span><b>Bước ${i + 1}: ${esc(s.label)}</b><br><span class="text-xs text-slate-500">${esc(s.description)}</span></span></label>`;
    if (s.options.length) {
      const o = el("div", "mt-2 ml-6 space-y-1 text-sm");
      s.options.forEach(op => {
        const v = state.stepCfg?.[s.id]?.options?.[op.id] ?? op.default;
        if (op.type === "checkbox") o.innerHTML += `<label class="flex gap-2"><input type="checkbox" data-opt="${s.id}.${op.id}" ${v ? "checked" : ""}> ${esc(op.label)}</label>`;
        else o.innerHTML += `<label class="flex gap-2 items-center">${esc(op.label)}: <select data-opt="${s.id}.${op.id}" class="border rounded px-1 py-0.5">${op.choices.map(([val, lb]) => `<option value="${val}" ${val === v ? "selected" : ""}>${esc(lb)}</option>`).join("")}</select></label>`;
      });
      wrap.appendChild(o);
    }
    box.appendChild(wrap);
  });
}

function collectConfig() {
  const steps = {};
  document.querySelectorAll("[data-step]").forEach(c => steps[c.dataset.step] = { enabled: c.checked, options: {} });
  document.querySelectorAll("[data-opt]").forEach(c => {
    const [s, o] = c.dataset.opt.split(".");
    steps[s].options[o] = c.type === "checkbox" ? c.checked : c.value;
  });
  state.stepCfg = steps;
  return { steps };
}

/* ------------------------------------------------------------------ run + poll */
async function runJob(p) {
  const fd = new FormData();
  fd.append("plugin", p.id); fd.append("mode", state.mode); fd.append("config", JSON.stringify(collectConfig()));
  if (state.mode === "upload") { if (!state.file) return alert("Hãy chọn file .docx"); fd.append("file", state.file); }
  else { if (!(state.code || "").trim()) return alert("Hãy dán mã Python"); fd.append("code", state.code); }
  $("#btnRun").disabled = true;
  try {
    const { job_id } = await api("/api/jobs", { method: "POST", body: fd });
    state.job = { id: job_id, status: "queued", steps: [], checks: [], parts: [], log: "" };
    renderResult(state.job); startPoll(job_id);
  } catch (e) { alert(e.message); $("#btnRun").disabled = false; }
}
function stopPoll() { if (state.timer) clearInterval(state.timer); state.timer = null; }
function startPoll(id) {
  stopPoll();
  state.timer = setInterval(async () => {
    try {
      const j = await api("/api/jobs/" + id); state.job = j; renderResult(j);
      if (j.status === "done" || j.status === "error") { stopPoll(); const b = $("#btnRun"); if (b) b.disabled = false; }
    } catch (e) { stopPoll(); }
  }, 700);
}

function renderResult(j) {
  const r = $("#result"); if (!r) return;
  const verdictBar = j.verdict ? `<div class="rounded p-3 mb-3 font-semibold ${BADGE[j.verdict]}">Kết luận QA: ${ICON[j.verdict]} ${j.verdict.toUpperCase()}${j.input_name ? " · " + esc(j.input_name) : ""}</div>` : "";
  const err = j.error ? `<pre class="bg-red-50 border border-red-200 text-red-800 text-xs p-3 rounded mb-3 whitespace-pre-wrap">${esc(j.error)}</pre>` : "";
  const steps = j.steps.map(s => `<tr class="border-t"><td class="py-2 pr-2 whitespace-nowrap">${badge(s.status)}</td><td class="py-2 pr-2 font-medium">${esc(s.label)}</td>
      <td class="py-2 text-sm text-slate-600">${esc(s.detail)}${s.log ? `<details class="mt-1"><summary class="cursor-pointer text-xs text-blue-700">chi tiết</summary><pre class="text-xs bg-slate-50 p-2 rounded whitespace-pre-wrap">${esc(s.log)}</pre></details>` : ""}</td>
      <td class="py-2 text-xs text-slate-400 text-right">${s.seconds ? s.seconds + "s" : ""}</td></tr>`).join("");
  const dl = j.can_download ? `<a href="/api/jobs/${j.id}/download" class="inline-block mb-3 px-4 py-2 rounded bg-emerald-600 hover:bg-emerald-500 text-white font-semibold">⬇ Tải về ${esc(j.output_name)}</a>` : "";
  const checks = j.checks.length ? `<h4 class="font-semibold mt-4 mb-1">Kiểm tra cấu trúc gói</h4><table class="w-full text-sm">${j.checks.map(c => `<tr class="border-t align-top"><td class="py-1.5 pr-2 whitespace-nowrap">${badge(c.status)}</td><td class="py-1.5 pr-2">${esc(c.name)}</td><td class="py-1.5 text-xs text-slate-500"><pre class="whitespace-pre-wrap">${esc(c.detail)}</pre></td></tr>`).join("")}</table>` : "";
  const parts = j.parts.length ? `<h4 class="font-semibold mt-4 mb-1">Đối chiếu XSD từng part (${j.parts.length})</h4>
    <div class="mb-1 text-xs"><label><input type="checkbox" id="onlyBad"> chỉ hiện WARN/FAIL</label></div>
    <div class="max-h-72 overflow-auto"><table class="w-full text-sm" id="partsTbl">${j.parts.map(p => `<tr class="border-t align-top" data-st="${p.status}"><td class="py-1 pr-2 whitespace-nowrap">${badge(p.status)}</td><td class="py-1 pr-2 font-mono text-xs">${esc(p.part)}</td><td class="py-1 text-xs text-slate-500"><pre class="whitespace-pre-wrap">${esc(p.detail)}</pre></td></tr>`).join("")}</table></div>` : "";
  const log = j.log ? `<details class="mt-3"><summary class="cursor-pointer text-sm text-slate-600">Log kỹ thuật</summary><pre class="text-xs bg-slate-900 text-slate-100 p-3 rounded overflow-auto max-h-60">${esc(j.log)}</pre></details>` : "";
  r.innerHTML = `<div class="bg-white rounded-lg shadow p-4"><h3 class="font-semibold mb-2">3. Kết quả ${j.status === "running" || j.status === "queued" ? "🔄" : ""}</h3>${verdictBar}${err}${dl}
    <table class="w-full">${steps}</table>${checks}${parts}${log}</div>`;
  const only = $("#onlyBad");
  if (only) only.onchange = () => document.querySelectorAll("#partsTbl tr").forEach(tr => tr.classList.toggle("hidden", only.checked && ["pass", "skip"].includes(tr.dataset.st)));
}

/* ------------------------------------------------------------------ ready-to-plug */
async function renderPlug(p, root) {
  const tools = (await api("/api/tools")).tools;
  const need = new Set(p.steps.flatMap(s => s.requires_tools));
  root.innerHTML = `<div class="bg-white rounded-lg shadow p-6"><h3 class="text-lg font-bold mb-1">${p.icon} ${esc(p.name)} <span class="text-xs bg-amber-100 text-amber-800 rounded px-2 py-0.5">Ready to Plug</span></h3>
    <p class="text-sm text-slate-600 mb-4">${esc(p.description)}</p>
    <h4 class="font-semibold mb-1">Pipeline dự kiến</h4><ul class="list-disc ml-5 text-sm mb-4">${p.steps.map(s => `<li>${esc(s.label)}${s.requires_tools.length ? ` <span class="text-xs text-slate-500">(cần ${s.requires_tools.join(", ")})</span>` : ""}</li>`).join("")}</ul>
    <h4 class="font-semibold mb-1">Công cụ phụ thuộc</h4><ul class="text-sm mb-3">${tools.filter(t => need.has(t.id)).map(t => `<li>${t.found ? "✅" : "❌"} ${esc(t.label)} ${t.found ? "— " + esc(t.path) : "— chưa có"}</li>`).join("")}</ul>
    <button class="px-3 py-1.5 rounded bg-slate-800 text-white text-sm" onclick="openTools()">⚙️ Cấu hình công cụ</button></div>`;
}

/* ------------------------------------------------------------------ tools modal */
async function openTools() { $("#toolsModal").classList.replace("hidden", "flex"); await renderTools(); }
async function renderTools() {
  const body = $("#toolsBody"); const tools = (await api("/api/tools")).tools; body.innerHTML = "";
  let busy = false;
  tools.forEach(t => {
    const st = t.install, working = ["downloading", "extracting", "installing"].includes(st.state); busy = busy || working;
    const c = el("div", "border rounded p-3");
    c.innerHTML = `<div class="flex items-center gap-2"><b>${esc(t.label)}</b> ${t.found ? badge("pass") : badge("fail")}<span class="text-xs text-slate-500">${esc(t.used_by)}</span></div>
      <div class="text-xs mt-1 ${t.found ? "text-slate-600" : "text-red-600"}">${t.found ? esc(t.path) + " <i>(" + esc(t.source) + ")</i>" : "Không tìm thấy trong PATH, ./tools hay %LOCALAPPDATA%\\OfficeQAPortal\\tools"}</div>
      <div class="flex gap-2 mt-2"><input data-path="${t.id}" value="${esc(t.manual_path)}" placeholder="Đường dẫn thủ công tới ${t.id}.exe (hoặc thư mục chứa nó)" class="flex-1 border rounded px-2 py-1 text-sm">
        <button data-save="${t.id}" class="px-2 py-1 text-sm rounded bg-slate-700 text-white">Lưu</button>
        <button data-clear="${t.id}" class="px-2 py-1 text-sm rounded bg-slate-200">Xoá</button></div>
      <div class="flex items-center gap-2 mt-2"><button data-install="${t.id}" ${working ? "disabled" : ""} class="px-2 py-1 text-sm rounded bg-blue-600 text-white disabled:opacity-40">⬇ Tải bản Portable (không cần Admin)</button>
        <span class="text-xs ${st.state === "error" ? "text-red-600" : "text-slate-600"}">${esc(st.message)} ${working ? st.percent + "%" : ""}</span></div>
      ${working ? `<div class="h-1.5 bg-slate-200 rounded mt-1"><div class="h-1.5 bg-blue-600 rounded" style="width:${st.percent}%"></div></div>` : ""}`;
    body.appendChild(c);
  });
  body.querySelectorAll("[data-save]").forEach(b => b.onclick = async () => {
    const id = b.dataset.save, v = body.querySelector(`[data-path="${id}"]`).value;
    try { await api(`/api/tools/${id}/path`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ path: v }) }); } catch (e) { alert(e.message); }
    renderTools();
  });
  body.querySelectorAll("[data-clear]").forEach(b => b.onclick = async () => { await api(`/api/tools/${b.dataset.clear}/path`, { method: "DELETE" }); renderTools(); });
  body.querySelectorAll("[data-install]").forEach(b => b.onclick = async () => { await api(`/api/tools/${b.dataset.install}/install`, { method: "POST" }); renderTools(); });
  clearTimeout(state.toolTimer);
  if (busy && !$("#toolsModal").classList.contains("hidden")) state.toolTimer = setTimeout(renderTools, 1000);
}
$("#toolsClose").onclick = () => $("#toolsModal").classList.replace("flex", "hidden");
$("#btnTools").onclick = openTools;
$("#btnShutdown").onclick = async () => {
  if (!confirm("Tắt ứng dụng và giải phóng tiến trình?")) return;
  try { await api("/api/shutdown", { method: "POST" }); } catch (_) {}
  document.body.innerHTML = '<div class="p-16 text-center text-xl">✅ Ứng dụng đã tắt. Có thể đóng tab này.</div>';
  clearInterval(state.ping);
};

/* ------------------------------------------------------------------ boot */
(async function init() {
  const d = await api("/api/plugins"); state.plugins = d.plugins; $("#ver").textContent = "v" + d.version;
  renderTabs(); renderPanel();
  state.ping = setInterval(() => fetch("/api/ping").catch(() => {}), 15000); fetch("/api/ping");
})();
