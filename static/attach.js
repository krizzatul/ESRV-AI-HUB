// eSurvey AI Hub — fișiere atașate în chat: poze, PDF, Word/text, planuri DWG/DXF, nori de puncte
const A = { items: [], timer: 0 };      // {key, name, size, st: "up"|"work"|"ok"|"bad", pct, id, kind, note, step, done, total, xhr}
const fisiere = (n) => (n === 1 ? "un fișier" : `${n} ${n % 100 >= 20 || (n % 100 === 0 && n) ? "de " : ""}fișiere`);
const KIND = { imagine: "imagine", plan: "plan", nor: "nor de puncte", document: "document" };

function attachReady() {
  if (A.items.some((x) => x.st === "up" || x.st === "work")) { toast("Așteaptă să se citească fișierele atașate."); return false; }
  if (A.items.some((x) => x.st === "bad")) { toast("Scoate fișierele care nu au putut fi citite.", true); return false; }
  return true;
}
function takeAttachments() {
  const out = A.items.map((x) => ({ id: x.id, name: x.name, kind: x.kind, ...(x.plans?.length ? { plans: x.plans.length } : {}) }));
  A.taken = A.items;
  A.items = [];
  paintAtts();
  return out;
}
function putAttachments(files) { if (files.length && !A.items.length) { A.items = A.taken; paintAtts(); } }      // trimiterea nu a reușit
function sentAttHtml(m) {
  const l = m.attachments || [], wrap = (h) => (l.length > 10 ? `<details class="sentmany"><summary>${fisiere(l.length)}</summary>${h}</details>` : h);
  return l.length ? wrap(`<div class="sent">${l.map((a) => `<button data-att="${esc(a.id)}"><small>${esc(KIND[a.kind] || "fișier")}</small> ${esc(a.name)}</button>${planLinks(a.id, a.plans)}`).join("")}</div>`) : "";
}
const planLinks = (id, n) => Array.from({ length: Math.min(n || 0, 6) }, (_, i) => `<a class="btn dxf" href="/api/attach/${esc(id)}/plan/${i}">Releveu DXF${n > 1 ? `, nivelul ${i + 1}` : ""}</a>`).join("");

function paintAtts() {
  const el = $("#atts");
  el.hidden = !A.items.length;
  const many = A.items.length > 10, of = (...s) => A.items.filter((x) => s.includes(x.st)).length, bad = of("bad"), wait = of("up", "work");
  const at = el.querySelector(".attl")?.scrollTop || 0;
  const bar = many ? `<div class="attbar"><b>${fisiere(A.items.length)}</b><span>${of("ok")} citite${wait ? ` · ${wait} în lucru` : ""}${bad ? ` · ${bad} cu probleme` : ""}</span>${wait ? `<progress max="${A.items.length}" value="${of("ok", "bad")}"></progress>` : ""}
    <button data-all="show">${A.open ? "Ascunde lista" : "Arată lista"}</button>${bad ? '<button data-all="bad">Scoate-le pe cele cu probleme</button>' : ""}<button data-all="all">Scoate tot</button></div>` : "";
  const shown = many && !A.open ? A.items.filter((x) => x.st === "bad").slice(0, 5) : A.items;
  el.innerHTML = bar + `<div class="attl">` + shown.map((x) => {
    const p = x.st === "up" ? x.pct : x.total ? Math.round((x.done / x.total) * 100) : null;
    const t = x.st === "up" ? (x.pct === 100 && /\.(zip|rar)$/i.test(x.name) ? "se desface…" : `se încarcă ${x.pct}%`) : x.st === "work" ? `${x.step || "la rând"}${p != null ? ` ${Math.min(p, 100)}%` : "…"}` : x.st === "bad" ? x.note.replace(`„${x.name}” `, "").replace(`„${x.name}”: `, "") : x.note || KIND[x.kind];
    return `<div class="att ${x.st}"><button class="nm" data-open="${x.key}" ${x.st === "ok" ? "" : "disabled"} title="${esc(x.name)}">${esc(x.name)}</button><span>${esc(t)}</span>${x.st === "ok" ? planLinks(x.id, x.plans?.length) : ""}${p != null && x.st !== "ok" ? `<progress max="100" value="${p}"></progress>` : ""}<button class="rm" data-rm="${x.key}" aria-label="Scoate ${esc(x.name)}">×</button></div>`;
  }).join("") + "</div>";
  el.querySelector(".attl").scrollTop = at;
}

