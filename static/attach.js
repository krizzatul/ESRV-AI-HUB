// eSurvey AI Hub — fișiere atașate în chat: poze, PDF, Word/text, planuri DWG/DXF, nori de puncte
const A = { items: [], timer: 0 };      // {key, name, size, st: "up"|"work"|"ok"|"bad", pct, id, kind, note, step, done, total, xhr}
const ACCEPT = ".jpg,.jpeg,.png,.webp,.bmp,.tif,.tiff,.pdf,.docx,.txt,.md,.csv,.rtf,.html,.htm,.dwg,.dxf,.e57,.las,.laz,.ply,.pts,.xyz";
const KIND = { imagine: "imagine", plan: "plan", nor: "nor de puncte", document: "document" };

function attachReady() {
  if (A.items.some((x) => x.st === "up" || x.st === "work")) { toast("Așteaptă să se citească fișierele atașate."); return false; }
  if (A.items.some((x) => x.st === "bad")) { toast("Scoate fișierele care nu au putut fi citite.", true); return false; }
  return true;
}
function takeAttachments() {
  const out = A.items.map((x) => ({ id: x.id, name: x.name, kind: x.kind, ...(x.plans?.length ? { plans: x.plans.length } : {}) }));
  A.items = [];
  paintAtts();
  return out;
}
function sentAttHtml(m) {
  return m.attachments?.length ? `<div class="sent">${m.attachments.map((a) => `<button data-att="${esc(a.id)}"><small>${esc(KIND[a.kind] || "fișier")}</small> ${esc(a.name)}</button>${planLinks(a.id, a.plans)}`).join("")}</div>` : "";
}
const planLinks = (id, n) => Array.from({ length: Math.min(n || 0, 6) }, (_, i) => `<a class="btn dxf" href="/api/attach/${esc(id)}/plan/${i}">Releveu DXF${n > 1 ? `, nivelul ${i + 1}` : ""}</a>`).join("");

function paintAtts() {
  const el = $("#atts");
  el.hidden = !A.items.length;
  el.innerHTML = A.items.map((x) => {
    const p = x.st === "up" ? x.pct : x.total ? Math.round((x.done / x.total) * 100) : null;
    const t = x.st === "up" ? `se încarcă ${x.pct}%` : x.st === "work" ? `${x.step || "la rând"}${p != null ? ` ${Math.min(p, 100)}%` : "…"}` : x.st === "bad" ? x.note.replace(`„${x.name}” `, "").replace(`„${x.name}”: `, "") : x.note || KIND[x.kind];
    return `<div class="att ${x.st}"><button class="nm" data-open="${x.key}" ${x.st === "ok" ? "" : "disabled"} title="${esc(x.name)}">${esc(x.name)}</button><span>${esc(t)}</span>${x.st === "ok" ? planLinks(x.id, x.plans?.length) : ""}${p != null && x.st !== "ok" ? `<progress max="100" value="${p}"></progress>` : ""}<button class="rm" data-rm="${x.key}" aria-label="Scoate ${esc(x.name)}">×</button></div>`;
  }).join("");
}

function attachFiles(files) {
  if (S.busy) return toast("Așteaptă să termine răspunsul.", true);
  for (const f of files) {
    if (A.items.length >= 10) { toast("Cel mult 10 fișiere odată.", true); break; }
    const x = { key: Math.random().toString(36).slice(2), name: f.name || "imagine.png", size: f.size, st: "up", pct: 0 };
    A.items.push(x);
    const h = (x.xhr = new XMLHttpRequest());       // arată cât s-a trimis; fetch nu poate
    h.open("POST", "/api/attach?" + new URLSearchParams({ name: x.name }));
    h.setRequestHeader("x-hub-request", "1");
    h.setRequestHeader("Content-Type", "application/octet-stream");
    h.upload.addEventListener("progress", (e) => { x.pct = e.total ? Math.floor((e.loaded / e.total) * 100) : 0; paintAtts(); });
    h.addEventListener("load", () => {
      if (h.status === 401) { location.href = "/login"; return; }
      let d = {}; try { d = JSON.parse(h.responseText); } catch { /* fără JSON */ }
      if (h.status === 200) Object.assign(x, { id: d.id, kind: d.kind, name: d.name, st: "work" });
      else Object.assign(x, { st: "bad", note: d.detail || `Eroare ${h.status}` });
      paintAtts(); pollAtts();
    });
    h.addEventListener("error", () => { x.st = "bad"; x.note = "conexiunea s-a întrerupt"; paintAtts(); });
    h.send(f);
  }
  paintAtts();
}

function pollAtts() {
  clearTimeout(A.timer);
  if (!A.items.some((x) => x.st === "work")) return;
  A.timer = setTimeout(async () => {
    for (const x of A.items.filter((y) => y.st === "work")) {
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
  const rm = e.target.closest("[data-rm]"), op = e.target.closest("[data-open]");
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

$("#attach").addEventListener("click", () => {
  const i = document.createElement("input");
  i.type = "file"; i.multiple = true; i.accept = ACCEPT;
  i.addEventListener("change", () => attachFiles([...i.files]));
  i.click();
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
