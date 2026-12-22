// eSurvey AI Hub — interfața de chat
const $ = (s, el = document) => el.querySelector(s);
const esc = window.escapeHtml;

// ------------------------------------------------------------ comunicare cu serverul
async function api(path, opts = {}) {
  const r = await fetch(path, {
    ...opts,
    headers: { "Content-Type": "application/json", "x-hub-request": "1", ...(opts.headers || {}) },
  });
  if (r.status === 401) { location.href = "/login"; throw new Error("Sesiunea a expirat."); }
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(d.detail || `Eroare ${r.status}`);
  return d;
}
const post = (path, body) => api(path, { method: "POST", body: JSON.stringify(body) });

function toast(text, bad = false) {
  const t = document.createElement("div");
  t.className = "toast" + (bad ? " bad" : "");
  t.textContent = text;
  document.body.appendChild(t);
  setTimeout(() => t.remove(), bad ? 6000 : 3000);
}

function modal(title, body, buttons, cls = "", sticky = false) {
  const bg = document.createElement("div");
  bg.className = "modal-bg";
  bg.innerHTML = `<div class="modal ${cls}" role="dialog" aria-modal="true"><h3>${esc(title)}</h3><div class="mb">${body}</div><div class="buttons">${buttons}</div></div>`;
  if (!sticky) {
    bg.addEventListener("mousedown", (e) => { if (e.target === bg) bg.remove(); });
    bg.addEventListener("keydown", (e) => { if (e.key === "Escape") bg.remove(); });
  }
  document.body.appendChild(bg);
  return bg;
}

// ------------------------------------------------------------ stare
const S = {
  me: null,
  models: [],
  chat: { id: null, title: "", messages: [], collections: [] },
  chats: [],
};

// Fiecare conversație își scrie răspunsul separat: S.live = conversațiile în lucru, chiar dacă pe ecran e alta.
S.live = new Set();
S.unread = new Set();
Object.defineProperty(S, "busy", { get: () => !!S.chat.run });
const liveChat = (id) => [...S.live].find((c) => c.id === id);
window.addEventListener("beforeunload", (e) => { if (S.live.size) e.preventDefault(); });      // închiderea paginii oprește răspunsul

// ------------------------------------------------------------ pornire
async function start() {
  try {
    S.me = await api("/api/me");
  } catch { return; }
  $("#who").textContent = S.me.name || S.me.user;
  $("#role").textContent = S.me.role === "admin" ? "administrator" : "utilizator";
  $("#ver").textContent = "versiunea " + S.me.version;
  $("#adminBtn").hidden = S.me.role !== "admin";
  if (S.me.needs_2fa_setup) return setup2fa(true);
  showPrevious();
  await Promise.all([loadModels(), loadChats(), loadCollections(), loadTemplates()]);
  renderChat();
  $("#input").focus();
}

function showPrevious() {
  let prev = null;
  try { prev = JSON.parse(sessionStorage.getItem("hub_prev") || "null"); sessionStorage.removeItem("hub_prev"); } catch { /* */ }
  if (prev && prev.time) toast(`Autentificarea anterioară: ${new Date(prev.time).toLocaleString("ro-RO")} de la ${prev.ip}`);
}

async function loadModels() {
  let d;
  try { d = await api("/api/models"); } catch (e) { d = { running: false, error: e.message, models: [] }; }
  S.models = d.models || [];
  const sel = $("#model");
  const keep = sel.value || localStorage.getItem("hub_model") || d.default;
  sel.innerHTML = S.models.length
    ? S.models.map((m) => `<option value="${esc(m.name)}">${esc(m.name)}${m.params ? " · " + esc(m.params) : ""}</option>`).join("")
    : `<option value="">(niciun model)</option>`;
  if (S.models.some((m) => m.name === keep)) sel.value = keep;
  else if (d.default) sel.value = d.default;
  const banner = $("#banner");
  if (!d.running) {
    banner.hidden = false;
    banner.textContent = "Modelele AI nu sunt disponibile acum. " + (d.error || "") ;
  } else if (!S.models.length) {
    banner.hidden = false;
    banner.textContent = "Ollama rulează, dar nu are niciun model de conversație. Descarcă unul din Server Manager → AI → Modele.";
  } else banner.hidden = true;
  $("#status").textContent = d.running ? `Ollama ${d.version || ""}` : "Ollama oprit";
  updateThink();
}

