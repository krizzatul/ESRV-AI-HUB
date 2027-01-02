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

// ------------------------------------------------------------ unelte: file
// tipurile de documentații din Regulamentul aprobat prin Ordinul ANCPI 600/2023, art. 18 (lit. l–o din Ordinul 293/2026): [litera, numele scurt, unealta]
const CAD = [
  ["Teren și construcții", [["a", "Prima înregistrare"], ["b", "Actualizare informații cadastrale", "act"], ["e", "Dezlipire / alipire teren"]]],
  ["Apartamente (UI)", [["f", "Prima înregistrare UI"], ["g", "Apartamentare"], ["h", "Subapartamentare / alipire UI"], ["i", "Reapartamentare"]]],
  ["Construcții viitoare", [["l", "Construcție bun viitor"], ["m", "Preapartamentare condominiu"], ["n", "Condominiu finalizat și apartamentare"], ["o", "Locuință individuală finalizată"]]],
  ["Cazuri speciale", [["c", "Amplasament pe alt UAT"], ["d", "Atribuire număr cadastral"], ["j", "Reconstituirea cărții funciare"], ["k", "Plan cadastral (Decret-lege 115/1938)"]]],
];
const cadBtn = $("#cadBtn"), cadMenu = $("#cadMenu");
cadMenu.innerHTML = CAD.map(([group, l]) => `<div role="group" aria-label="${group}"><b>${group}</b>${l.map(([x, name, tool]) => `<button ${tool ? `data-tool="${tool}"` : "disabled"} title="Ordinul 600/2023, art. 18 lit. ${x})"><span>${name}</span>${tool ? "" : "<small>în pregătire</small>"}</button>`).join("")}</div>`).join("");
function cadToggle(open) { cadMenu.hidden = !open; cadBtn.setAttribute("aria-expanded", String(open)); }
cadBtn.addEventListener("click", (e) => { cadToggle(cadMenu.hidden); if (!cadMenu.hidden && e.detail === 0) cadMenu.querySelector("[data-tool]").focus(); });      // detail 0 = apăsat din tastatură
document.addEventListener("click", (e) => { if (!cadMenu.hidden && !cadBtn.parentElement.contains(e.target)) cadToggle(false); });
cadBtn.parentElement.addEventListener("keydown", (e) => { if (e.key === "Escape" && !cadMenu.hidden) { cadToggle(false); cadBtn.focus(); } });
$("#calcView .tabs2").addEventListener("click", (e) => {
  const t = e.target.closest("[data-tool]")?.dataset.tool; if (!t) return;
  cadToggle(false);
  document.querySelectorAll("[data-tool]").forEach((b) => b.classList.toggle("on", b.dataset.tool === t));
  cadBtn.classList.toggle("on", t === "act");
  $("#toolCalc").hidden = t !== "calc"; $("#toolCf").hidden = t !== "cf"; $("#toolAct").hidden = t !== "act";
});

