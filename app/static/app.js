/* NARA front-end: vanilla JS, no build step, no external CDN. */

const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];

/* Inline SVG icons keep the UI independent of emoji fonts. */
const svg = (paths, extra = "") =>
  `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" ${extra}>${paths}</svg>`;

const ICONS = {
  sparkles: svg('<path d="M12 3l1.9 4.6L18.5 9.5 13.9 11.4 12 16l-1.9-4.6L5.5 9.5l4.6-1.9L12 3z"/><path d="M18.5 15.5l.9 2.1 2.1.9-2.1.9-.9 2.1-.9-2.1-2.1-.9 2.1-.9.9-2.1z"/>'),
  search: svg('<circle cx="11" cy="11" r="6.5"/><path d="M16 16l4.5 4.5"/>'),
  code: svg('<path d="M9 7l-5 5 5 5"/><path d="M15 7l5 5-5 5"/>'),
  chart: svg('<path d="M4 20V10"/><path d="M10 20V4"/><path d="M16 20v-7"/><path d="M22 20H2"/>'),
  doc: svg('<path d="M14 3H7a2 2 0 00-2 2v14a2 2 0 002 2h10a2 2 0 002-2V8l-5-5z"/><path d="M14 3v5h5"/><path d="M9 13h6M9 17h4"/>'),
  pen: svg('<path d="M16.5 3.5a2.1 2.1 0 013 3L8 18l-4 1 1-4L16.5 3.5z"/>'),
  globe: svg('<circle cx="12" cy="12" r="9"/><path d="M3 12h18"/><path d="M12 3c2.6 2.6 2.6 15.4 0 18-2.6-2.6-2.6-15.4 0-18z"/>'),
  cap: svg('<path d="M2 9l10-5 10 5-10 5L2 9z"/><path d="M6 11.5V17c0 1.7 2.7 3 6 3s6-1.3 6-3v-5.5"/>'),
  paperclip: svg('<path d="M20 11.5l-8 8a5 5 0 01-7-7l8.5-8.5a3.4 3.4 0 014.8 4.8L10 17.3a1.8 1.8 0 01-2.6-2.6l7.4-7.4"/>'),
  send: svg('<path d="M4 12l16-8-6 16-3.2-6.8L4 12z"/>'),
  stop: svg('<rect x="7" y="7" width="10" height="10" rx="2"/>'),
  menu: svg('<path d="M4 7h16M4 12h16M4 17h16"/>'),
  clock: svg('<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/>'),
  brain: svg('<path d="M9 4a3 3 0 00-3 3 3 3 0 00-1 5.8V16a3 3 0 003 3h1V4H9z"/><path d="M15 4a3 3 0 013 3 3 3 0 011 5.8V16a3 3 0 01-3 3h-1V4h1z"/>'),
  link: svg('<path d="M10 13a4 4 0 005.7 0l2.3-2.3a4 4 0 10-5.7-5.7L11 6.3"/><path d="M14 11a4 4 0 00-5.7 0L6 13.3a4 4 0 105.7 5.7l1.3-1.3"/>'),
  calc: svg('<rect x="5" y="3" width="14" height="18" rx="2.5"/><path d="M8.5 7.5h7M8.5 12h.01M12 12h.01M15.5 12h.01M8.5 16h.01M12 16h.01M15.5 16h.01"/>'),
  terminal: svg('<rect x="3" y="4" width="18" height="16" rx="2.5"/><path d="M7 9l3 3-3 3M12.5 15H17"/>'),
  save: svg('<path d="M5 3h11l3 3v15H5z"/><path d="M8 3v6h8V3"/><path d="M8 15h8"/>'),
  folder: svg('<path d="M3 7a2 2 0 012-2h4l2 2h8a2 2 0 012 2v8a2 2 0 01-2 2H5a2 2 0 01-2-2V7z"/>'),
  list: svg('<path d="M8 6h13M8 12h13M8 18h13M3.5 6h.01M3.5 12h.01M3.5 18h.01"/>'),
  tool: svg('<path d="M14.5 3.5a4.5 4.5 0 00-6 6L3 15v6h6l5.5-5.5a4.5 4.5 0 006-6L17 13l-3-3 2.5-6.5z"/>'),
  copy: svg('<rect x="9" y="9" width="11" height="11" rx="2"/><path d="M15 5H6a1 1 0 00-1 1v9"/>'),
};