function currentModel() { return S.models.find((m) => m.name === $("#model").value); }
function updateThink() {
  const m = currentModel();
  const can = !!m && (m.caps || []).includes("thinking");
  $("#thinkWrap").hidden = !can;
  if (can) $("#think").checked = localStorage.getItem("hub_think") === "1";
}
$("#model").addEventListener("change", () => { localStorage.setItem("hub_model", $("#model").value); updateThink(); });
$("#think").addEventListener("change", () => localStorage.setItem("hub_think", $("#think").checked ? "1" : "0"));

// ------------------------------------------------------------ lista conversațiilor
async function loadChats() {
  try { S.chats = await api("/api/chats"); } catch (e) { toast(e.message, true); S.chats = []; }
  renderList();
}

function dayGroup(ts) {
  const d = new Date(ts * 1000), now = new Date();
  const days = Math.floor((new Date(now.toDateString()) - new Date(d.toDateString())) / 86400000);
  if (days === 0) return "Azi";
  if (days === 1) return "Ieri";
  if (days < 7) return "Ultimele 7 zile";
  if (days < 30) return "Ultimele 30 de zile";
  return "Mai vechi";
}

function renderList() {
  let html = "", last = "";
  for (const c of S.chats) {
    const g = dayGroup(c.updated);
    if (g !== last) { html += `<div class="group">${g}</div>`; last = g; }
    const mark = liveChat(c.id) ? '<i class="live" title="Se scrie răspunsul"></i>' : S.unread.has(c.id) ? '<i class="new-ans" title="Răspuns nou"></i>' : "";
    html += `<div class="chat ${c.id === S.chat.id ? "on" : ""}" data-id="${esc(c.id)}" title="${esc(c.title)}"><span>${esc(c.title)}</span>${mark}<button class="del" data-del="${esc(c.id)}" aria-label="Șterge conversația">×</button></div>`;
  }
  $("#chatList").innerHTML = html || `<div class="group">Nicio conversație încă</div>`;
}

$("#chatList").addEventListener("click", async (e) => {
  const del = e.target.closest("[data-del]");
  if (del) {
    e.stopPropagation();
    const run = liveChat(del.dataset.del);
    if (!confirm(run ? "În conversație se scrie un răspuns. O oprești și o ștergi?" : "Ștergi conversația?")) return;
    if (run) { run.gone = true; run.run?.abort(); await run.saving; }
    try { await api("/api/chats/" + del.dataset.del, { method: "DELETE" }); } catch (err) { return toast(err.message, true); }
    if (S.chat.id === del.dataset.del) newChat();
    return loadChats();
  }
  const item = e.target.closest("[data-id]");
  if (item) openChat(item.dataset.id);
});

async function openChat(id) {
  const turn = S.turn = (S.turn || 0) + 1;            // la clicuri rapide rămâne ultima alegere
  let chat = S.chat.id === id ? S.chat : liveChat(id);
  if (!chat) {
    let c; try { c = await api("/api/chats/" + id); } catch (err) { return toast(err.message, true); }
    if (turn !== S.turn) return;
    chat = liveChat(id) || { id: c.id, title: c.title, model: c.model, messages: c.messages || [], collections: c.collections || [] };
  }
  showChat(chat);
}

function showChat(chat) {
  S.chat = chat;
  S.unread.delete(chat.id);
  showView("chat");
  if (chat.model && S.models.some((m) => m.name === chat.model)) { $("#model").value = chat.model; updateThink(); }
  showBusy();
  renderList();
  renderChat();
  $("#side").classList.remove("open");
}

function newChat() {
  S.turn = (S.turn || 0) + 1;
  showChat({ id: null, title: "", messages: [], collections: S.chat.collections || [] });     // colecțiile alese rămân
  $("#input").focus();
}
$("#newChat").addEventListener("click", newChat);
document.querySelectorAll("#menuBtn, [data-menu]").forEach((b) => b.addEventListener("click", () => $("#side").classList.toggle("open")));

// ------------------------------------------------------------ afișarea mesajelor
function msgHtml(m, i) {
  if (m.role === "user") return `<div class="msg user">${sentAttHtml(m)}<div class="bubble">${esc(m.content)}</div></div>`;
  const think = m.thinking ? `<details class="thinking"><summary>Raționament</summary><div>${esc(m.thinking)}</div></details>` : "";
  const err = m.error ? `<div class="err">${esc(m.error)}</div>` : "";
  const meta = [m.model ? esc(m.model) : "", m.stats || ""].filter(Boolean).join(" · ");
  return `<div class="msg assistant" data-i="${i}">${think}${m.step ? `<div class="step">${esc(m.step)}…</div>` : ""}<div class="bubble ${m.pending ? "typing" : ""}">${citeLinks(window.renderMarkdown(m.content), m.sources, i)}</div>${err}${m.pending ? "" : sourcesHtml(m, i)}` +
    `<div class="meta">${meta ? `<span>${meta}</span>` : ""}${m.content && !m.pending ? `<button data-copy="${i}">Copiază răspunsul</button>` : ""}</div></div>`;
}