function attachFiles(files) {
  if (S.busy) return toast("Așteaptă să termine răspunsul.", true);
  for (const f of files) {
    const zip = /\.(zip|rar)$/i.test(f.name || "");
    const x = { key: Math.random().toString(36).slice(2), name: f.name || "imagine.png", size: f.size, st: "up", pct: 0 };
    A.items.push(x);
    const h = (x.xhr = new XMLHttpRequest());       // arată cât s-a trimis; fetch nu poate
    h.open("POST", `/api/attach${zip ? "/arhiva" : ""}`);
    h.setRequestHeader("x-fisier", encodeURIComponent(x.name));
    h.setRequestHeader("x-hub-request", "1");
    h.setRequestHeader("Content-Type", "application/octet-stream");
    h.upload.addEventListener("progress", (e) => { x.pct = e.total ? Math.floor((e.loaded / e.total) * 100) : 0; paintAtts(); });
    h.addEventListener("load", () => {
      if (h.status === 401) { location.href = "/login"; return; }
      let d = {}; try { d = JSON.parse(h.responseText); } catch { /* fără JSON */ }
      if (h.status === 200 && zip) return openArchive(x, d);
      if (h.status === 200) Object.assign(x, { id: d.id, kind: d.kind, name: d.name, st: "work" });
      else Object.assign(x, { st: "bad", note: d.detail || `Eroare ${h.status}` });
      paintAtts(); pollAtts();
    });
    h.addEventListener("error", () => { x.st = "bad"; x.note = "conexiunea s-a întrerupt"; paintAtts(); });
    h.send(f);
  }
  paintAtts();
}

// Arhiva desfăcută: cu puține fișiere se atașează direct; altfel alegi ce să citească modelul, oricâte.
async function openArchive(x, d) {
  const still = () => A.items.includes(x);
  const drop = () => api(`/api/attach/arhiva/${d.id}`, { method: "DELETE" }).catch(() => {});
  if (!still()) return drop();
  const good = d.files.map((f, i) => i).filter((i) => !d.files[i].why), skipped = d.files.length - good.length;
  const take = async (pick) => {
    const r = await post(`/api/attach/arhiva/${d.id}`, { pick });
    if (!still()) { r.files.forEach((f) => f.id && api("/api/attach/" + f.id, { method: "DELETE" }).catch(() => {})); return; }
    A.items.splice(A.items.indexOf(x), 1, ...r.files.map((f) => ({ key: Math.random().toString(36).slice(2), name: f.name, id: f.id, kind: f.kind, st: f.id ? "work" : "bad", note: f.error, pct: 100 })));
    paintAtts(); pollAtts();
  };
  if (good.length <= 10) {
    try { await take(good); if (skipped) toast(`${skipped === 1 ? "Un fișier din arhivă a fost sărit" : `${skipped} fișiere din arhivă au fost sărite`}: tip neacceptat sau fișier gol.`); }
    catch (e) { x.st = "bad"; x.note = e.message; paintAtts(); }
    return;
  }
  let dir = null;
  const rows = d.files.map((f, i) => {
    const cut = f.path.lastIndexOf("/"), folder = f.path.slice(0, Math.max(cut, 0)), on = f.pick;
    const head = folder !== dir ? `<h4>${esc((dir = folder) || "În arhivă")}</h4>` : "";
    return `${head}<label class="${f.why ? "off" : ""}"><input type="checkbox" data-n="${i}" ${on ? "checked" : ""} ${f.why ? "disabled" : ""}><span>${esc(f.path.slice(cut + 1))}</span><small>${esc(f.why || fmtSize(f.size))}</small></label>`;
  }).join("");
  const m = modal(`Alege din „${d.name}”`, `<p class="muted" style="margin-top:0">Poți alege oricâte. Dacă nu încap toate, modelul primește părțile potrivite cu întrebarea. Pozele se citesc mai greu, câteva secunde sau zeci de secunde fiecare.</p>
    <div class="archall"><button data-pick="all">Bifează tot</button><button data-pick="docs">Fără poze</button><button data-pick="none">Debifează tot</button></div><div class="arch">${rows}</div>`,
    `<span class="muted" id="arN" role="status" style="margin-right:auto"></span><button data-x="no">Anulează</button><button class="primary" data-x="ok">Atașează</button>`, "", true);
  const picked = () => [...m.querySelectorAll("[data-n]:checked")].map((c) => +c.dataset.n);
  const count = () => {
    const n = picked().length;
    $("#arN", m).textContent = `${n} din ${fisiere(good.length)}`;
    $("[data-x=ok]", m).disabled = !n;
  };
  const cancel = () => { m.remove(); drop(); A.items = A.items.filter((y) => y !== x); paintAtts(); };
  count();
  m.addEventListener("change", count);
  m.addEventListener("keydown", (e) => { if (e.key === "Escape") cancel(); });
  m.addEventListener("click", async (e) => {
    const all = e.target.dataset.pick;
    if (all) {
      m.querySelectorAll("[data-n]").forEach((c) => { if (!c.disabled) c.checked = all === "all" || (all === "docs" && !/\.(jpe?g|png|webp|bmp|tiff?)$/i.test(d.files[+c.dataset.n].path)); });
      count();
    }
    if (e.target.dataset.x === "no") cancel();
    if (e.target.dataset.x === "ok") {
      e.target.disabled = true;
      try { await take(picked()); m.remove(); input.focus(); } catch (err) { toast(err.message, true); e.target.disabled = false; }
    }
  });
  $("[data-x=ok]", m).focus();
}