// ------------------------------------------------------------ extrase de carte funciară
const F = { items: [], busy: 0 };
async function cfRead(files) {
  const l = [...files].filter((f) => /\.pdf$/i.test(f.name));
  if (l.length < files.length) toast("Se citesc doar fișiere PDF.", true);
  F.busy += l.length; cfShow();
  for (const f of l) {
    try {
      if (f.size > 15 * 1048576) throw new Error("fișierul e prea mare pentru un extras");
      const r = await fetch("/api/cf", { method: "POST", headers: { "Content-Type": "application/pdf", "x-hub-request": "1" }, body: f });
      if (r.status === 401) { location.href = "/login"; return; }
      const d = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(d.detail || `Eroare ${r.status}`);
      F.items = F.items.filter((x) => x.cf !== d.cf || x.cerere !== d.cerere);        // același extras încărcat din nou îl înlocuiește
      F.items.unshift({ ...d, file: f.name });
    } catch (e) { toast(`${f.name}: ${e.message}`, true); }
    F.busy--; cfShow();
  }
}
const kindRo = { folosinta: "folosință", ipoteca: "ipotecă", "ipoteca legala": "ipotecă legală", interdictie: "interdicție", abitatie: "abitație", "urmarire silita": "urmărire silită", somatie: "somație" };
const mp = (v) => v === null || v === undefined ? "–" : v.toLocaleString("ro-RO", { maximumFractionDigits: 2, useGrouping: "always" });
const cutCls = (x) => (x.radiat ? "cut" : "");               // text barat în extras
function cfEntries(l) {
  return `<div class="scroll"><table class="list"><thead><tr><th>Poziție</th><th>Fel</th><th>Persoane</th><th>Cotă</th><th>Înscriere și act</th></tr></thead><tbody>${l.map((e) => `<tr class="${cutCls(e)}"><td>${esc(e.nr)}</td><td>${esc(kindRo[e.tip] || e.tip)}${e.valoare ? `<br><b>${esc(e.valoare)}</b>` : ""}</td>
    <td>${e.persoane.map((p) => `${esc(p.nume)}${p.cota ? ` <b>${esc(p.cota)}</b>` : ""}${p.detalii ? ` <small>${esc(p.detalii)}</small>` : ""}`).join("<br>") || "–"}</td><td>${esc(e.cota)}</td>
    <td>${esc(e.text)}${e.act || e.observatii ? `<details><summary>Act și observații</summary>${e.inreg ? `<div>Încheiere ${esc(e.inreg)}</div>` : ""}<div>${esc(e.act)}</div>${e.observatii ? `<div>${esc(e.observatii)}</div>` : ""}</details>` : ""}</td></tr>`).join("")}</tbody></table></div>`;
}
function cfShow() {
  const card = (d, i) => {
    const im = d.imobil[0], own = d.proprietari.filter((e) => e.tip === "proprietate" && !e.teren_apartament && !e.radiat), other = d.proprietari.filter((e) => !own.includes(e));
    return `<article class="cfc"><div class="dhead"><div><h2>CF ${esc(d.cf)} ${esc(d.uat)}</h2><p class="muted">${esc(d.fel)} ${esc(d.zona)} · ${esc(d.adresa)}</p></div><div class="acts"><button data-cf="copy" data-i="${i}">Copiază pe scurt</button><button data-cf="rm" data-i="${i}">Scoate</button></div></div>
      <div class="big"><div><small>Nr. cadastral</small><b>${esc(im.cad)}</b></div><div><small>${im.utila !== undefined ? "Suprafață utilă" : "Suprafață"}</small><b>${mp(im.suprafata.mp)} mp</b>${im.suprafata.acte !== null ? `<small>din acte ${mp(im.suprafata.acte)} mp</small>` : ""}${im.cota_teren ? `<small>cotă teren ${esc(im.cota_teren)} mp · părți comune ${esc(im.cote_comune)}</small>` : ""}</div>
        ${d.perimetru !== null ? `<div><small>Perimetru</small><b>${num(d.perimetru, 3)} m</b><small>${d.segmente.length} laturi</small></div>` : ""}<div><small>Cerere ${esc(d.cerere)}</small><b>${esc(d.data)}</b></div></div>
      ${d.atentie.length ? `<div class="notice warnl"><b>De urmărit</b><ul>${d.atentie.map((a) => `<li>${esc(a)}</li>`).join("")}</ul></div>` : `<div class="notice">Nimic neobișnuit: cotele însumează 1/1 și nu sunt sarcini.</div>`}
      ${im.obs ? `<p class="muted">${esc(im.obs)}</p>` : ""}
      <h3>Proprietari</h3>${own.length ? cfEntries(own) : `<p class="muted">–</p>`}
      ${other.length ? `<details><summary>Alte înscrieri în partea II (${other.length})</summary>${cfEntries(other)}</details>` : ""}
      <h3>Sarcini</h3>${d.sarcini.length ? cfEntries(d.sarcini) : `<p class="muted">Nu sunt.</p>`}
      ${d.teren.length ? `<h3>Teren</h3><div class="scroll"><table class="list"><thead><tr><th>Categorie</th><th>Intravilan</th><th>Suprafață (mp)</th><th>Tarla</th><th>Parcelă</th><th>Nr. topo</th><th>Observații</th></tr></thead><tbody>${d.teren.map((t) => `<tr class="${cutCls(t)}"><td>${esc(t.categorie)}</td><td>${esc(t.intravilan)}</td><td>${mp(t.mp)}</td><td>${esc(t.tarla)}</td><td>${esc(t.parcela)}</td><td>${esc(t.topo)}</td><td>${esc(t.obs)}</td></tr>`).join("")}</tbody></table></div>` : ""}
      ${d.constructii.length ? `<h3>Construcții</h3><div class="scroll"><table class="list"><thead><tr><th>Număr</th><th>Destinație</th><th>Suprafață (mp)</th><th>Situație juridică</th><th>Observații</th></tr></thead><tbody>${d.constructii.map((t) => `<tr class="${cutCls(t)}"><td>${esc(t.numar)}</td><td>${esc(t.destinatie)}</td><td>${mp(t.mp)}</td><td>${esc(t.situatie)}${t.radiat ? ' <b class="pill">radiată</b>' : ""}</td><td>${esc(t.obs)}</td></tr>`).join("")}</tbody></table></div>` : ""}
      ${d.segmente.length ? `<details><summary>Laturi (${d.segmente.length})</summary><p>${d.segmente.map((x) => `${esc(x.a)}–${esc(x.b)}: ${num(x.m, 3)} m`).join(" · ")}</p></details>` : ""}</article>`;
  };
  $("#cfOut").innerHTML = `${F.busy ? `<div class="notice">Se citesc ${F.busy === 1 ? "un extras" : F.busy + " extrase"}…</div>` : ""}
    ${F.items.length ? `<div class="acts cfbar"><button class="primary" data-cf="xlsx">Descarcă Excel (${F.items.length === 1 ? "un extras" : F.items.length + " extrase"})</button><button data-cf="clear">Golește lista</button><span class="muted">Verifică datele cu extrasul înainte să le folosești în lucrare.</span></div>` : ""}${F.items.map(card).join("")}`;
}
$("#cfOut").addEventListener("click", async (e) => {
  const x = e.target.dataset.cf, d = F.items[e.target.dataset.i]; if (!x) return;
  if (x === "rm") { F.items.splice(+e.target.dataset.i, 1); cfShow(); }
  if (x === "clear") { F.items = []; cfShow(); }
  if (x === "copy") copy([`CF ${d.cf} ${d.uat}, nr. cadastral ${d.imobil[0].cad}`, d.adresa, `Suprafață: ${mp(d.imobil[0].suprafata.mp)} mp, ${d.fel} ${d.zona}`,
    "Proprietari: " + d.proprietari.filter((p) => p.tip === "proprietate" && !p.teren_apartament && !p.radiat).map((p) => `${p.persoane.map((q) => q.nume + (q.cota ? ` (${q.cota})` : "")).join(", ")} – ${p.cota}`).join("; "),
    "Sarcini: " + (d.sarcini.filter((p) => !p.radiat).map((p) => `${p.nr} ${kindRo[p.tip] || p.tip} ${p.valoare}`.trim()).join("; ") || "nu sunt")].join("\n"));
  if (x === "xlsx") {
    e.target.disabled = true;
    const a = await fetch("/api/cf/xlsx", { method: "POST", headers: { "Content-Type": "application/json", "x-hub-request": "1" }, body: JSON.stringify({ items: F.items }) });
    if (a.ok) saveBlob(await a.blob(), F.items.length === 1 ? `Extras CF ${F.items[0].cf}.xlsx` : "Extrase CF.xlsx"); else toast((await a.json().catch(() => ({}))).detail || "Excelul nu a putut fi făcut.", true);
    e.target.disabled = false;
  }
});
$("#cfPick").addEventListener("click", () => $("#cfFile").click());
$("#cfFile").addEventListener("change", (e) => { const l = [...e.target.files]; e.target.value = ""; cfRead(l); });
$("#toolCf").addEventListener("dragover", (e) => { e.preventDefault(); $("#cfDrop").classList.add("over"); });
$("#toolCf").addEventListener("dragleave", (e) => { if (!$("#toolCf").contains(e.relatedTarget)) $("#cfDrop").classList.remove("over"); });
$("#toolCf").addEventListener("drop", (e) => { e.preventDefault(); $("#cfDrop").classList.remove("over"); cfRead([...e.dataTransfer.files]); });