function renderChat() {
  updateSrcBtn();
  const inner = $("#inner");
  if (!S.chat.messages.length) {
    inner.innerHTML = `<div class="empty"><img src="/static/icon-192.png" alt=""><h2>Cu ce te pot ajuta?</h2>
      <p class="muted">Asistentul AI al eSurvey GeoControl, rulat local pe serverul firmei. Conversațiile rămân pe server.</p>
      <div class="ideas">${S.tpl.slice(0, 6).map((t) => `<button data-tpl="${t.id}">${esc(t.title)}</button>`).join("")}</div>
      <p><button class="link" data-tpl="all">Toate șabloanele de întrebări</button></p></div>`;
    return;
  }
  inner.innerHTML = S.chat.messages.map(msgHtml).join("");
  scrollDown(true);
}

function updateLast(chat = S.chat) {
  if (chat !== S.chat) return;                        // răspunsul se scrie în altă conversație decât cea de pe ecran
  const i = S.chat.messages.length - 1;
  const el = $(`.msg[data-i="${i}"]`);
  const html = msgHtml(S.chat.messages[i], i);
  if (el) el.outerHTML = html; else $("#inner").insertAdjacentHTML("beforeend", html);
  scrollDown();
}

function scrollDown(force = false) {
  const box = $("#msgs");
  const near = box.scrollHeight - box.scrollTop - box.clientHeight < 160;
  if (force || near) box.scrollTop = box.scrollHeight;
}

$("#inner").addEventListener("click", (e) => {
  const src = e.target.closest("[data-src]");
  if (src) { const [mi, n] = src.dataset.src.split("-").map(Number); return showSource(S.chat.messages[mi].sources.find((x) => x.n === n)); }
  const cp = e.target.closest("[data-copy]");
  if (cp) return copy(S.chat.messages[+cp.dataset.copy].content);
  const cb = e.target.closest("pre .copy");
  if (cb) return copy(cb.parentElement.querySelector("code").textContent);
});

async function copy(text) {
  try { await navigator.clipboard.writeText(text); toast("Copiat."); } catch { toast("Browserul nu permite copierea aici.", true); }
}

// ------------------------------------------------------------ trimiterea unui mesaj
const input = $("#input");
function autosize() { input.style.height = "auto"; input.style.height = Math.min(input.scrollHeight, 240) + "px"; }
input.addEventListener("input", autosize);
input.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); send(); }
});
$("#send").addEventListener("click", () => (S.busy ? S.chat.run.abort() : send()));

function showBusy() {
  const b = S.busy;
  $("#send").textContent = b ? "Oprește" : "Trimite";
  $("#send").classList.toggle("primary", !b);
  $("#model").disabled = b;
}