function pollAtts() {
  clearTimeout(A.timer);
  if (!A.items.some((x) => x.st === "work")) return;
  A.timer = setTimeout(async () => {
    const work = A.items.filter((y) => y.st === "work");
    for (const x of [...work.filter((y) => y.kind !== "nor").slice(0, 12), ...work.filter((y) => y.kind === "nor")]) {      // se citesc pe rând, deci ajung primele
      try {
        const d = await api("/api/attach/" + x.id);
        Object.assign(x, { note: d.note, plans: d.plans, step: d.step, done: d.done, total: d.total });
        if (d.status === "gata") x.st = "ok";
        if (d.status === "eroare") x.st = "bad";
      } catch (e) { x.st = "bad"; x.note = e.message; }
    }
    paintAtts(); pollAtts();
  }, 800);
}

$("#atts").addEventListener("click", (e) => {
  const rm = e.target.closest("[data-rm]"), op = e.target.closest("[data-open]"), all = e.target.dataset.all;
  if (all === "show") { A.open = !A.open; paintAtts(); }
  if (all === "bad" || all === "all") {
    const out = A.items.filter((y) => all === "all" || y.st === "bad");
    A.items = A.items.filter((y) => !out.includes(y));
    if (!A.items.length) A.open = false;
    paintAtts();
    out.forEach((y) => y.xhr?.abort());
    (async () => { for (const y of out) if (y.id) await api("/api/attach/" + y.id, { method: "DELETE" }).catch(() => {}); })();
  }
  if (rm) {
    const x = A.items.find((y) => y.key === rm.dataset.rm);
    A.items = A.items.filter((y) => y !== x);
    x.xhr?.abort();
    if (x.id) api("/api/attach/" + x.id, { method: "DELETE" }).catch(() => {});
    paintAtts();
  }
  if (op) showAttachment(A.items.find((y) => y.key === op.dataset.open).id);
});
$("#inner").addEventListener("click", (e) => { const a = e.target.closest("[data-att]"); if (a) showAttachment(a.dataset.att); });

// ce a primit modelul din fișier: imaginile și datele citite
async function showAttachment(id) {
  let d; try { d = await api(`/api/attach/${id}?full=1`); } catch (e) { return toast(e.message, true); }
  const m = modal(d.name, `<p class="muted" style="margin-top:0">${esc(KIND[d.kind])} · ${fmtSize(d.size)}${d.note ? " · " + esc(d.note) : ""}. Asta a citit programul din fișier și asta primește modelul.</p>
    ${(d.images || []).map((t, i) => `<figure><a href="/api/attach/${id}/image/${i}" target="_blank" rel="noopener"><img src="/api/attach/${id}/image/${i}" alt="${esc(t)}"></a><figcaption>${esc(t)}</figcaption></figure>`).join("")}
    ${d.text ? `<pre class="doctext">${esc(d.text)}</pre>` : ""}`,
    `<button data-x="no">Închide</button>${planLinks(id, d.plans?.length)}${d.original ? `<a class="btn" href="/api/attach/${id}/file">Descarcă originalul</a>` : ""}`, "wide");
  m.addEventListener("click", (e) => { if (e.target.dataset.x === "no") m.remove(); });
}

