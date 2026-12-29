// eSurvey AI Hub — documente: colecții, dosare, încărcare, căutare și sursele din răspunsuri
// Folosește funcțiile din app.js ($, api, post, modal, toast, esc, S), încărcat înaintea acestui fișier.
const D = { view: "chat", colls: [], cid: null, folder: "", list: null, timer: 0, up: [], uploading: false, hits: null };
const fmtSize = (b) => b < 1024 ? b + " B" : b < 1048576 ? (b / 1024).toFixed(0) + " KB" : b < 1073741824 ? (b / 1048576).toFixed(1) + " MB" : (b / 1073741824).toFixed(1) + " GB";
const nDocs = (n) => n === 0 ? "niciun document" : n === 1 ? "un document" : `${n}${n % 100 > 0 && n % 100 < 20 ? "" : " de"} documente`;
const collOf = (cid) => D.colls.find((c) => c.id === cid);
const base = (p) => p.split("/").pop();

// ------------------------------------------------------------ comutarea între conversații și documente
function showView(v) {
  D.view = v;
  $("#chatView").hidden = v !== "chat";
  $("#docsView").hidden = v !== "docs";
  $("#newChat").hidden = $("#chatList").hidden = v !== "chat";
  $("#docNav").hidden = v !== "docs";
  $("#calcView").hidden = v !== "calc";
  document.querySelectorAll("[data-view]").forEach((b) => b.classList.toggle("on", b.dataset.view === v));
  clearTimeout(D.timer);
  if (v === "docs") refreshDocs();
}
$("#side .views").addEventListener("click", (e) => { const b = e.target.closest("[data-view]"); if (b) { showView(b.dataset.view); if (b.dataset.view === "docs") openColl(null); } });

async function loadCollections() {
  try { const d = await api("/api/docs/collections"); D.colls = d.collections; D.state = d.state; } catch (e) { toast(e.message, true); }
  updateSrcBtn();
}

// ------------------------------------------------------------ pagina
async function refreshDocs() {
  clearTimeout(D.timer);
  const turn = D.turn = (D.turn || 0) + 1;            // un răspuns întârziat nu are voie să schimbe ce s-a deschis între timp
  await loadCollections();
  if (turn !== D.turn) return;
  if (D.cid && !collOf(D.cid)) { D.cid = null; D.folder = ""; }
  if (D.cid) {
    let list = null;
    try { list = await api("/api/docs/collections/" + D.cid); } catch (e) { if (turn === D.turn) toast(e.message, true); }
    if (turn !== D.turn) return;
    if (list) { D.list = list; D.state = list.state; } else if (!D.list) D.cid = null;      // o eroare trecătoare nu închide colecția deschisă
  }
  if (D.view !== "docs") return;
  renderNav();
  if (!D.hits) renderDocs();
  const busy = D.colls.some((c) => c.working);
  const why = busy && D.state?.waiting;
  $("#docBanner").hidden = !why;
  $("#docBanner").textContent = why ? `Procesarea documentelor așteaptă: ${why}. Continuă singură.` : "";
  if (busy) D.timer = setTimeout(refreshDocs, 3000);
}

function openColl(cid, folder = "") {
  D.cid = cid; D.folder = folder; D.hits = null; D.list = null;
  $("#side").classList.remove("open");
  if (D.view === "docs" && D.colls.length) { renderNav(); renderDocs(); }      // răspuns imediat la clic, înainte să vină lista
  refreshDocs();
}

// Singurul loc care scrie în pagină: dacă nimic nu s-a schimbat, nu redesenează (nu se pierde poziția sau un clic în curs).
function paintDocs(html) {
  const el = $("#docs");
  if (html !== D.lastHtml || el.firstElementChild?.id === "hits") { el.innerHTML = html; D.lastHtml = html; }
}

function renderNav() {
  $("#docNav").innerHTML = `<button class="new" data-newcoll>＋ Colecție nouă</button><div class="group">Colecții</div>` +
    (D.colls.map((c) => `<div class="chat ${c.id === D.cid ? "on" : ""}" data-coll="${c.id}" tabindex="0" role="button"><span>${esc(c.name)}</span><small>${c.docs}</small></div>`).join("") || `<div class="group">Nicio colecție încă</div>`);
}
$("#docNav").addEventListener("click", (e) => {
  if (e.target.closest("[data-newcoll]")) return editColl();
  const c = e.target.closest("[data-coll]"); if (c) openColl(c.dataset.coll);
});
$("#docNav").addEventListener("keydown", (e) => { const c = e.key === "Enter" && e.target.closest("[data-coll]"); if (c) openColl(c.dataset.coll); });