async function send() {
  const text = input.value.trim();
  const model = $("#model").value;
  if (!text || S.busy) return;
  if (!model) return toast("Nu e niciun model disponibil.", true);
  if (!attachReady()) return;
  const files = takeAttachments();
  input.value = "";
  autosize();
  const chat = S.chat;
  const history = chat.messages.filter((m) => !m.error || m.content).map((m) => ({ role: m.role, content: m.content, attachments: m.attachments }));
  chat.messages.push({ role: "user", content: text, ...(files.length ? { attachments: files } : {}) });
  const ans = { role: "assistant", content: "", thinking: "", model, pending: true };
  if (S.live.size) ans.step = "Așteaptă la rând: modelul răspunde în altă conversație";
  chat.messages.push(ans);
  const ctrl = new AbortController();
  chat.run = ctrl;
  chat.model = model;
  S.live.add(chat);
  renderChat();
  showBusy();
  const body = { model, messages: [...history, { role: "user", content: text, attachments: files }] };
  if (chat.collections.length) body.collections = chat.collections;
  if (!$("#thinkWrap").hidden) body.think = $("#think").checked;
  save(chat);                                         // întrebarea intră imediat în listă, ca să te poți întoarce la ea
  let frame = 0;
  const paint = () => { if (!frame) frame = requestAnimationFrame(() => { frame = 0; updateLast(chat); }); };
  try {
    const r = await fetch("/api/chat", {
      method: "POST", signal: ctrl.signal,
      headers: { "Content-Type": "application/json", "x-hub-request": "1" },
      body: JSON.stringify(body),
    });
    if (r.status === 401) { location.href = "/login"; return; }
    if (!r.ok) { const d = await r.json().catch(() => ({})); throw new Error(d.detail || `Eroare ${r.status}`); }
    const reader = r.body.getReader();
    const dec = new TextDecoder();
    let buf = "";
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      buf += dec.decode(value, { stream: true });
      let nl;
      while ((nl = buf.indexOf("\n")) >= 0) {
        const line = buf.slice(0, nl).trim();
        buf = buf.slice(nl + 1);
        if (!line) continue;
        let ev;
        try { ev = JSON.parse(line); } catch { continue; }
        if (ev.type !== "status" && ev.type !== "meta") ans.step = "";
        if (ev.type === "delta") ans.content += ev.content;
        else if (ev.type === "thinking") ans.thinking += ev.content;
        else if (ev.type === "status") ans.step = ev.text;
        else if (ev.type === "error") ans.error = ev.message;
        else if (ev.type === "meta") {
          if (ev.sources) ans.sources = ev.sources;
          ans.note = [ev.note, ev.trimmed ? `${ev.trimmed} mesaje vechi nu au mai încăput în memoria modelului` : ""].filter(Boolean).join(" · ");
        }
        else if (ev.type === "done") {
          ans.stats = [ev.seconds ? `${ev.tokens} tokeni în ${ev.seconds} s` : "", ev.reason === "length" ? "răspuns tăiat (limita de lungime)" : ""]
            .filter(Boolean).join(" · ");
        }
        paint();
      }
    }
  } catch (e) {
    ans.error = e.name === "AbortError" ? "Oprit." : e.message;
  } finally {
    if (frame) cancelAnimationFrame(frame);
    ans.pending = false;
    ans.step = "";
    if (ans.note) ans.stats = [ans.stats, ans.note].filter(Boolean).join(" · ");
    if (!ans.content && !ans.error) ans.error = "Modelul nu a trimis niciun răspuns.";
    chat.run = null;
    S.live.delete(chat);
    const here = chat === S.chat && !$("#chatView").hidden;
    if (chat === S.chat) { showBusy(); updateLast(chat); }
    await save(chat);
    if (here) { if (document.activeElement === document.body) input.focus(); }
    else if (!chat.gone && chat !== S.chat) { S.unread.add(chat.id); renderList(); toast(`${ans.error && !ans.content ? "Răspuns oprit" : "Răspuns gata"}: ${chat.title}`); }
  }
}

// Salvările aceleiași conversații merg pe rând: a doua are nevoie de numărul primit la prima.
function save(chat) {
  chat.saving = (chat.saving || Promise.resolve()).then(async () => {
    if (chat.gone) return;
    try {
      const msgs = chat.messages.filter((m) => !m.pending).map((m) => ({ role: m.role, content: m.content, thinking: m.thinking || undefined, model: m.model, sources: m.sources, attachments: m.attachments }));
      const r = await post("/api/chats", { id: chat.id, title: chat.title, model: chat.model, messages: msgs, collections: chat.collections });
      const isNew = !chat.id;
      chat.id = r.id;
      chat.title = r.title;
      if (isNew || S.chats[0]?.id !== r.id) await loadChats(); else renderList();
    } catch (e) { toast("Conversația nu a putut fi salvată: " + e.message, true); }
  });
  return chat.saving;
}

