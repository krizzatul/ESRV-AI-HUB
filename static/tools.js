// eSurvey AI Hub — calcule topografice și șabloane de întrebări
// Folosește funcțiile din app.js și docs.js, încărcate înaintea acestui fișier.
const C = { r: null };
const num = (v, d = 2) => v === null || v === undefined ? "–" : v.toLocaleString("ro-RO", { minimumFractionDigits: d, maximumFractionDigits: d, useGrouping: "always" });

// ------------------------------------------------------------ calcule
async function calcRun() {
  const text = $("#calcIn").value;
  if (!text.trim()) return $("#calcIn").focus();
  $("#calcGo").disabled = true;
  try { C.r = await post("/api/calc", { text }); C.text = text; calcShow(); } catch (e) { C.r = null; $("#calcOut").innerHTML = `<div class="notice">${esc(e.message)}</div>`; }
  $("#calcGo").disabled = false;
}
function calcShow() {
  const r = C.r, geo = r.system !== "local", closed = r.points.length > 2;
  const map = geo && r.points.length ? r.points.reduce((a, p) => [a[0] + p.lat / r.points.length, a[1] + p.lon / r.points.length], [0, 0]) : null;
  $("#calcOut").innerHTML = `
    <div class="big">${r.area !== null ? `<div><small>Suprafața</small><b>${num(r.area)} m²</b><small>${num(r.area / 10000, 4)} ha</small></div>` : ""}
      ${closed || r.points.length === 2 ? `<div><small>${closed ? "Perimetrul" : "Distanța"}</small><b>${num(r.length, 3)} m</b><small>${r.points.length} puncte · ${{ stereo70: "Stereo 70", geo: "din coordonate geografice", local: "coordonate locale" }[r.system]}</small></div>` : ""}</div>
    ${r.notes.map((n) => `<div class="notice">${esc(n)}</div>`).join("")}
    <div class="acts"><button data-c="csv">Descarcă pentru Excel</button><button data-c="dxf">Descarcă DXF</button><button data-c="copy">Copiază rezultatul</button>${map ? `<a class="btn" target="_blank" rel="noopener noreferrer" href="https://www.google.com/maps?q=${map[0].toFixed(6)},${map[1].toFixed(6)}">Vezi pe Google Maps ↗</a>` : ""}</div>
    ${r.sides.length ? `<h3>Laturi</h3><div class="scroll"><table class="list num"><thead><tr><th>Latura</th><th>Distanța (m)</th><th>Orientarea (gon)</th></tr></thead><tbody>${r.sides.map((s) => `<tr><td>${esc(s.a)} – ${esc(s.b)}</td><td>${num(s.d, 3)}</td><td>${num(s.t, 4)}</td></tr>`).join("")}</tbody></table></div>` : ""}
    <h3>Puncte</h3><div class="scroll"><table class="list num"><thead><tr><th>Punct</th><th>X (nord)</th><th>Y (est)</th>${r.points.some((p) => p.z !== null) ? "<th>Z</th>" : ""}${geo ? "<th>Latitudine</th><th>Longitudine</th>" : ""}</tr></thead><tbody>
      ${r.points.map((p) => `<tr><td>${esc(p.n)}</td><td>${num(p.x, 3)}</td><td>${num(p.y, 3)}</td>${r.points.some((q) => q.z !== null) ? `<td>${num(p.z, 3)}</td>` : ""}${geo ? `<td>${p.lat.toFixed(6)}</td><td>${p.lon.toFixed(6)}</td>` : ""}</tr>`).join("")}</tbody></table></div>`;
}
function saveBlob(blob, name) {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob); a.download = name; a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 10000);
}
$("#calcOut").addEventListener("click", async (e) => {
  const x = e.target.dataset.c, r = C.r;
  if (!x || !r) return;
  const n = (v, d = 3) => v === null || v === undefined ? "" : v.toFixed(d).replace(".", ",");
  const safe = (t) => /^[=+\-@]/.test(t) ? "'" + t : t.replace(/[;"\n]/g, " ");        // un nume de punct nu trebuie să ajungă formulă în Excel
  if (x === "csv") {
    const rows = [["Punct", "X (nord)", "Y (est)", "Z", "Latitudine", "Longitudine"], ...r.points.map((p) => [safe(p.n), n(p.x), n(p.y), n(p.z), n(p.lat, 7), n(p.lon, 7)]), [],
      ["Latura", "Distanta (m)", "Orientarea (gon)"], ...r.sides.map((s) => [safe(`${s.a} - ${s.b}`), n(s.d), n(s.t, 4)]), [], ...(r.area !== null ? [["Suprafata (m2)", n(r.area, 2)]] : []), [r.points.length > 2 ? "Perimetru (m)" : "Distanta (m)", n(r.length)]];
    saveBlob(new Blob(["\ufeff" + rows.map((l) => l.join(";")).join("\r\n")], { type: "text/csv" }), "calcul coordonate.csv");
  }
  if (x === "copy") copy([r.area !== null ? `Suprafața: ${num(r.area)} m²` : "", `${r.points.length > 2 ? "Perimetrul" : "Distanța"}: ${num(r.length, 3)} m`, ...r.sides.map((s) => `${s.a}-${s.b}\t${num(s.d, 3)}\t${num(s.t, 4)}`)].filter(Boolean).join("\n"));
  if (x === "dxf") {
    const a = await fetch("/api/calc/dxf", { method: "POST", headers: { "Content-Type": "application/json", "x-hub-request": "1" }, body: JSON.stringify({ text: C.text }) });
    if (!a.ok) return toast((await a.json().catch(() => ({}))).detail || "DXF-ul nu a putut fi făcut.", true);
    saveBlob(await a.blob(), "contur.dxf");
  }
});
$("#calcGo").addEventListener("click", calcRun);
$("#calcIn").addEventListener("keydown", (e) => { if (e.key === "Enter" && e.ctrlKey) calcRun(); });
$("#calcFile").addEventListener("change", async (e) => {
  const f = e.target.files[0]; e.target.value = "";
  if (!f) return;
  if (f.size > 400000) return toast("Fișierul e prea mare pentru o listă de coordonate.", true);
  $("#calcIn").value = await f.text(); calcRun();
});
$("#calcPick").addEventListener("click", () => $("#calcFile").click());

// ------------------------------------------------------------ șabloane
S.tpl = [];
async function loadTemplates() { try { S.tpl = await api("/api/templates"); } catch { S.tpl = []; } }
function useTemplate(t) {
  showView("chat");
  input.value = t.text;
  autosize();
  input.focus();
  const m = /\[[^\]]+\]/.exec(t.text);                 // primul loc de completat e gata selectat
  if (m) input.setSelectionRange(m.index, m.index + m[0].length); else input.setSelectionRange(t.text.length, t.text.length);
}
input.addEventListener("keydown", (e) => {              // Tab trece la următorul loc de completat
  if (e.key !== "Tab" || e.shiftKey) return;
  const from = input.selectionEnd, m = /\[[^\]]+\]/.exec(input.value.slice(from)) || /\[[^\]]+\]/.exec(input.value);
  if (!m) return;
  e.preventDefault();
  const at = input.value.indexOf(m[0], input.value.slice(from).includes(m[0]) ? from : 0);
  input.setSelectionRange(at, at + m[0].length);
});
function tplModal() {
  const rows = S.tpl.map((t) => `<div class="tpl"><button data-use="${t.id}"><b>${esc(t.title)}</b><small>${esc(t.text.length > 130 ? t.text.slice(0, 130) + "…" : t.text)}</small></button><span class="pill">${t.shared ? "comun" : "al meu"}</span>${t.can_edit ? `<button data-edit="${t.id}">Modifică</button>` : ""}</div>`).join("");
  const m = modal("Șabloane de întrebări", rows || `<p class="muted">Nu e niciun șablon.</p>`, `<button data-x="new" style="margin-right:auto">Șablon nou</button><button data-x="no">Închide</button>`, "wide");
  m.addEventListener("click", (e) => {
    const u = e.target.closest("[data-use]"), ed = e.target.closest("[data-edit]"), x = e.target.dataset.x;
    if (!u && !ed && !x) return;
    m.remove();
    if (u) useTemplate(S.tpl.find((t) => t.id === u.dataset.use));
    if (ed) tplEdit(S.tpl.find((t) => t.id === ed.dataset.edit));
    if (x === "new") tplEdit(null);
  });
}
function tplEdit(t) {
  const admin = S.me.role === "admin";
  const m = modal(t ? "Modifică șablonul" : "Șablon nou", `<div class="form-row"><label for="tt">Titlu</label><input id="tt" maxlength="80" value="${esc(t?.title || "")}"></div>
    <div class="form-row"><label for="tx">Textul întrebării</label><textarea id="tx" rows="8">${esc(t?.text || (t ? "" : input.value))}</textarea></div>
    <p class="muted" style="margin:0 0 8px">Pune între [paranteze drepte] ce se completează de fiecare dată, de exemplu [număr cadastral]. Tab trece de la unul la altul.</p>
    ${admin ? `<label><input type="checkbox" id="ts" ${!t || t.shared ? "checked" : ""}> Comun, pentru toți colegii</label>` : ""}`,
    `${t ? '<button data-x="del" class="danger" style="margin-right:auto">Șterge</button>' : ""}<button data-x="no">Anulează</button><button data-x="ok" class="primary">Salvează</button>`);
  $("#tt", m).focus();
  m.addEventListener("click", async (e) => {
    const x = e.target.dataset.x; if (!x) return;
    try {
      if (x === "ok") await post("/api/templates", { id: t?.id, title: $("#tt", m).value, text: $("#tx", m).value, shared: admin && $("#ts", m).checked });
      if (x === "del") { if (!(await askYes(`Ștergi șablonul <b>${esc(t.title)}</b>?`, "Șterge"))) return; await api("/api/templates/" + t.id, { method: "DELETE" }); }
    } catch (err) { return toast(err.message, true); }
    m.remove();
    if (x !== "no") { await loadTemplates(); if (!S.chat.messages.length) renderChat(); }
    tplModal();
  });
}
document.addEventListener("click", (e) => {
  const t = e.target.closest("[data-tpl]");
  if (!t) return;
  attToggle(false);
  if (t.dataset.tpl === "all") tplModal(); else useTemplate(S.tpl.find((x) => x.id === t.dataset.tpl));
});