function renderDocs() {
  if (!D.cid) {
    paintDocs(`<div class="dhead"><div><h2>Documente</h2><p class="muted">Pune aici legi, proceduri și lucrări. Le poți căuta după sens și poți întreba asistentul pe baza lor. Rămân pe serverul firmei.</p></div><button class="primary" data-act="newcoll">Colecție nouă</button></div>
      ${D.colls.length ? `<div class="cards">${D.colls.map((c) => `<button class="card" data-open="${c.id}"><b>${esc(c.name)}</b>${c.descr ? `<span>${esc(c.descr)}</span>` : ""}
        <small>${nDocs(c.docs)} · ${fmtSize(c.size)}${c.working ? ` · ${c.working} în lucru` : ""}${c.errors ? ` · <em>${c.errors} cu probleme</em>` : ""}</small>
        <small>${c.shared ? "comună" : "privată"}${c.owner !== S.me.user ? ` · a lui ${esc(c.owner)}` : ""}${c.can_write ? "" : " · doar citire"}</small></button>`).join("")}</div>`
        : `<div class="drop">Nu ai încă nicio colecție. Creează una, de exemplu „Legislație” sau „Proceduri OCPI”.</div>`}`);
    return;
  }
  const c = collOf(D.cid), L = D.list, f = D.folder;
  if (!c || !L) return paintDocs(`<div class="dhead"><div><h2 class="crumbs">${esc(c?.name || "")}</h2></div></div><div class="drop">Se încarcă…</div>`);
  const subs = L.folders.filter((p) => p.startsWith(f ? f + "/" : "") && !p.slice(f ? f.length + 1 : 0).includes("/") && p !== f);
  const docs = L.docs.filter((d) => d.folder === f);
  const crumbs = [`<a href="#" data-folder="">${esc(c.name)}</a>`, ...f.split("/").filter(Boolean).map((p, i, a) => `<a href="#" data-folder="${esc(a.slice(0, i + 1).join("/"))}">${esc(p)}</a>`)].join(" / ");
  const count = (p) => L.docs.filter((d) => d.folder === p || d.folder.startsWith(p + "/")).length;
  const st = (d) => {
    const p = D.state?.doc;
    if (d.status === "gata") return d.note ? `<span class="pill warn">parțial</span> <small>${esc(d.note)}</small>` : `<span class="pill ok">gata</span>`;
    if (d.status === "eroare") return `<span class="pill bad">problemă</span> <small>${esc(d.note)}</small>`;
    if (p && p.id === d.id) return `<span class="pill work">${esc(p.step)}</span>${p.total ? ` <progress max="${p.total}" value="${p.done}"></progress> <small>${p.done} din ${p.total}</small>` : ""}`;
    return `<span class="pill">la rând</span>`;
  };
  const html = `<div class="dhead"><div><h2 class="crumbs">${crumbs}</h2>${!f && c.descr ? `<p class="muted">${esc(c.descr)}</p>` : ""}</div>
      <div class="acts">${c.can_write ? `<button class="primary" data-act="files">Încarcă fișiere</button><button data-act="dir">Încarcă un dosar</button><button data-act="mkdir">Dosar nou</button>` : ""}
      <button data-act="ask">Întreabă asistentul</button>${c.can_manage && !f ? `<button data-act="edit">Setări și drepturi</button>` : ""}</div></div>
    <div id="upbox">${upHtml()}</div>
    ${subs.length || docs.length ? `<table class="list docs-t"><thead><tr><th>Nume</th><th>Stare</th><th>Pagini</th><th>Mărime</th><th>Adăugat</th><th></th></tr></thead><tbody>
      ${subs.map((p) => `<tr><td><a href="#" class="dir" data-folder="${esc(p)}">${esc(base(p))}/</a></td><td colspan="4" class="muted">${nDocs(count(p))}</td><td class="act">${c.can_write ? `<button class="danger" data-rmdir="${esc(p)}">Șterge</button>` : ""}</td></tr>`).join("")}
      ${docs.map((d) => `<tr class="${d.old ? "old" : ""}"><td><a href="/api/docs/document/${d.id}/file" target="_blank" rel="noopener">${esc(d.name)}</a>${d.old ? ' <span class="pill">versiune veche</span>' : ""}</td><td>${st(d)}</td>
        <td>${d.pages > 1 || d.ext === ".pdf" ? d.pages || "" : ""}</td><td>${fmtSize(d.size)}</td><td title="${esc(d.user)}">${new Date(d.created * 1000).toLocaleDateString("ro-RO")}</td>
        <td class="act"><button data-more="${d.id}">Opțiuni</button></td></tr>`).join("")}</tbody></table>`
      : `<div class="drop">${c.can_write ? "Trage fișiere aici sau apasă „Încarcă fișiere”.<br><small>PDF (și scanat), Word .docx, text, RTF, HTML, JPG, PNG, TIF · cel mult 200 MB fiecare</small>" : "Nu sunt documente aici."}</div>`}`;
  paintDocs(html);
}