// ------------------------------------------------------------ autentificarea în doi pași (2FA) pentru contul meu
// forced=true: administrator fără 2FA — nu poate face nimic altceva până nu îl configurează
async function setup2fa(forced, creds = {}) {
  let r;
  try { r = await post("/api/me/2fa/begin", creds); } catch (e) { toast(e.message, true); return; }
  const m = modal(forced ? "Activează autentificarea în doi pași" : "Autentificare în doi pași", `
    ${forced ? '<div class="notice">Pentru administratori, 2FA e obligatoriu. Configurează-l ca să poți folosi Hub-ul.</div>' : ""}
    <p style="margin-top:0">Scanează codul cu Google Authenticator, Microsoft Authenticator sau altă aplicație de autentificare, apoi scrie codul de 6 cifre afișat.</p>
    <div class="qr">${r.qr}<br><code>${esc(r.secret)}</code></div>
    <div class="form-row"><label>Cod din aplicație</label><input id="c2" inputmode="numeric" maxlength="7" autocomplete="one-time-code"></div>`,
    `${forced ? '<button data-x="out" class="danger" style="margin-right:auto">Ieșire din cont</button>' : '<button data-x="no">Anulează</button>'}<button class="primary" data-x="ok">Activează</button>`,
    "", forced);    // obligatoriu: fără închidere la clic în afară sau Escape
  const mm = m;
  $("#c2", mm).focus();
  mm.addEventListener("click", async (e) => {
    const x = e.target.dataset.x;
    if (x === "no") mm.remove();
    if (x === "out") { try { await post("/api/logout", {}); } finally { location.href = "/login"; } }
    if (x === "ok") {
      try { await post("/api/me/2fa/confirm", { code: $("#c2", mm).value }); mm.remove(); toast("Autentificarea în doi pași e activă."); if (forced) location.reload(); else S.me.totp = true; }
      catch (err) { toast(err.message, true); }
    }
  });
}

// ------------------------------------------------------------ contul meu
$("#acctBtn").addEventListener("click", () => {
  const admin = S.me.role === "admin", two = S.me.twofa || S.me.public;
  const m = modal("Contul meu", `
    <p class="muted" style="margin-top:0">Conectat ca <b>${esc(S.me.user)}</b> (${admin ? "administrator" : "utilizator"}).</p>
    <h4 style="margin:14px 0 8px">Schimbă parola</h4>
    <div class="form-row"><label>Parola actuală</label><input type="password" id="pc" autocomplete="current-password"></div>
    <div class="form-row"><label>Parola nouă (minim 12 caractere)</label><input type="password" id="pn" autocomplete="new-password"></div>
    ${S.me.totp && S.me.twofa ? '<div class="form-row"><label>Cod 2FA</label><input id="pk" inputmode="numeric" maxlength="7" autocomplete="one-time-code"></div>' : ""}
    ${two ? `<h4 style="margin:18px 0 8px">Autentificare în doi pași (2FA)</h4>
    <p class="muted" style="margin:0 0 8px">${S.me.public ? `${S.me.totp ? "Activă: poți intra și" : "Inactivă. Activează-o ca să poți intra"} din afara biroului, la <b>${esc(S.me.publicUrl)}</b>, cu parola și codul de pe telefon.${S.me.external ? "" : " În birou ajunge parola."}` : S.me.totp ? "Activă: la autentificare îți cere și codul de pe telefon." : "Inactivă. Opțională pentru utilizatori: la autentificare îți va cere și codul de pe telefon."}${admin && !S.me.public ? " Obligatorie pentru administratori." : ""}</p>
    <button data-x="2fa">${S.me.totp ? "Mută pe alt telefon" : "Activează 2FA"}</button>${S.me.totp && !admin ? ' <button data-x="2off" class="danger">Dezactivează</button>' : ""}` : ""}`,
  `<button data-x="out" class="danger" style="margin-right:auto">Ieșire din cont</button><button data-x="no">Închide</button><button class="primary" data-x="pw">Schimbă parola</button>`);
  m.addEventListener("click", async (e) => {
    const x = e.target.dataset.x;
    if (x === "no") m.remove();
    if (x === "2fa") {
      let creds = {};
      if (S.me.totp || S.me.public) {
        creds = await new Promise((res) => {
          const q = modal(S.me.totp ? "Mută 2FA pe alt telefon" : "Activează 2FA", `<div class="form-row"><label>Parola ta</label><input type="password" id="qp" autocomplete="current-password"></div>${S.me.totp && S.me.twofa ? '<div class="form-row"><label>Codul de pe telefonul actual</label><input id="qc" inputmode="numeric" maxlength="7"></div>' : ""}`,
            `<button data-x="no">Anulează</button><button class="primary" data-x="ok">Continuă</button>`);
          q.addEventListener("click", (ev) => { const y = ev.target.dataset.x; if (!y) return; const v = { password: $("#qp", q).value, code: $("#qc", q)?.value || "" }; q.remove(); res(y === "ok" ? v : null); });
        });
        if (!creds) return;
      }
      m.remove(); setup2fa(false, creds);
    }
    if (x === "2off") {
      const code = await askCode("Dezactivezi autentificarea în doi pași pentru contul tău.");
      if (code === null) return;
      try { await post("/api/me/2fa/disable", { code }); S.me.totp = false; m.remove(); toast("2FA dezactivat."); } catch (err) { toast(err.message, true); }
    }
    if (x === "out") { try { await post("/api/logout", {}); } finally { location.href = "/login"; } }
    if (x === "pw") {
      try {
        await post("/api/me/password", { current: $("#pc", m).value, new: $("#pn", m).value, code: $("#pk", m)?.value || "" });
        m.remove();
        toast("Parola a fost schimbată. Celelalte sesiuni au fost închise.");
      } catch (err) { toast(err.message, true); }
    }
  });
});