// meniul butonului ＋: câte un rând pentru fiecare fel de fișier; fereastra de alegere arată doar tipurile lui
const svg = (body) => `<svg viewBox="0 0 24 24" fill="none" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${body}</svg>`;
const ATT_TYPES = [
  { t: "Poze", d: "JPG, PNG, TIF, WEBP", ext: ".jpg,.jpeg,.png,.webp,.bmp,.tif,.tiff",
    i: svg('<rect x="3" y="4.5" width="18" height="15" rx="2.5" fill="#dcedff" stroke="#2f7fd6"/><circle cx="8.3" cy="9.3" r="1.7" fill="#f5b52e" stroke="none"/><path d="M3.6 17.6 9 12.4l3.4 3.2 3.4-3.9 4.8 5" stroke="#2f7fd6"/>') },
  { t: "PDF", d: "Extrase CF, acte, planuri scanate", ext: ".pdf",
    i: svg('<path d="M6 2.8h8.2L19 7.6v13.6H6z" fill="#ffe4e1" stroke="#d03a2f"/><path d="M14 2.8v5h5" stroke="#d03a2f"/><path d="M8.8 12.2h7.4M8.8 15h7.4M8.8 17.8h4.4" stroke="#d03a2f" stroke-width="1.4"/>') },
  { t: "Plan DXF / DWG", d: "Straturi, suprafețe, coordonate", ext: ".dxf,.dwg",
    i: svg('<path d="M4 18.8 6.2 6.2 14 4l6 6.8-3.6 8z" fill="#e2f6ec" stroke="#1c8f5f"/><path d="M6.2 6.2 16.4 18.8M4 18.8 14 4" stroke="#1c8f5f" stroke-width="1" stroke-dasharray="1.6 2"/><g fill="#fff" stroke="#1c8f5f" stroke-width="1.4"><circle cx="4" cy="18.8" r="1.6"/><circle cx="6.2" cy="6.2" r="1.6"/><circle cx="14" cy="4" r="1.6"/><circle cx="20" cy="10.8" r="1.6"/><circle cx="16.4" cy="18.8" r="1.6"/></g>') },
  { t: "Nor de puncte", d: "E57, LAS, LAZ, PLY, PTS, XYZ · măsurători și releveu DXF", ext: ".e57,.las,.laz,.ply,.pts,.xyz",
    i: svg(`<g stroke="none">${[[4, 11], [6.2, 9.3], [8, 7.7], [10, 6], [12, 4.4], [14, 6], [16, 7.7], [17.8, 9.3], [20, 11]].map(([x, y]) => `<circle cx="${x}" cy="${y}" r="1.15" fill="#7a4fd0"/>`).join("")}${[13.4, 16, 18.6].flatMap((y) => [[5.8, y], [18.2, y]]).map(([x, y]) => `<circle cx="${x}" cy="${y}" r="1.15" fill="#9a78e0"/>`).join("")}${[5.8, 8.3, 15.7, 18.2].map((x) => `<circle cx="${x}" cy="20.6" r="1.15" fill="#b89df0"/>`).join("")}${[[10.2, 14], [13.8, 14], [12, 13.6], [10.2, 17], [13.8, 17], [10.2, 20.6], [13.8, 20.6]].map(([x, y]) => `<circle cx="${x}" cy="${y}" r=".95" fill="#2aa7b8"/>`).join("")}</g>`) },
  { t: "Word și text", d: "DOCX, TXT, CSV, RTF, HTML", ext: ".docx,.txt,.md,.csv,.rtf,.html,.htm",
    i: svg('<path d="M6 2.8h8.2L19 7.6v13.6H6z" fill="#e8edf5" stroke="#4a6289"/><path d="M14 2.8v5h5" stroke="#4a6289"/><path d="M8.6 12l1.4 5.6 2.2-4.6 2.2 4.6 1.6-5.6" stroke="#4a6289" stroke-width="1.5"/>') },
  { t: "CP și măsurători", d: "CPXML, RW5, CRD · suprafețe, puncte, precizii", ext: ".cpxml,.rw5,.crd",
    i: svg('<circle cx="12" cy="7" r="3.4" fill="#fde3df" stroke="#c03a2b"/><path d="M12 3.6v6.8M8.6 7h6.8" stroke="#c03a2b" stroke-width="1.3"/><path d="M12 10.6v3M12 13.2 6.4 21M12 13.2 17.6 21M12 13.2V21" stroke="#5a6675"/>') },
  { t: "Arhivă", d: "ZIP, RAR · alegi ce fișiere se citesc", ext: ".zip,.rar",
    i: svg('<path d="M3 7.2V5.6c0-.9.7-1.6 1.6-1.6h4.6l2 2.4h8.2c.9 0 1.6.7 1.6 1.6v10.4c0 .9-.7 1.6-1.6 1.6H4.6c-.9 0-1.6-.7-1.6-1.6z" fill="#fff0c9" stroke="#b9801a"/><path d="M15 6.6v2M15 10.2v1.6M15 13.4v1.4" stroke="#b9801a" stroke-width="2"/><rect x="13.4" y="15.4" width="3.2" height="3" rx=".8" fill="#fff" stroke="#b9801a" stroke-width="1.3"/>') },
];
const attBtn = $("#attach"), attMenu = $("#attMenu");
attMenu.innerHTML = ATT_TYPES.map((x, i) => `<button type="button" role="menuitem" tabindex="-1" data-i="${i}">${x.i}<span><b>${x.t}</b> <small>${x.d}</small></span></button>`).join("")
  + `<button type="button" role="menuitem" tabindex="-1" data-tpl="all" class="sep">${svg('<path d="M4 5.5h16v10.5H11l-4.2 3.6V16H4z" fill="#fff3d6" stroke="#c98a12"/><path d="M8 9.2h8M8 12.3h5" stroke="#c98a12"/>')}<span><b>Șabloane de întrebări</b> <small>Întrebări gata scrise, de completat</small></span></button>`
  + '<div class="foot">Poți și să tragi fișierele peste conversație sau să lipești o captură cu Ctrl+V.</div>';