$("#docs").addEventListener("click", async (e) => {
  const t = (s) => e.target.closest(s);
  if (t("[data-open]")) return openColl(t("[data-open]").dataset.open);
  if (t("[data-folder]")) { e.preventDefault(); D.folder = t("[data-folder]").dataset.folder; return renderDocs(); }
  if (t("[data-hit]")) return showSource(D.hits.hits[+t("[data-hit]").dataset.hit]);
  if (t("[data-rmdir]")) {
    const p = t("[data-rmdir]").dataset.rmdir, n = D.list.docs.filter((d) => d.folder === p || d.folder.startsWith(p + "/")).length;
    if (!(await askYes(`Ștergi dosarul <b>${esc(p)}</b>${n ? ` cu tot ce conține (${nDocs(n)})` : ""}?`, "Șterge"))) return;
    try { await post(`/api/docs/collections/${D.cid}/folder`, { action: "delete", path: p }); toast("Dosar șters."); } catch (err) { toast(err.message, true); }
    return refreshDocs();
  }
  if (t("[data-more]")) return docMenu(D.list.docs.find((d) => d.id === t("[data-more]").dataset.more));
  const a = t("[data-act]")?.dataset.act;
  if (a === "newcoll") editColl();
  if (a === "edit") editColl(collOf(D.cid));
  if (a === "files" || a === "dir") pick(a === "dir");
  if (a === "ask") { newChat(); S.chat.collections = [D.cid]; updateSrcBtn(); $("#input").focus(); }
  if (a === "closehits") { D.hits = null; $("#dq").value = ""; D.lastHtml = ""; refreshDocs(); }
  if (a === "mkdir") {
    const n = await askText("Dosar nou", "Numele dosarului");
    if (!n) return;
    try { await post(`/api/docs/collections/${D.cid}/folder`, { path: (D.folder ? D.folder + "/" : "") + n.replace(/[\\/]/g, " ") }); } catch (err) { toast(err.message, true); }
    refreshDocs();
  }
});

function askYes(text, ok = "Da") {
  return new Promise((res) => {
    const m = modal("Confirmare", `<p style="margin-top:0">${text}</p>`, `<button data-x="no">Anulează</button><button class="primary" data-x="yes">${esc(ok)}</button>`);
    m.addEventListener("click", (e) => { const x = e.target.dataset.x; if (x) { m.remove(); res(x === "yes"); } });
  });
}
function askText(title, label, value = "", list = null) {
  return new Promise((res) => {
    const m = modal(title, `<div class="form-row"><label for="atx">${esc(label)}</label><input id="atx" value="${esc(value)}" ${list ? 'list="atl"' : ""}>${list ? `<datalist id="atl">${list.map((x) => `<option value="${esc(x)}">`).join("")}</datalist>` : ""}</div>`,
      `<button data-x="no">Anulează</button><button class="primary" data-x="yes">Gata</button>`);
    const i = $("#atx", m); i.focus(); i.select();
    const done = (ok) => { const v = i.value.trim(); m.remove(); res(ok ? v : null); };
    i.addEventListener("keydown", (e) => { if (e.key === "Enter") done(true); });
    m.addEventListener("click", (e) => { const x = e.target.dataset.x; if (x) done(x === "yes"); });
  });
}