// ------------------------------------------------------------ administrare
$("#adminBtn").addEventListener("click", () => openAdmin("users"));

function openAdmin(tab) {
  const m = modal("Administrare", `<div id="adm"></div>`, `<button data-x="no">Închide</button>`, "wide");
  const mb = $(".mb", m);
  mb.insertAdjacentHTML("beforebegin", `<div class="tabs"><a data-t="users">Utilizatori</a><a data-t="settings">Setări</a><a data-t="audit">Jurnal</a></div>`);
  const show = (t) => {
    m.querySelectorAll("[data-t]").forEach((a) => a.classList.toggle("on", a.dataset.t === t));
    ({ users: admUsers, settings: admSettings, audit: admAudit })[t]($("#adm", m));
  };
  m.addEventListener("click", (e) => {
    if (e.target.dataset.x === "no") m.remove();
    const t = e.target.closest("[data-t]");
    if (t) show(t.dataset.t);
  });
  show(tab);
}

function askCode(text) {
  if (S.me && S.me.twofa === false) {     // 2FA oprit: doar confirmare
    return new Promise((res) => {
      const m = modal("Confirmare", `<p style="margin-top:0">${text}</p>`, `<button data-x="no">Anulează</button><button class="primary" data-x="yes">Confirmă</button>`);
      m.addEventListener("click", (e) => { const x = e.target.dataset.x; if (x) { m.remove(); res(x === "yes" ? "" : null); } });
    });
  }
  return new Promise((res) => {
    const m = modal("Confirmă cu codul 2FA", `<p style="margin-top:0">${text}</p><div class="form-row"><label>Codul tău 2FA</label><input id="cc" inputmode="numeric" maxlength="7" autocomplete="one-time-code"></div>`,
      `<button data-x="no">Anulează</button><button class="primary" data-x="yes">Confirmă</button>`);
    const inp = $("#cc", m);
    inp.focus();
    const done = (ok) => { const v = inp.value.trim(); m.remove(); res(ok ? v : null); };
    inp.addEventListener("keydown", (e) => { if (e.key === "Enter") done(true); });
    m.addEventListener("click", (e) => { const x = e.target.dataset.x; if (x) done(x === "yes"); });
  });
}

function showQr(user, r) {
  const m = modal(`2FA pentru ${user}`, `<div class="notice">Scanează codul cu Google Authenticator sau Microsoft Authenticator pe telefonul lui <b>${esc(user)}</b>. Codul se arată o singură dată.</div>
    <div class="qr">${r.qr}<br><code>${esc(r.secret)}</code></div>`, `<button class="primary" data-x="ok">Gata</button>`);
  m.addEventListener("click", (e) => { if (e.target.dataset.x === "ok") m.remove(); });
}