const MODE_ICONS = {
  general: "sparkles",
  research: "search",
  coding: "code",
  data: "chart",
  doc: "doc",
  writer: "pen",
  translator: "globe",
  tutor: "cap",
};

const TOOL_ICONS = {
  web_search: "search",
  fetch_url: "link",
  calculator: "calc",
  python: "terminal",
  write_file: "save",
  read_file: "folder",
  list_files: "list",
  remember: "brain",
  recall: "search",
  now: "clock",
};

const state = {
  modes: [],
  models: [],
  defaultModel: null,
  conv: null,
  messages: [],
  docs: [],
  mode: "general",
  model: null,
  skills: [],
  streaming: false,
  controller: null,
  stick: true,
};

/* ------------------------------------------------------------------ helpers */
/* Di GitHub Pages UI ini dilayani statis, jadi backend dipilih lewat window.NARA_API. */
const API_BASE = String(window.NARA_API || "").replace(/\/+$/, "");
const apiUrl = (path) => (/^https?:\/\//.test(path) ? path : `${API_BASE}${path}`);

function toast(message) {
  const el = $("#toast");
  el.textContent = message;
  el.classList.add("show");
  clearTimeout(el._t);
  el._t = setTimeout(() => el.classList.remove("show"), 2600);
}

async function api(path, options = {}) {
  const res = await fetch(apiUrl(path), {
    headers: options.body instanceof FormData ? {} : { "Content-Type": "application/json" },
    ...options,
  });
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const data = await res.json();
      detail = data.error || data.detail || detail;
    } catch (_) {}
    throw new Error(detail);
  }
  return res.status === 204 ? null : res.json();
}

const esc = (s) =>
  String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

/* ------------------------------------------------------------ markdown (md) */
const MEDIA_KINDS = {
  gif: "img", png: "img", jpg: "img", jpeg: "img", webp: "img", svg: "img",
  mp4: "video", webm: "video", mov: "video",
  mp3: "audio", wav: "audio", ogg: "audio",
};

function artifact(url, label) {
  const ext = (url.split(".").pop() || "").toLowerCase();
  const kind = MEDIA_KINDS[ext];
  const caption = `<figcaption>${esc(label || url)}</figcaption>`;
  if (kind === "img") return `<figure class="artifact"><img src="${url}" alt="${esc(label || "")}" loading="lazy">${caption}</figure>`;
  if (kind === "video") return `<figure class="artifact"><video src="${url}" controls playsinline loop></video>${caption}</figure>`;
  if (kind === "audio") return `<figure class="artifact"><audio src="${url}" controls></audio>${caption}</figure>`;
  return `<a href="${url}" target="_blank" rel="noopener" download>${esc(label || url)}</a>`;
}