function docMenu(d) {
  const c = collOf(D.cid), w = c.can_write;
  const m = modal(d.name, `<p class="muted" style="margin-top:0">Adăugat de ${esc(d.user)} la ${new Date(d.created * 1000).toLocaleString("ro-RO")} · ${fmtSize(d.size)}${d.chunks ? ` · ${d.chunks === 1 ? "un fragment" : d.chunks + " fragmente"}` : ""}</p>${d.note ? `<div class="notice">${esc(d.note)}</div>` : ""}
    <div class="stack"><button data-x="text">Vezi textul citit</button>
    ${w ? `<button data-x="move">Mută în alt dosar</button><button data-x="old">${d.old ? "Marchează ca versiune în vigoare" : "Marchează ca versiune veche (nu mai apare la căutare)"}</button>
    <button data-x="again">Citește din nou documentul</button><button data-x="del" class="danger">Șterge documentul</button>` : ""}</div>`, `<button data-x="no">Închide</button>`);
  m.addEventListener("click", async (e) => {
    const x = e.target.dataset.x; if (!x) return;
    m.remove();
    try {
      if (x === "text") return showText(d);
      if (x === "move") {
        const f = await askText("Mută documentul", "Dosar (gol = direct în colecție; un nume nou creează dosarul)", d.folder, D.list.folders);
        if (f === null) return;
        await post("/api/docs/document/" + d.id, { folder: f });
      }
      if (x === "old") await post("/api/docs/document/" + d.id, { old: !d.old });
      if (x === "again") await post("/api/docs/document/" + d.id, { again: true });
      if (x === "del") {
        if (!(await askYes(`Ștergi <b>${esc(d.name)}</b>? Fișierul dispare de pe server.`, "Șterge"))) return;
        await api("/api/docs/document/" + d.id, { method: "DELETE" });
      }
    } catch (err) { toast(err.message, true); }
    refreshDocs();
  });
}

async function showText(d) {
  let r; try { r = await api(`/api/docs/document/${d.id}/text`); } catch (e) { return toast(e.message, true); }
  const m = modal(r.name, r.pages.length ? r.pages.map((p) => `${p.page ? `<h4>Pagina ${p.page}${p.ocr ? ' <span class="pill">citită din scanare</span>' : ""}</h4>` : ""}<pre class="doctext">${esc(p.text || "(fără text)")}</pre>`).join("") + (r.more ? `<p class="muted">… încă ${r.more} pagini</p>` : "") : `<p class="muted">Documentul nu a fost citit încă.</p>`,
    `<button data-x="no">Închide</button>`, "wide");
  m.addEventListener("click", (e) => { if (e.target.dataset.x === "no") m.remove(); });
}

// ------------------------------------------------------------ colecție: nume și drepturi
async function editColl(c = null) {
  let people = [];
  try { people = await api("/api/docs/people"); } catch (e) { return toast(e.message, true); }
  if (c) people = people.filter((p) => p.user !== c.owner);
  const acc = c?.access || {};
  const sel = (u) => `<select data-acc="${esc(u)}"><option value="">fără acces</option><option value="citire" ${acc[u] === "citire" ? "selected" : ""}>${u === "*" ? "pot citi" : "poate citi"}</option><option value="scriere" ${acc[u] === "scriere" ? "selected" : ""}>${u === "*" ? "pot citi și adăuga" : "poate citi și adăuga"}</option></select>`;
  const m = modal(c ? "Setări și drepturi" : "Colecție nouă", `
    <div class="form-row"><label for="cn">Nume</label><input id="cn" maxlength="80" value="${esc(c?.name || "")}" placeholder="ex. Legislație"></div>
    <div class="form-row"><label for="cd">Descriere (opțional)</label><input id="cd" maxlength="300" value="${esc(c?.descr || "")}"></div>
    <h4 style="margin:14px 0 6px">Cine are acces</h4>
    <table class="list"><tbody><tr><td><b>Toți colegii</b></td><td class="act">${sel("*")}</td></tr>
    ${people.map((p) => `<tr><td>${esc(p.name || p.user)}${p.name ? ` <span class="muted">${esc(p.user)}</span>` : ""}</td><td class="act">${sel(p.user)}</td></tr>`).join("")}</tbody></table>
    <p class="muted">Tu${c && c.owner !== S.me.user ? "" : ", ca proprietar,"} și administratorii aveți mereu acces complet.</p>`,
    `${c ? '<button data-x="del" class="danger" style="margin-right:auto">Șterge colecția</button>' : ""}<button data-x="no">Anulează</button><button class="primary" data-x="ok">Salvează</button>`);
  $("#cn", m).focus();
  m.addEventListener("click", async (e) => {
    const x = e.target.dataset.x;
    if (x === "no") m.remove();
    if (x === "del" && (await askYes(`Ștergi colecția <b>${esc(c.name)}</b> cu toate documentele din ea (${nDocs(c.docs)})? Nu se poate anula.`, "Șterge tot"))) {
      try { await api("/api/docs/collections/" + c.id, { method: "DELETE" }); m.remove(); toast("Colecție ștearsă."); openColl(null); } catch (err) { toast(err.message, true); }
    }
    if (x === "ok") {
      const access = {};
      m.querySelectorAll("[data-acc]").forEach((s) => { if (s.value) access[s.dataset.acc] = s.value; });
      try { const r = await post("/api/docs/collections", { id: c?.id, name: $("#cn", m).value, descr: $("#cd", m).value, access }); m.remove(); if (c) refreshDocs(); else openColl(r.id); } catch (err) { toast(err.message, true); }
    }
  });
}