async function admUsers(el) {
  el.innerHTML = `<p class="muted">Se încarcă…</p>`;
  let users;
  try { users = await api("/api/admin/users"); } catch (e) { el.innerHTML = `<div class="notice">${esc(e.message)}</div>`; return; }
  el.innerHTML = `<table class="list"><thead><tr><th>Utilizator</th><th>Nume</th><th>Rol</th>${S.me.twofa || S.me.public ? "<th>2FA</th>" : ""}<th>Ultima conectare</th><th></th></tr></thead><tbody>
    ${users.map((u) => `<tr><td><b>${esc(u.user)}</b></td><td>${esc(u.name)}</td>
      <td><span class="pill ${u.role === "admin" ? "admin" : ""}">${u.role === "admin" ? "administrator" : "utilizator"}</span></td>
      ${S.me.twofa || S.me.public ? `<td>${u.totp ? "da" : '<span class="muted">nu</span>'}</td>` : ""}
      <td>${u.last_login ? esc(new Date(u.last_login).toLocaleString("ro-RO")) : "—"}</td>
      <td class="act">${u.user === S.me.user ? "" : `<button data-role="${esc(u.user)}" data-v="${u.role === "admin" ? "utilizator" : "admin"}">${u.role === "admin" ? "Fă utilizator" : "Fă admin"}</button>
        ${S.me.twofa || S.me.public ? `<button data-2fa="${esc(u.user)}" data-admin="${u.role === "admin" ? 1 : ""}" ${u.role !== "admin" && !u.totp ? "disabled" : ""}>${u.role === "admin" ? "2FA nou" : "Resetează 2FA"}</button>` : ""} <button class="danger" data-del="${esc(u.user)}">Șterge</button>`}</td></tr>`).join("")}
    </tbody></table>
    <h4 style="margin:20px 0 8px">Cont nou</h4>
    <div class="grid2">
      <div class="form-row"><label>Utilizator (pentru autentificare)</label><input id="nu" autocomplete="off"></div>
      <div class="form-row"><label>Nume afișat</label><input id="nn" autocomplete="off"></div>
      <div class="form-row"><label>Parolă inițială (minim 12 caractere)</label><input id="np" type="password" autocomplete="new-password"></div>
      <div class="form-row"><label>Rol</label><select id="nr"><option value="utilizator">Utilizator</option><option value="admin">Administrator</option></select></div>
    </div>
    <button class="primary" id="ncreate">Creează contul</button>`;
  $("#ncreate", el).addEventListener("click", async () => {
    const user = $("#nu", el).value.trim();
    const code = await askCode(`Creezi contul <b>${esc(user)}</b>.`);
    if (code === null) return;
    try {
      const r = await post("/api/admin/users", { action: "create", user, name: $("#nn", el).value, password: $("#np", el).value, role: $("#nr", el).value, code });
      if (r.qr) showQr(user, r); else toast(`Contul ${user} a fost creat. Comunică-i parola inițială.`);
      admUsers(el);
    } catch (e) { toast(e.message, true); }
  });
  el.querySelector("tbody").addEventListener("click", async (e) => {
    const b = e.target.closest("button");
    if (!b) return;
    let action, user, text, extra = {};
    if (b.dataset.del) { action = "delete"; user = b.dataset.del; text = `Ștergi contul <b>${esc(user)}</b>. Conversațiile lui rămân pe server.`; }
    else if (b.dataset["2fa"]) { action = "reset2fa"; user = b.dataset["2fa"]; text = b.dataset.admin ? `Generezi un cod 2FA nou pentru <b>${esc(user)}</b> (telefon nou sau pierdut). Sesiunile lui se închid.` : `Scoți 2FA pentru <b>${esc(user)}</b> (telefon pierdut). Și-l poate activa din nou din „Cont”. Sesiunile lui se închid.`; }
    else if (b.dataset.role) { action = "role"; user = b.dataset.role; extra.role = b.dataset.v; text = `<b>${esc(user)}</b> devine ${b.dataset.v === "admin" ? "administrator (dacă nu are 2FA, i se va cere să-l configureze la următoarea intrare)" : "utilizator"}.`; }
    else return;
    const code = await askCode(text);
    if (code === null) return;
    try {
      const r = await post("/api/admin/users", { action, user, code, ...extra });
      if (r.qr) showQr(user, r); else toast("Gata.");
      admUsers(el);
    } catch (err) { toast(err.message, true); }
  });
}