function attToggle(open, focus) {
  attMenu.hidden = !open;
  attBtn.setAttribute("aria-expanded", String(open));
  if (open && focus) attMenu.querySelector("button").focus();
}
attBtn.addEventListener("click", (e) => attToggle(attMenu.hidden, e.detail === 0));      // detail 0 = apăsat din tastatură
attMenu.addEventListener("click", (e) => {
  const b = e.target.closest("[data-i]");
  if (!b) return;
  attToggle(false);
  const i = document.createElement("input");
  i.type = "file"; i.multiple = true; i.accept = ATT_TYPES[b.dataset.i].ext;
  i.addEventListener("change", () => { attachFiles([...i.files]); input.focus(); });
  i.click();
});
document.addEventListener("click", (e) => { if (!attMenu.hidden && !attMenu.contains(e.target) && e.target !== attBtn) attToggle(false); });
attMenu.parentElement.addEventListener("keydown", (e) => {
  if (attMenu.hidden) return;
  const all = [...attMenu.querySelectorAll("button")], at = all.indexOf(document.activeElement);
  if (e.key === "Escape") { attToggle(false); attBtn.focus(); }
  else if (e.key === "Tab") attToggle(false);
  else if (e.key === "ArrowDown") { e.preventDefault(); all[(at + 1) % all.length].focus(); }
  else if (e.key === "ArrowUp") { e.preventDefault(); all[(at - 1 + all.length) % all.length].focus(); }
});
input.addEventListener("paste", (e) => {
  const f = [...(e.clipboardData?.files || [])];
  if (f.length) { e.preventDefault(); attachFiles(f.map((x) => (x.name && x.name !== "image.png" ? x : new File([x], `captura ${new Date().toLocaleTimeString("ro-RO").replace(/:/g, "-")}.png`, { type: x.type })))); }
});
const cv = $("#chatView");
cv.addEventListener("dragover", (e) => { if ([...e.dataTransfer.types].includes("Files")) { e.preventDefault(); cv.classList.add("over"); } });
cv.addEventListener("dragleave", (e) => { if (!cv.contains(e.relatedTarget)) cv.classList.remove("over"); });
cv.addEventListener("drop", (e) => { if (!e.dataTransfer.files.length) return; e.preventDefault(); cv.classList.remove("over"); attachFiles([...e.dataTransfer.files]); });
window.addEventListener("beforeunload", (e) => { if (A.items.some((x) => x.st === "up")) e.preventDefault(); });