// ------------------------------------------------------------ încărcare
function pick(dir) {
  const i = document.createElement("input");
  i.type = "file"; i.multiple = true;
  if (dir) i.webkitdirectory = true;
  i.addEventListener("change", () => queue([...i.files].map((f) => [f, dir ? f.webkitRelativePath.split("/").slice(0, -1).join("/") : ""])));
  i.click();
}
function queue(files) {
  const c = collOf(D.cid);
  if (!c?.can_write) return toast("Nu poți adăuga documente aici.", true);
  if (!D.uploading) D.up = [];
  for (const [f, sub] of files) if (!/^(~\$|\.|Thumbs\.db$|desktop\.ini$)/i.test(f.name)) D.up.push({ f, cid: D.cid, folder: [D.folder, sub].filter(Boolean).join("/"), st: "wait", pct: 0 });
  runUploads();
}
async function runUploads() {
  if (D.uploading) return;
  D.uploading = true;
  for (let u; (u = D.up.find((x) => x.st === "wait"));) {
    u.st = "run"; paintUp();
    try { const r = await sendFile(u); u.st = "ok"; u.note = r.replaced ? "versiune nouă; cea veche e marcată" : ""; } catch (e) { u.st = "bad"; u.note = e.message; }
    paintUp();
    if (D.view === "docs" && D.cid === u.cid) refreshDocs();
  }
  D.uploading = false;
  const bad = D.up.filter((x) => x.st === "bad").length, ok = D.up.length - bad;
  if (!bad) { D.up = D.up.filter((x) => x.note); toast(ok === 1 ? "Document încărcat." : `${ok} documente încărcate.`); }
  paintUp();
}
function sendFile(u) {      // XMLHttpRequest, pentru că fetch nu arată cât s-a trimis
  return new Promise((res, rej) => {
    const x = new XMLHttpRequest();
    x.open("POST", "/api/docs/upload?" + new URLSearchParams({ cid: u.cid }));
    x.setRequestHeader("x-fisier", encodeURIComponent(u.f.name));               // numele nu stau în adresă, unde ajung în istorice și jurnale
    x.setRequestHeader("x-dosar", encodeURIComponent(u.folder || ""));
    x.setRequestHeader("x-hub-request", "1");
    x.setRequestHeader("Content-Type", "application/octet-stream");
    x.upload.addEventListener("progress", (e) => { u.pct = e.total ? Math.round(e.loaded / e.total * 100) : 0; paintUp(); });
    x.addEventListener("load", () => {
      if (x.status === 401) { location.href = "/login"; return; }
      let d = {}; try { d = JSON.parse(x.responseText); } catch { /* răspuns fără JSON */ }
      if (x.status === 200) res(d); else rej(new Error(d.detail || `Eroare ${x.status}`));
    });
    x.addEventListener("error", () => rej(new Error("Conexiunea s-a întrerupt.")));
    x.send(u.f);
  });
}
function upHtml() {
  if (!D.up.length) return "";
  const left = D.up.filter((u) => u.st === "wait").length, run = D.up.find((u) => u.st === "run"), notes = D.up.filter((u) => u.note && u.cid === D.cid);
  if (!run && !notes.length) return "";
  return `<div class="upbox">${run ? `<div>Se încarcă <b>${esc(run.f.name)}</b> <progress max="100" value="${run.pct}"></progress> ${run.pct}%${left ? ` · încă ${left}` : ""}</div>` : ""}
    ${notes.slice(0, 30).map((u) => `<div class="${u.st === "bad" ? "err" : "muted"}">${esc(u.note.includes(u.f.name) ? u.note : `${u.f.name}: ${u.note}`)}</div>`).join("")}${!run && notes.length ? `<button data-upclose>Închide lista</button>` : ""}</div>`;
}
function paintUp() { const b = $("#upbox"); if (b) b.innerHTML = upHtml(); }
$("#docs").addEventListener("click", (e) => { if (e.target.closest("[data-upclose]")) { D.up = D.up.filter((u) => u.cid !== D.cid); paintUp(); } });
window.addEventListener("beforeunload", (e) => { if (D.uploading) e.preventDefault(); });