async function admSettings(el) {
  el.innerHTML = `<p class="muted">Se încarcă…</p>`;
  let s;
  try { s = await api("/api/admin/settings"); } catch (e) { el.innerHTML = `<div class="notice">${esc(e.message)}</div>`; return; }
  // doar modelele descărcate care pot face treaba; cel ales rămâne în listă și dacă nu mai e pe server
  const pickModel = (cap, now) => {
    const l = s.models.filter((m) => m.caps.includes(cap)).map((m) => m.name.replace(/:latest$/, "")), have = (now || "").replace(/:latest$/, "");
    return (have && !l.includes(have) ? `<option value="${esc(now)}" selected>${esc(now)} (nu e descărcat)</option>` : "") + l.map((n) => `<option value="${esc(n)}" ${n === have ? "selected" : ""}>${esc(n)}</option>`).join("");
  };
  el.innerHTML = `
    <div class="notice">Modelele se descarcă și se administrează din Server Manager → AI. Aici alegi doar ce folosește Hub-ul.</div>
    <div class="grid2">
      <div class="form-row"><label>Model implicit</label><select id="sm"><option value="">(primul din listă)</option>${S.models.map((m) => `<option ${m.name === s.default_model ? "selected" : ""}>${esc(m.name)}</option>`).join("")}</select></div>
      <div class="form-row"><label>Memoria de lucru a modelului (context, tokeni)</label><input id="sc" type="number" min="2048" max="131072" step="1024" value="${s.context}"></div>
    </div>
    <div class="grid2">
      <div class="form-row"><label>Model pentru căutarea în documente (embedding)</label><select id="se">${pickModel("embedding", s.embed_model)}</select></div>
      <div class="form-row"><label>Model care citește scanările</label><select id="so"><option value="">(nu citi scanările)</option>${pickModel("vision", s.ocr_model)}</select></div>
    </div>
    <div class="testm"><button id="stest">Probează viteza modelului implicit</button><span id="stres" class="muted">Durează până la un minut, cu încărcarea în placa video.</span></div>
    <p style="margin-top:0">Planuri DWG în chat: ${s.oda ? '<span class="pill ok">ODA File Converter găsit</span>' : '<span class="pill warn">ODA File Converter nu e instalat</span> <span class="muted">Se instalează pe server de la opendesign.com; Hub-ul îl găsește singur. DXF merge și fără el.</span>'}</p>
    <p class="muted" style="margin-top:0">Dacă schimbi modelul de căutare, documentele se pregătesc din nou, automat. Pentru răspunsuri pe documente, un context de 16384 lasă loc pentru mai multe fragmente.</p>
    <div class="form-row"><label>Instrucțiuni pentru model (prompt de sistem, trimis la fiecare conversație)</label><textarea id="sp" rows="7">${esc(s.system_prompt || "")}</textarea></div>
    <p class="testm"><button id="spdef">Pune textul implicit</button><span class="muted" id="spwarn"></span></p>
    <button class="primary" id="ssave">Salvează</button>`;
  const warn = () => { $("#spwarn", el).textContent = $("#sp", el).value.trim() ? "" : "Gol: modelul nu știe că lucrează pentru o firmă de cadastru și nici că nu are voie să inventeze articole de lege."; };
  warn();
  $("#sp", el).addEventListener("input", warn);
  $("#spdef", el).addEventListener("click", () => { $("#sp", el).value = s.default_prompt; warn(); toast("Apasă Salvează ca să rămână."); });
  $("#stest", el).addEventListener("click", async (e) => {
    const model = $("#sm", el).value || S.models[0]?.name, out = $("#stres", el);
    if (!model) return toast("Nu e niciun model descărcat.", true);
    e.target.disabled = true; out.textContent = `Se probează ${model}…`;
    try {
      const r = await post("/api/admin/test-model", { model });
      const how = r.tokens_s >= 25 ? "rapid" : r.tokens_s >= 10 ? "bun pentru chat" : "lent";
      out.innerHTML = `<b>${esc(r.model)}: ${String(r.tokens_s).replace(".", ",")} tokeni/s</b> (${how}) · ${String(r.gb).replace(".", ",")} GB la context ${r.context}${r.gpu === null ? "" : r.gpu >= 99 ? " · tot în placa video" : r.gpu < 1 ? " · <b>rulează doar pe procesor</b>" : ` · <b>${r.gpu}% în placa video</b>, restul în RAM (un context mai mic ajută)`}`;
    } catch (err) { out.textContent = err.message; }
    e.target.disabled = false;
  });
  $("#ssave", el).addEventListener("click", async () => {
    try {
      await post("/api/admin/settings", { default_model: $("#sm", el).value, context: +$("#sc", el).value, embed_model: $("#se", el).value, ocr_model: $("#so", el).value, system_prompt: $("#sp", el).value });
      toast("Setări salvate.");
    } catch (e) { toast(e.message, true); }
  });
}

async function admAudit(el) {
  el.innerHTML = `<p class="muted">Se încarcă…</p>`;
  let rows;
  try { rows = await api("/api/admin/audit"); } catch (e) { el.innerHTML = `<div class="notice">${esc(e.message)}</div>`; return; }
  el.innerHTML = `<table class="list"><thead><tr><th>Ora</th><th>Utilizator</th><th>Acțiune</th><th>Detalii</th><th>IP</th></tr></thead><tbody>
    ${rows.map((r) => `<tr style="${r.ok ? "" : "color:var(--bad)"}"><td>${esc(new Date(r.time).toLocaleString("ro-RO"))}</td><td>${esc(r.user || "")}</td><td>${esc(r.action)}</td><td>${esc(r.detail || "")}</td><td>${esc(r.ip || "")}</td></tr>`).join("") || `<tr><td colspan="5" class="muted">Nimic încă.</td></tr>`}
    </tbody></table>`;
}

document.addEventListener("DOMContentLoaded", start);     // după ce s-a încărcat și docs.js