function inline(text) {
  const codes = [];
  let out = text.replace(/`([^`\n]+)`/g, (_, code) => {
    codes.push(`<code>${code}</code>`);
    return `\u0001${codes.length - 1}\u0001`;
  });
  out = out
    .replace(/!?\[([^\]]*)\]\(\/api\/files\/([^)\s]+)\)/g, (_, label, path) => artifact(apiUrl(`/api/files/${path}`), label))
    .replace(/(^|[\s(])(\/api\/files\/[^\s<)]+)/g, (_, pre, url) => `${pre}<a href="${apiUrl(url)}" target="_blank" rel="noopener" download>${url}</a>`)
    .replace(/!\[([^\]]*)\]\((https?:[^)\s]+)\)/g, '<a href="$2" target="_blank" rel="noopener">$1</a>')
    .replace(/\[([^\]]+)\]\((https?:[^)\s]+)\)/g, '<a href="$2" target="_blank" rel="noopener">$1</a>')
    .replace(/(^|[\s(])(https?:\/\/[^\s<)]+)/g, '$1<a href="$2" target="_blank" rel="noopener">$2</a>')
    .replace(/\*\*\*([^*]+)\*\*\*/g, "<strong><em>$1</em></strong>")
    .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
    .replace(/(^|[\s(])\*([^*\n]+)\*/g, "$1<em>$2</em>")
    .replace(/(^|[\s(])_([^_\n]+)_/g, "$1<em>$2</em>")
    .replace(/~~([^~]+)~~/g, "<del>$1</del>");
  return out.replace(/\u0001(\d+)\u0001/g, (_, i) => codes[Number(i)]);
}

function md(src) {
  const fences = [];
  let text = String(src || "").replace(/```([\w+-]*)\n?([\s\S]*?)(?:```|$)/g, (_, lang, code) => {
    fences.push(`<pre><code data-lang="${esc(lang)}">${esc(code.replace(/\n$/, ""))}</code></pre>`);
    return `\u0002${fences.length - 1}\u0002`;
  });

  const lines = esc(text).split("\n");
  const html = [];
  let para = [];
  let list = null;

  const flushPara = () => {
    if (para.length) {
      html.push(`<p>${inline(para.join(" "))}</p>`);
      para = [];
    }
  };
  const flushList = () => {
    if (list) {
      html.push(`<${list.type}>${list.items.map((i) => `<li>${inline(i)}</li>`).join("")}</${list.type}>`);
      list = null;
    }
  };

  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    const trimmed = line.trim();

    if (!trimmed) {
      flushPara();
      flushList();
      continue;
    }

    const fenceMatch = trimmed.match(/^\u0002(\d+)\u0002$/);
    if (fenceMatch) {
      flushPara();
      flushList();
      html.push(fences[Number(fenceMatch[1])]);
      continue;
    }

    const heading = trimmed.match(/^(#{1,4})\s+(.*)$/);
    if (heading) {
      flushPara();
      flushList();
      const level = heading[1].length;
      html.push(`<h${level}>${inline(heading[2])}</h${level}>`);
      continue;
    }

    if (/^(---+|\*\*\*+|___+)$/.test(trimmed)) {
      flushPara();
      flushList();
      html.push("<hr />");
      continue;
    }

    // table
    if (trimmed.startsWith("|") && lines[i + 1] && /^\|[\s:|-]+\|$/.test(lines[i + 1].trim())) {
      flushPara();
      flushList();
      const rows = [];
      let j = i;
      while (j < lines.length && lines[j].trim().startsWith("|")) {
        rows.push(lines[j].trim());
        j++;
      }
      const cells = (row) => row.replace(/^\||\|$/g, "").split("|").map((c) => c.trim());
      const head = cells(rows[0]);
      const body = rows.slice(2).map(cells);
      html.push(
        `<table><thead><tr>${head.map((c) => `<th>${inline(c)}</th>`).join("")}</tr></thead><tbody>${body
          .map((r) => `<tr>${r.map((c) => `<td>${inline(c)}</td>`).join("")}</tr>`)
          .join("")}</tbody></table>`
      );
      i = j - 1;
      continue;
    }

    const quote = trimmed.match(/^&gt;\s?(.*)$/);
    if (quote) {
      flushPara();
      flushList();
      html.push(`<blockquote>${inline(quote[1])}</blockquote>`);
      continue;
    }

    const bullet = trimmed.match(/^[-*+]\s+(.*)$/);
    const ordered = trimmed.match(/^\d+[.)]\s+(.*)$/);
    if (bullet || ordered) {
      flushPara();
      const type = bullet ? "ul" : "ol";
      if (!list || list.type !== type) {
        flushList();
        list = { type, items: [] };
      }
      list.items.push((bullet || ordered)[1]);
      continue;
    }

    if (list) flushList();
    para.push(trimmed);
  }
  flushPara();
  flushList();
  return html.join("\n");
}

/* ------------------------------------------------------------------ sidebar */
function renderModes() {
  const wrap = $("#modeList");
  wrap.innerHTML = "";
  state.modes.forEach((mode) => {
    const btn = document.createElement("button");
    btn.className = "mode" + (mode.id === state.mode ? " active" : "");
    btn.dataset.mode = mode.id;
    btn.innerHTML = `<span class="mi">${ICONS[MODE_ICONS[mode.id] || "tool"]}</span><span class="mt">${esc(mode.label)}</span><span class="mc">${mode.tools.length}</span>`;
    btn.title = mode.tagline;
    btn.addEventListener("click", () => {
      setMode(mode.id);
      closeSidebar();
    });
    wrap.appendChild(btn);
  });
}

function renderModels() {
  const select = $("#modelSelect");
  const chosen = state.models.find((m) => m.id === state.model);
  if (chosen && chosen.available === false) {
    const fallback = state.defaultModel;
    if (fallback && fallback !== state.model) {
      state.model = fallback;
      localStorage.nara_model = fallback;
      toast(`Model ${chosen.label} belum aktif di runtime — memakai ${labelOf(fallback)}`);
    }
  }
  select.innerHTML = state.models
    .map((m) => {
      const off = m.available === false;
      const label = off ? `${m.label} · belum aktif` : m.label;
      return `<option value="${esc(m.id)}"${m.id === state.model ? " selected" : ""}${off ? " disabled" : ""}>${esc(label)}</option>`;
    })
    .join("");
  $("#modelChip").textContent = labelOf(state.model);
  select.onchange = () => {
    state.model = select.value;
    $("#modelChip").textContent = labelOf(state.model);
    localStorage.nara_model = state.model;
  };
}

function labelOf(id) {
  return state.models.find((m) => m.id === id)?.label || id;
}

async function refreshModels() {
  try {
    const data = await api("/api/models");
    state.models = data.models;
    state.defaultModel = data.default_model;
    renderModels();
  } catch (_) {
    /* keep the last known list */
  }
}

function renderSkills(list) {
  state.skills = list || [];
  const wrap = $("#skillList");
  wrap.innerHTML = "";
  $("#skillCount").textContent = state.skills.length ? `(${state.skills.length})` : "";
  $("#skillChip").classList.toggle("hidden", !state.skills.length);
  $("#skillChip").textContent = `${state.skills.length} skill`;

  if (!state.skills.length) {
    $("#skillHint").textContent =
      "Belum ada keterampilan. Tempel tautan GitHub, mis. github.com/anthropics/skills/tree/main/skills/pdf";
    return;
  }
  $("#skillHint").textContent =
    "Keterampilan aktif ikut terbaca agen di semua mode. Klik nama untuk status aktif/nonaktif.";

  state.skills.forEach((skill) => {
    const row = document.createElement("div");
    const on = skill.enabled !== false;
    row.className = "skill" + (on ? "" : " off");
    row.title = `${skill.description || ""}\n${skill.source || ""}`;
    row.innerHTML = `<span class="dot"></span><span class="name">${esc(skill.name)}</span>
      <button class="toggle" title="${on ? "Nonaktifkan" : "Aktifkan"}">${on ? "aktif" : "nonaktif"}</button>
      <button class="del" title="Hapus keterampilan">✕</button>`;
    row.querySelector(".toggle").addEventListener("click", async (event) => {
      event.stopPropagation();
      try {
        await api(`/api/skills/${skill.slug}`, {
          method: "PATCH",
          body: JSON.stringify({ enabled: !on }),
        });
        await refreshSkills();
        toast(`Keterampilan "${skill.name}" ${on ? "dinonaktifkan" : "diaktifkan"}.`);
      } catch (err) {
        toast(`Gagal mengubah status: ${err.message}`);
      }
    });
    row.querySelector(".del").addEventListener("click", async (event) => {
      event.stopPropagation();
      if (!confirm(`Hapus keterampilan "${skill.name}"?`)) return;
      try {
        await api(`/api/skills/${skill.slug}`, { method: "DELETE" });
        await refreshSkills();
        toast(`Keterampilan "${skill.name}" dihapus.`);
      } catch (err) {
        toast(`Gagal menghapus: ${err.message}`);
      }
    });
    wrap.appendChild(row);
  });
}

async function refreshSkills() {
  try {
    const data = await api("/api/skills");
    renderSkills(data.skills);
  } catch (_) {
    /* biarkan daftar terakhir */
  }
}

async function installSkill(url) {
  const btn = $("#skillBtn");
  const input = $("#skillUrl");
  const value = (url || input.value || "").trim();
  if (!value) {
    toast("Tempel dulu tautan GitHub-nya.");
    return;
  }
  btn.disabled = true;
  btn.textContent = "…";
  $("#skillHint").textContent = "Mengunduh dari GitHub…";
  try {
    const data = await api("/api/skills", { method: "POST", body: JSON.stringify({ url: value }) });
    const skill = data.skill;
    input.value = "";
    await refreshSkills();
    const extra = data.replaced ? "diperbarui" : "dipasang";
    toast(`Keterampilan "${skill.name}" ${extra} (${skill.files.length} berkas).`);
    $("#skillHint").textContent = `"${skill.name}" ${extra}: ${skill.description}`;
    if (skill.flagged && skill.flagged.length) {
      toast(`Catatan keamanan: ${skill.flagged[0]}`);
    }
  } catch (err) {
    $("#skillHint").textContent = `Gagal memasang: ${err.message}`;
    toast(`Gagal memasang: ${err.message}`);
  } finally {
    btn.disabled = false;
    btn.textContent = "Pasang";
  }
}

function renderConversations(list) {
  const wrap = $("#convList");
  wrap.innerHTML = "";
  $("#historyCount").textContent = list.length ? `(${list.length})` : "";
  if (!list.length) {
    wrap.innerHTML = '<div class="empty-hint">Belum ada riwayat. Mulai percakapan baru.</div>';
    return;
  }
  list.forEach((conv) => {
    const row = document.createElement("div");
    row.className = "conv" + (state.conv && conv.id === state.conv.id ? " active" : "");
    row.innerHTML = `<span class="title">${esc(conv.title)}</span><button class="del" title="Hapus">✕</button>`;
    row.querySelector(".title").addEventListener("click", () => {
      openConversation(conv.id);
      closeSidebar();
    });
    row.querySelector(".del").addEventListener("click", async (event) => {
      event.stopPropagation();
      if (!confirm(`Hapus percakapan "${conv.title}"?`)) return;
      await api(`/api/conversations/${conv.id}`, { method: "DELETE" });
      if (state.conv && state.conv.id === conv.id) resetView();
      refreshConversations();
    });
    wrap.appendChild(row);
  });
}

async function refreshConversations() {
  const data = await api("/api/conversations");
  renderConversations(data.conversations);
}

function setMode(modeId) {
  const mode = state.modes.find((m) => m.id === modeId) || state.modes[0];
  if (!mode) return;
  state.mode = mode.id;
  localStorage.nara_mode = mode.id;
  $$(".mode").forEach((el) => el.classList.toggle("active", el.dataset.mode === mode.id));
  $("#modeIcon").innerHTML = ICONS[MODE_ICONS[mode.id] || "tool"];
  $("#modeLabel").textContent = mode.label;
  $("#modeTagline").textContent = mode.tagline;
  $("#toolChip").textContent = mode.tools.length ? `${mode.tools.length} alat` : "tanpa alat";
  renderStarters(mode);
  if (state.conv && state.conv.mode !== mode.id) {
    api(`/api/conversations/${state.conv.id}`, {
      method: "PATCH",
      body: JSON.stringify({ mode: mode.id }),
    }).catch(() => {});
    state.conv.mode = mode.id;
  }
}

function renderStarters(mode) {
  const wrap = $("#starters");
  wrap.innerHTML = "";
  (mode.starters || []).forEach((text) => {
    const btn = document.createElement("button");
    btn.className = "starter";
    btn.innerHTML = `<span class="s-ico">${ICONS[MODE_ICONS[mode.id] || "tool"]}</span>${esc(text)}`;
    btn.addEventListener("click", () => {
      $("#input").value = text;
      send();
    });
    wrap.appendChild(btn);
  });
}

/* ------------------------------------------------------------------- thread */
function resetView() {
  state.conv = null;
  state.messages = [];
  state.docs = [];
  localStorage.removeItem("nara_conv");
  $("#thread").innerHTML = "";
  $("#empty").classList.remove("hidden");
  $("#docTray").innerHTML = "";
  renderConversations(state.convListCache || []);
  refreshConversations();
}

function showThread(show) {
  $("#empty").classList.toggle("hidden", show);
}

function renderMessage(msg) {
  const role = msg.role;
  const wrapper = document.createElement("div");
  wrapper.className = `msg ${role}`;

  if (role === "user") {
    const docNames = (msg.meta && msg.meta.docs ? msg.meta.docs.length : 0)
      ? `<div class="meta"><span class="inline-ico">${ICONS.paperclip}</span>${msg.meta.docs.length} dokumen</div>`
      : "";
    wrapper.innerHTML = `<div class="body">${docNames}<div class="bubble">${esc(msg.content)}</div></div>`;
    return wrapper;
  }

  wrapper.innerHTML = `
    <div class="avatar">N</div>
    <div class="body">
      <div class="meta">NARA · ${esc((msg.meta && msg.meta.model) || "model")}</div>
      <div class="steps"></div>
      <div class="md">${md(msg.content)}</div>
      <div class="actions">
        <button class="mini-btn copy">Salin</button>
      </div>
    </div>`;
  const stepsEl = wrapper.querySelector(".steps");
  ((msg.meta && msg.meta.steps) || []).forEach((step) => stepsEl.appendChild(toolCard(step)));
  wrapper.querySelector(".copy").addEventListener("click", () => copyText(msg.content));
  return wrapper;
}

function toolCard(step, pending = false) {
  const card = document.createElement("div");
  card.className = "tool" + (pending ? "" : " done");
  const argText = Object.entries(step.args || {})
    .map(([k, v]) => `${k}=${typeof v === "string" ? v : JSON.stringify(v)}`)
    .join(", ");
  card.innerHTML = `
    <div class="tool-head">
      ${pending ? '<span class="spinner"></span>' : `<span class="tool-ico">${ICONS[TOOL_ICONS[step.tool] || "tool"]}</span>`}
      <span class="tool-name">${esc(step.tool)}</span>
      <span class="tool-args">${esc(argText.slice(0, 90))}</span>
      <span class="tool-ms">${step.ms ? step.ms + " ms" : ""}</span>
      <span class="tool-chev">▶</span>
    </div>
    <div class="tool-out"><pre>${esc(step.output || (pending ? "menjalankan…" : ""))}</pre></div>`;
  card.querySelector(".tool-head").addEventListener("click", () => card.classList.toggle("open"));
  return card;
}

function copyText(text) {
  navigator.clipboard
    .writeText(text)
    .then(() => toast("Disalin ke clipboard"))
    .catch(() => toast("Gagal menyalin"));
}

/* ---------------------------------------------------------------- composer */
function autoGrow(el) {
  el.style.height = "auto";
  el.style.height = Math.min(el.scrollHeight, 190) + "px";
}

async function send() {
  if (state.streaming) return;
  const input = $("#input");
  const text = input.value.trim();
  if (!text) return;

  if (!state.conv) {
    const conv = await api("/api/conversations", {
      method: "POST",
      body: JSON.stringify({ mode: state.mode }),
    });
    state.conv = conv;
    localStorage.nara_conv = conv.id;
  }

  input.value = "";
  autoGrow(input);
  showThread(true);

  const userMsg = { role: "user", content: text, meta: { docs: state.docs.map((d) => d.id) } };
  $("#thread").appendChild(renderMessage(userMsg));
  state.stick = true;
  scrollDown(true);

  const docIds = state.docs.map((d) => d.id);
  state.docs = [];
  $("#docTray").innerHTML = "";

  // assistant shell
  const shell = document.createElement("div");
  shell.className = "msg assistant";
  shell.innerHTML = `
    <div class="avatar">N</div>
    <div class="body">
      <div class="meta"><span class="phase">berpikir…</span></div>
      <details class="think hidden"><summary><span class="inline-ico">${ICONS.brain}</span>proses berpikir</summary><div class="think-body"></div></details>
      <div class="steps"></div>
      <div class="md"><span class="typing"><i></i><i></i><i></i></span></div>
      <div class="actions hidden"><button class="mini-btn copy">Salin</button></div>
    </div>`;
  $("#thread").appendChild(shell);

  const mdEl = shell.querySelector(".md");
  const stepsEl = shell.querySelector(".steps");
  const thinkEl = shell.querySelector(".think");
  const thinkBody = shell.querySelector(".think-body");
  const phase = shell.querySelector(".phase");
  const actions = shell.querySelector(".actions");

  let buffer = "";
  let frame = null;
  const paint = () => {
    if (frame) return;
    frame = requestAnimationFrame(() => {
      frame = null;
      mdEl.innerHTML = md(buffer);
      if (state.stick) scrollDown();
    });
  };

  setStreaming(true);

  try {
    const res = await fetch(apiUrl("/api/chat"), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        conversation_id: state.conv.id,
        message: text,
        mode: state.mode,
        model: state.model,
        doc_ids: docIds,
      }),
      signal: state.controller.signal,
    });
    if (!res.ok || !res.body) {
      const data = await res.json().catch(() => ({}));
      throw new Error(data.error || `HTTP ${res.status}`);
    }

    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let pending = "";

    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      pending += decoder.decode(value, { stream: true });
      const parts = pending.split("\n\n");
      pending = parts.pop();
      for (const part of parts) {
        const evLine = part.split("\n").find((l) => l.startsWith("event:"));
        const dataLine = part.split("\n").find((l) => l.startsWith("data:"));
        if (!dataLine) continue;
        const type = evLine ? evLine.slice(6).trim() : "message";
        let data = {};
        try {
          data = JSON.parse(dataLine.slice(5).trim());
        } catch (_) {}
        handleEvent(type, data, {
          mdEl,
          stepsEl,
          thinkEl,
          thinkBody,
          phase,
          actions,
          paint,
          append: (t) => (buffer += t),
          set: (t) => (buffer = t),
        });
      }
    }
  } catch (err) {
    if (err.name === "AbortError") {
      phase.textContent = "dihentikan";
    } else {
      buffer += `\n\n**Terjadi kesalahan.** ${err.message}`;
      paint();
    }
  } finally {
    if (frame) cancelAnimationFrame(frame);
    mdEl.innerHTML = md(buffer || "_(kosong)_");
    shell.querySelector(".meta").innerHTML = `NARA · ${esc(state.model || "model")}`;
    actions.classList.remove("hidden");
    actions.querySelector(".copy").addEventListener("click", () => copyText(buffer));
    if (thinkEl.classList.contains("hidden")) thinkEl.remove();
    setStreaming(false);
    state.controller = null;
    refreshConversations();
    if (state.stick) scrollDown();
  }
}

function handleEvent(type, data, ctx) {
  switch (type) {
    case "step":
      if (data.n > 1) ctx.phase.textContent = `langkah ${data.n}/${data.max}`;
      break;
    case "reasoning":
      if (!data.delta) break;
      ctx.thinkEl.classList.remove("hidden");
      ctx.thinkBody.textContent += data.delta;
      if (ctx.thinkBody.textContent.length > 4000) ctx.thinkBody.textContent = ctx.thinkBody.textContent.slice(-4000);
      break;
    case "token":
      ctx.phase.textContent = "menulis…";
      ctx.append(data.delta);
      ctx.paint();
      break;
    case "tool_call": {
      ctx.phase.textContent = `menjalankan ${data.tool}…`;
      const card = toolCard({ tool: data.tool, args: data.args }, true);
      card.dataset.tool = data.tool;
      ctx.stepsEl.appendChild(card);
      if (state.stick) scrollDown();
      break;
    }
    case "tool_result": {
      const cards = [...ctx.stepsEl.querySelectorAll(".tool")];
      const card = cards.reverse().find((c) => c.dataset.tool === data.tool && !c.classList.contains("done"));
      if (card) card.replaceWith(toolCard(data));
      break;
    }
    case "status":
      if (data.message) ctx.phase.textContent = data.message;
      break;
    case "final":
      ctx.phase.textContent = "selesai";
      if (typeof data.content === "string") {
        ctx.set(data.content);
        ctx.paint();
      }
      break;
    case "replace":
      ctx.set(data.content || "");
      ctx.paint();
      break;
    case "error":
      ctx.append(`\n\n**⚠️ ${data.message}**`);
      ctx.paint();
      break;
    default:
      break;
  }
}

function setStreaming(on) {
  state.streaming = on;
  $("#sendBtn").classList.toggle("hidden", on);
  $("#stopBtn").classList.toggle("hidden", !on);
  $("#input").disabled = false;
  if (on) state.controller = new AbortController();
}

function scrollDown(force = false) {
  const thread = $("#thread");
  if (force || state.stick) thread.scrollTop = thread.scrollHeight;
}

/* ------------------------------------------------------------------ actions */
async function openConversation(id) {
  try {
    const data = await api(`/api/conversations/${id}`);
    state.conv = data.conversation;
    state.messages = data.messages;
    state.docs = [];
    localStorage.nara_conv = id;
    $("#docTray").innerHTML = "";
    setMode(data.conversation.mode || "general");
    const thread = $("#thread");
    thread.innerHTML = "";
    data.messages.forEach((msg) => thread.appendChild(renderMessage(msg)));
    showThread(data.messages.length > 0);
    scrollDown(true);
    renderConversations(state.convListCache || []);
    refreshConversations();
  } catch (err) {
    toast(`Gagal membuka percakapan: ${err.message}`);
    resetView();
  }
}

async function newChat() {
  const conv = await api("/api/conversations", {
    method: "POST",
    body: JSON.stringify({ mode: state.mode }),
  });
  state.conv = conv;
  state.docs = [];
  localStorage.nara_conv = conv.id;
  $("#thread").innerHTML = "";
  $("#docTray").innerHTML = "";
  showThread(false);
  renderStarters(state.modes.find((m) => m.id === state.mode));
  refreshConversations();
  $("#input").focus();
}

async function uploadFile(file) {
  if (!state.conv) {
    const conv = await api("/api/conversations", {
      method: "POST",
      body: JSON.stringify({ mode: state.mode }),
    });
    state.conv = conv;
    localStorage.nara_conv = conv.id;
  }
  const form = new FormData();
  form.append("file", file);
  const btn = $("#attachBtn");
  btn.innerHTML = '<span class="spinner"></span>';
  try {
    const doc = await api(`/api/upload?conversation_id=${state.conv.id}`, { method: "POST", body: form });
    state.docs.push(doc);
    renderDocTray();
    toast(`${doc.filename} siap (${Math.round(doc.chars / 1000)}k karakter)`);
  } catch (err) {
    toast(`Upload gagal: ${err.message}`);
  } finally {
    btn.innerHTML = ICONS.paperclip;
  }
}

function renderDocTray() {
  const tray = $("#docTray");
  tray.innerHTML = "";
  state.docs.forEach((doc, idx) => {
    const chip = document.createElement("div");
    chip.className = "doc-chip";
    chip.innerHTML = `<span class="doc-ico">${ICONS.doc}</span><span>${esc(doc.filename)}</span><button title="Hapus">✕</button>`;
    chip.querySelector("button").addEventListener("click", () => {
      api(`/api/documents/${doc.id}`, { method: "DELETE" }).catch(() => {});
      state.docs.splice(idx, 1);
      renderDocTray();
    });
    tray.appendChild(chip);
  });
}

function closeSidebar() {
  $("#sidebar").classList.remove("open");
  $("#scrim").classList.remove("show");
}

async function checkHealth() {
  const el = $("#llmStatus");
  try {
    const data = await api("/api/health");
    if (data.status === "ok") {
      el.className = "status ok";
      el.innerHTML = "<i></i> model siap";
    } else {
      el.className = "status bad";
      el.innerHTML = `<i></i> ${esc(data.llm)}`;
    }
  } catch (err) {
    el.className = "status bad";
    el.innerHTML = "<i></i> backend tidak terjangkau";
  }
}

/* --------------------------------------------------------------------- boot */
async function boot() {
  const data = await api("/api/bootstrap");
  state.modes = data.modes;
  state.models = data.models;
  state.defaultModel = data.default_model;
  state.model = localStorage.nara_model && data.models.some((m) => m.id === localStorage.nara_model)
    ? localStorage.nara_model
    : data.default_model;
  state.convListCache = data.conversations;

  renderModes();
  renderModels();
  renderConversations(data.conversations);
  renderSkills(data.skills || []);
  $("#modelChip").textContent = labelOf(state.model);
  setMode(localStorage.nara_mode || "general");
  checkHealth();
  setTimeout(refreshModels, 20000);
  setTimeout(refreshModels, 60000);

  const last = localStorage.nara_conv;
  if (last) {
    await openConversation(last).catch(() => {});
  }

  // events
  $("#composer").addEventListener("submit", (event) => {
    event.preventDefault();
    send();
  });
  $("#input").addEventListener("input", (event) => autoGrow(event.target));
  $("#input").addEventListener("keydown", (event) => {
    if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
      event.preventDefault();
      send();
    }
  });
  $("#newChat").addEventListener("click", () => {
    newChat();
    closeSidebar();
  });
  $("#skillForm").addEventListener("submit", (event) => {
    event.preventDefault();
    installSkill();
  });
  $("#stopBtn").addEventListener("click", () => state.controller && state.controller.abort());
  $("#attachBtn").addEventListener("click", () => $("#fileInput").click());
  $("#fileInput").addEventListener("change", (event) => {
    const file = event.target.files[0];
    if (file) uploadFile(file);
    event.target.value = "";
  });
  $("#menuBtn").addEventListener("click", () => {
    $("#sidebar").classList.add("open");
    $("#scrim").classList.add("show");
  });
  $("#scrim").addEventListener("click", closeSidebar);

  $("#thread").addEventListener("scroll", () => {
    const el = $("#thread");
    state.stick = el.scrollHeight - el.scrollTop - el.clientHeight < 80;
  });

  document.addEventListener("dragover", (e) => e.preventDefault());
  document.addEventListener("drop", (e) => {
    e.preventDefault();
    if (e.dataTransfer.files[0]) uploadFile(e.dataTransfer.files[0]);
  });
}

boot().catch((err) => {
  console.error(err);
  toast(`Gagal memuat: ${err.message}`);
});