const dv = $("#docsView");
dv.addEventListener("dragover", (e) => { e.preventDefault(); if (D.cid && !D.hits) dv.classList.add("over"); });
dv.addEventListener("dragleave", (e) => { if (!dv.contains(e.relatedTarget)) dv.classList.remove("over"); });
dv.addEventListener("drop", async (e) => {
  e.preventDefault(); dv.classList.remove("over");
  if (!D.cid || D.hits) return toast("Deschide întâi o colecție.", true);
  const out = [], roots = [...e.dataTransfer.items].map((i) => i.webkitGetAsEntry?.()).filter(Boolean);
  const walk = async (en, path) => {
    if (en.isFile) return out.push([await new Promise((r, j) => en.file(r, j)), path]);
    const rd = en.createReader();
    for (let part; (part = await new Promise((r, j) => rd.readEntries(r, j))).length;) for (const x of part) await walk(x, path ? path + "/" + en.name : en.name);
  };
  try { for (const r of roots) await walk(r, ""); } catch { toast("Unele fișiere nu au putut fi citite.", true); }
  if (out.length) queue(out);
});

// ------------------------------------------------------------ căutare
async function searchDocs() {
  const q = $("#dq").value.trim();
  if (!q) { if (D.hits) { D.hits = null; D.lastHtml = ""; refreshDocs(); } return; }
  $("#dqGo").disabled = true;
  try {
    D.hits = await post("/api/docs/search", { q, collections: D.cid ? [D.cid] : [] });
    renderHits(q);
  } catch (e) { toast(e.message, true); }
  $("#dqGo").disabled = false;
}
$("#dqGo").addEventListener("click", searchDocs);
$("#dq").addEventListener("keydown", (e) => { if (e.key === "Enter") searchDocs(); });

const plain = (s) => s.toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "");
function mark(text, q) {        // evidențiază cuvintele căutate, fără să țină cont de diacritice
  const words = [...new Set(plain(q).match(/[a-z0-9]{2,}/g) || [])].filter((w) => (w.length > 2 && w !== "art") || /\d/.test(w)).map((w) => w.slice(0, 7));
  return text.split(/([\p{L}\p{N}]+)/u).map((p) => { const w = plain(p); return words.some((x) => /^\d+$/.test(x) ? w === x : w.startsWith(x)) ? `<mark>${esc(p)}</mark>` : esc(p); }).join("");
}
const where = (h) => [h.label, h.page ? `pagina ${h.page}` : "", h.coll].filter(Boolean).map(esc).join(" · ");
function renderHits(q) {
  const h = D.hits.hits, c = D.cid && collOf(D.cid);
  $("#docs").innerHTML = `<div id="hits"><div class="dhead"><div><h2>${h.length ? `Rezultate pentru „${esc(q)}”` : `Nimic pentru „${esc(q)}”`}</h2><p class="muted">${c ? `în colecția ${esc(c.name)}` : "în toate colecțiile tale"}${D.hits.note ? " · " + esc(D.hits.note) : ""}</p></div><button data-act="closehits">Înapoi la documente</button></div>
    ${h.map((x, i) => `<button class="hit" data-hit="${i}"><b>${esc(x.name)}</b><small>${where(x)}</small><span>${mark(x.text.length > 420 ? x.text.slice(0, 420) + "…" : x.text, q)}</span></button>`).join("")}</div>`;
}

// ------------------------------------------------------------ surse în conversație
function showSource(s) {
  if (!s) return;
  const link = `/api/docs/document/${s.did}/file${s.page ? "#page=" + s.page : ""}`;
  const m = modal(s.name, `<p class="muted" style="margin-top:0">${where(s)}</p><pre class="doctext">${esc(s.text)}</pre>`,
    `<button data-x="no">Închide</button><a class="btn primary" href="${link}" target="_blank" rel="noopener">Deschide documentul${s.page ? ` la pagina ${s.page}` : ""}</a>`, "wide");
  m.addEventListener("click", (e) => { if (e.target.dataset.x === "no") m.remove(); });
}
function citeLinks(html, sources, mi) {       // [1] din răspuns devine buton spre fragment; nu atingem etichetele și codul
  if (!sources?.length) return html;
  let code = 0;
  return html.split(/(<[^>]+>)/).map((p) => {
    if (p.startsWith("<")) { if (/^<(pre|code)\b/.test(p)) code++; else if (/^<\/(pre|code)/.test(p)) code--; return p; }
    return code ? p : p.replace(/\[(\d{1,2}(?:\s*,\s*\d{1,2})*)\]/g, (all, ns) => {
      const l = ns.split(",").map((n) => +n);
      return l.every((n) => sources.some((s) => s.n === n)) ? l.map((n) => `<button class="cite" data-src="${mi}-${n}" title="${esc(sources.find((s) => s.n === n).name)}">${n}</button>`).join("") : all;
    });
  }).join("");
}
function sourcesHtml(m, mi) {
  if (!m.sources) return "";
  if (!m.sources.length) return `<div class="srcs"><small>Nu am găsit fragmente potrivite în documentele alese.</small></div>`;
  const used = new Set([...m.content.matchAll(/\[(\d{1,2}(?:\s*,\s*\d{1,2})*)\]/g)].flatMap((x) => x[1].split(",").map(Number)));
  const cited = m.sources.filter((s) => used.has(s.n)), rest = m.sources.filter((s) => !used.has(s.n));
  const chip = (s) => `<button data-src="${mi}-${s.n}"><b>${s.n}</b> ${esc(s.name)}${s.label ? `, ${esc(s.label)}` : ""}${s.page ? `, pag. ${s.page}` : ""}</button>`;
  return `<div class="srcs">${cited.length ? `<small>Surse citate</small>${cited.map(chip).join("")}` : m.content ? `<small class="warn">Răspunsul nu citează nicio sursă: verifică-l cu fragmentele de mai jos.</small>` : ""}
    ${rest.length ? `<details ${cited.length ? "" : "open"}><summary>${cited.length ? "Alte fragmente găsite" : "Fragmente găsite"} (${rest.length})</summary>${rest.map(chip).join("")}</details>` : ""}</div>`;
}

function updateSrcBtn() {
  const b = $("#srcBtn"), ids = (S.chat.collections || []).filter(collOf);
  S.chat.collections = ids;
  b.textContent = !ids.length ? "Fără documente" : ids.length === 1 ? `Din: ${collOf(ids[0]).name}` : `Din ${ids.length} colecții`;
  b.classList.toggle("on", !!ids.length);
  $("#input").placeholder = ids.length ? "Întreabă din documentele alese…" : "Scrie o întrebare despre topografie, cadastru, legislație…";
}
$("#srcBtn").addEventListener("click", async () => {
  await loadCollections();
  if (!D.colls.length) { toast("Nu ai încă nicio colecție. O creezi din „Documente”."); showView("docs"); return; }
  const m = modal("Răspunde din documente", `<p class="muted" style="margin-top:0">Asistentul caută în colecțiile bifate și arată din ce document și pagină vine răspunsul.</p>
    ${D.colls.map((c) => `<label class="pickc"><input type="checkbox" value="${c.id}" ${S.chat.collections.includes(c.id) ? "checked" : ""} ${c.ready ? "" : "disabled"}> <span><b>${esc(c.name)}</b><small>${c.ready ? nDocs(c.ready) : "niciun document pregătit"}${c.working ? ` · ${c.working} în lucru` : ""}</small></span></label>`).join("")}`,
    `<button data-x="none" style="margin-right:auto">Fără documente</button><button class="primary" data-x="ok">Folosește</button>`);
  m.addEventListener("click", (e) => {
    const x = e.target.dataset.x; if (!x) return;
    S.chat.collections = x === "none" ? [] : [...m.querySelectorAll("input:checked")].map((i) => i.value);
    m.remove(); updateSrcBtn(); $("#input").focus();
  });
});
