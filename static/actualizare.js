// eSurvey AI Hub — documentația de actualizare: fișierele lucrării, datele de completat, verificările și piesele Word
// Fișierele citite stau doar în pagină. În browser se țin minte numai datele firmei (aparate, executant), nu ale lucrării.
const U = { files: [], busy: 0, p: null, touched: new Set(), lot: 1, pick: 0, seq: 0, chk: 0, pid: 0, scan: 0, man: new Map(), ciFree: [], ciAsk: {}, ciOdd: {}, pts: "", ask: false, zipLater: false };
const ACT_KEEP = ["comunicare", "plata", "suma", "cod"];
const ACT_PERS = [["familie", "Numele / firma"], ["prenume", "Prenumele"], ["cnp", "CNP / CUI"], ["serie", "Seria CI"], ["nrci", "Numărul CI"], ["loc", "Localitatea, din listă"], ["strada", "Strada, fără „Str.”"], ["numar", "Numărul"], ["bloc", "Bloc"], ["scara", "Scara"], ["etaj", "Etaj"], ["ap", "Ap."], ["tel", "Telefon"], ["email", "E-mail"]];
const ACT_CAT = { CC: "curți construcții", A: "arabil", V: "vie", L: "livadă", P: "pășune", F: "fâneață", DR: "drum", N: "neproductiv", PD: "pădure", CF: "căi ferate", HR: "ape curgătoare", HB: "ape stătătoare" };
const ACT_COD = { CL: "locuință", CAS: "comercial, social", CIE: "industrial, edilitar", CA: "anexă" };
const ACT_ART = { STR: "Strada", AL: "Aleea", BDUL: "Bulevardul", CAL: "Calea", CAREU: "Careul", DRUMUL: "Drumul", FND: "Fundătura", FNDC: "Fundacul", INTR: "Intrarea", PREL: "Prelungirea", PSJ: "Pasajul", PTA: "Piața", SOS: "Șoseaua", SPLAIUL: "Splaiul", STRADELA: "Stradela", ZONA: "Zona" };
let actLocT = 0;
function actPlaces(q) {                                                    // localitățile vin din nomenclatorul ANCPI, cu tot cu codurile SIRUTA
  clearTimeout(actLocT);
  if (q.trim().length < 2 || q.endsWith(")")) return;
  actLocT = setTimeout(async () => {
    try { const r = await fetch("/api/actualizare/localitati?q=" + encodeURIComponent(q)), d = await r.json(); if ($("#actLocs")) $("#actLocs").innerHTML = (d.l || []).map((x) => `<option value="${esc(x)}">`).join(""); } catch { /* se poate scrie și de mână */ }
  }, 150);
}
const ACT_KIND = { extras: "extras CF", dupa: "extras de după avizare", incheiere: "încheierea OCPI", plan: "plan pentru OCPI", eterra: "plan pentru eTerra", pad: "PAD", cp: "CP", gps: "carnet GPS", ts: "carnet stație totală", puncte: "puncte", atasamente: "atașamentele depuse", padpdf: "PAD.pdf", cereri: "cereri și anexe", act: "act", ci: "buletin", eroare: "necitit" };
const actKept = () => { try { return JSON.parse(localStorage.getItem("hub.actualizare") || "{}"); } catch { return {}; } };

async function actSend(url, file) {
  const r = await fetch(url, { method: "POST", headers: { "Content-Type": "application/octet-stream", "x-hub-request": "1", "x-fisier": encodeURIComponent(file.name) }, body: file });
  if (r.status === 401) { location.href = "/login"; throw new Error("Sesiunea a expirat."); }
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(d.detail || `Eroare ${r.status}`);
  return d;
}
function actAdd(d) {
  if (d.tip === "gol") return;
  const one = ["plan", "cp", "atasamente", "dosar", "padpdf", "cereri"].includes(d.tip);              // cel nou îl înlocuiește pe cel vechi de același fel
  U.files = U.files.filter((x) => (one ? x.tip !== d.tip || (x.rol || "plan") !== (d.rol || "plan") : !(x.tip === d.tip && (x.nume === d.nume && (x.job ?? "") === (d.job ?? "") || (d.tip === "extras" && x.cerere === d.cerere)))));
  U.files.push(d);
}
const actTime = (f) => { const d = new Date(f.lastModified - new Date(f.lastModified).getTimezoneOffset() * 60000); return d.toISOString().slice(0, 16).replace("T", " "); };
// Fiecare lucrare deschisă are numărul ei (U.lot). Ce răspunde serverul pentru o lucrare închisă nu mai atinge nimic din pagină.
function actNew() {
  Object.assign(U, { files: [], p: null, busy: 0, scan: 0, scanNote: "", scanErr: "", scanStop: false, ciFree: [], ciAsk: {}, ciOdd: {}, fillLater: false, man: new Map(), pts: "", ask: false, zipLater: false });
  U.touched.clear();
  $("#actForm").innerHTML = $("#actOut").innerHTML = "";
  return ++U.lot;
}
function actBusy(lot, n) { if (lot === U.lot) { U.busy = Math.max(0, U.busy + n); actFiles(); } }
async function actFolder(l) {                                              // [{path, file}]: se trimite cuprinsul, apoi doar fișierele alese
  const pick = ++U.pick, was = U.lot;
  actBusy(was, 1);
  let r;
  try { r = await post("/api/actualizare/alege", { lista: l.map((x) => ({ path: x.path, size: x.file.size, data: actTime(x.file) })) }); } catch (e) { if (pick === U.pick) toast(e.message, true); }
  actBusy(was, -1);
  if (!r || pick !== U.pick) return;                                       // între timp a fost aleasă altă lucrare
  const lot = actNew();                                                    // alt folder înseamnă altă lucrare
  U.files.push({ tip: "dosar", nume: "folderul lucrării", lista: r.lista });
  const at = new Map(l.map((x) => [x.path.replace(/^\/+/, ""), x.file]));
  actBusy(lot, r.alese.length);
  for (const c of r.alese) {
    const f = at.get(c.path);
    try {
      const d = f && await actSend(`/api/actualizare/fisier?rol=${c.rol}`, f);
      if (lot !== U.lot) return;
      if (d) actAdd(d);
    } catch (e) { if (lot !== U.lot) return; toast(`${f.name}: ${e.message}`, true); }
    actBusy(lot, -1);
  }
  await actPropose();
}
async function actRead(list) {
  const files = [...list];
  let lot = U.lot;
  actBusy(lot, files.length);
  for (const [i, f] of files.entries()) {
    try {
      if (/\.(zip|rar)$/i.test(f.name)) {
        const pick = ++U.pick, d = await actSend("/api/actualizare/arhiva", f);
        if (lot !== U.lot || pick !== U.pick) return actBusy(lot, i - files.length);
        lot = actNew(); U.files = d.fisiere; actBusy(lot, files.length - i);
      } else {
        const d = await actSend("/api/actualizare/fisier", f);
        if (lot !== U.lot) return;
        actAdd(d);
      }
    } catch (e) { if (lot !== U.lot) return; toast(`${f.name}: ${e.message}`, true); }
    actBusy(lot, -1);
  }
  await actPropose();
}
async function actWalk(entry, path, out) {                                 // un folder tras cu mouse-ul
  if (entry.isFile) { out.push({ path: path + entry.name, file: await new Promise((ok, no) => entry.file(ok, no)) }); return; }
  const rd = entry.createReader();
  for (;;) {
    const l = await new Promise((ok, no) => rd.readEntries(ok, no));
    if (!l.length || out.length > 5000) return;
    for (const e of l) await actWalk(e, path + entry.name + "/", out);
  }
}
function actReset() {                                                      // „Lucrare nouă”: pagina rămâne goală, ca la deschidere
  if (U.p && !confirm("Începi o lucrare nouă? Se golesc fișierele și tot ce ai completat la lucrarea de acum. Piesele deja descărcate rămân.")) return;
  ++U.pick; actNew(); actFiles();                                          // U.pick: un folder ales, dar încă necitit, nu mai pornește
  $("#toolAct").parentElement.scrollTop = 0;
  $("#actDir").focus();
}
function actFiles() {
  $("#actNewBtn").hidden = !U.p && !U.busy && !U.files.some((f) => f.tip !== "dosar");
  $("#actFiles").innerHTML = (U.files.length ? `<div class="chips2">${U.files.map((f, i) => f.tip === "dosar" ? "" : `<span class="pill">${esc(ACT_KIND[f.tip === "plan" || f.rol === "dupa" ? f.rol || "plan" : f.tip] || f.tip)}: ${esc(f.nume)} <button data-rm="${i}" title="Scoate" aria-label="Scoate ${esc(f.nume)}">✕</button></span>`).join("")}</div>` : "")
    + (U.busy ? `<p class="muted">Se citesc fișierele… (${U.busy})</p>` : "");
}
const actSlim = () => U.files.map((f) => f.tip === "act" || f.tip === "ci" ? { ...f, pagini: undefined, texte: undefined, scris: undefined, rele: undefined, baze: undefined } : f);          // paginile scanate nu se mai trimit la propuneri și verificări
// Actele scanate se citesc pe rând, cu modelul de pe server, cât timp omul completează restul.
async function actScans() {
  const lot = U.lot;
  if (U.scan === lot) return;
  U.scan = lot; U.scanStop = false;
  try {
    for (;;) {
      const mine = (f) => f.tip === "act" || f.tip === "ci";                 // întâi buletinele, apoi actele
      const todo = U.files.filter((f) => mine(f) && f.stare === "scanat").sort((x, y) => (y.tip === "ci") - (x.tip === "ci")), a = todo[0];
      if (!a) break;
      const all = U.files.filter(mine).length;
      actScanNote(`Citesc „${a.nume}” (${all - todo.length + 1} din ${all}). Poți completa între timp restul.`);
      if (await actScan(a, lot) === false) break;                            // modelul nu răspunde: restul cozii așteaptă
      if (lot !== U.lot) return;
      if (a.stare !== "citit") U.scanErr = a.motiv;
      await (a.tip === "ci" ? actFillPers() : actFill());
      if (lot !== U.lot) return;
    }
  } finally { if (lot === U.lot) { U.scan = 0; actScanNote(); } }
}
const ACT_FISC = "Certificat de atestare fiscală", ACT_DOWN = [401, 429, 502, 503, 504];
// Citește paginile rămase ale unui act. Întoarce false dacă nu merge modelul; altfel starea spune cât s-a citit: citit, partial sau necitit.
async function actScan(a, lot) {
  a.texte ||= a.pagini.map(() => null); a.rele ||= new Set(); a.motiv = "";
  const base = (i) => a.baze?.[i] || "", mixed = new Set(a.mixte || []);      // pagini cu text digital, din care se citește doar imaginea
  if (!a.rele.size && !mixed.size && !a.texte.some((t, i) => t === null && a.pagini[i])) a.texte = a.texte.map((t, i) => (a.pagini[i] ? null : t));     // toate au ieșit goale: se iau de la capăt
  const tried = new Set(), last = a.pagini.length - 1, fisc = () => a.fel === ACT_FISC, full = () => (a.tip === "ci" ? a.gata : a.fel && a.emitent);
  const next = () => {                                                     // întâi paginile citite prost, apoi cele necitite, cât mai e nevoie de ele
    const free = a.pagini.map((_, i) => i).filter((i) => a.pagini[i] && !tried.has(i)), bad = free.find((i) => a.rele.has(i));
    if (bad !== undefined || full() && !fisc()) return bad;
    return free.find((i) => (a.texte[i] === null || fisc() && mixed.has(i)) && (fisc() || i < 2 || i === last));      // în certificatul fiscal, altă clădire poate fi pe orice pagină
  };
  for (let i = next(); i !== undefined; i = next()) {
    tried.add(i);
    let r;
    try { r = await post(`/api/actualizare/${a.tip === "ci" ? "buletin" : "act"}`, { pagina: a.pagini[i], poz: i, texte: a.texte, persoana: a.persoana, baza: base(i) }); } catch (e) {
      if (lot !== U.lot) return;
      if (!e.status || ACT_DOWN.includes(e.status)) { if (fisc()) a.impozit = a.cladiri = []; U.scanErr = e.message; U.scanStop = true; return false; }
      a.motiv = e.message; a.rele.add(i); continue;                        // doar pagina asta are ceva
    }
    if (lot !== U.lot) return;
    const { text, necitit, partial, motiv, ...found } = r;
    if (necitit) { a.motiv = necitit; a.rele.add(i); continue; }
    if (partial) { a.motiv = motiv || "Modelul s-a oprit înainte de capătul unei pagini."; a.rele.add(i); } else a.rele.delete(i);
    a.texte[i] = text; mixed.delete(i); a.mixte = [...mixed]; Object.assign(a, found);
  }
  const some = a.texte.some((t) => t?.trim()), cut = fisc() && a.omise > 0, odd = fisc() && a.indoiala, whole = !a.rele.size && !cut && !odd;
  if (cut) a.motiv ||= `Actul are ${a.pagini.length + a.omise} pagini și am citit doar ${a.pagini.length}. Verifică tu valorile.`;
  if (odd) a.motiv ||= odd;
  if (fisc() && !whole) a.impozit = a.cladiri = [];                                    // poate lipsi tocmai valoarea altei clădiri
  a.stare = !some ? "necitit" : whole ? "citit" : "partial";               // „parțial” și când felul și emitentul s-au găsit: restul paginii nu s-a văzut
  if (!some && !a.motiv) a.motiv = "Modelul nu a găsit text în pagini.";
  a.scris = a.tip === "act" && !(full() && whole) ? a.texte.filter(Boolean).join("\n\n").trim() : "";       // doar în pagină, ca omul să vadă ce a ieșit
  if (a.stare === "citit" || a.stare === "partial" && !a.rele.size) a.pagini = a.texte = a.rele = a.baze = undefined;      // la celelalte, paginile rămân pentru reluare
}
function actAgain() {                                                      // încă o dată doar paginile care nu s-au citit
  for (const f of U.files) if (["necitit", "partial"].includes(f.stare) && f.pagini) { f.stare = "scanat"; f.pus = false; }
  U.scanErr = ""; U.scanStop = false; actScanNote("Reiau citirea…"); actScans();
}
const actWaits = (tip) => U.scanStop ? U.files.filter((f) => f.tip === tip && f.stare === "scanat") : [];
const actAgainHtml = (tip) => (actWaits(tip).length || U.files.some((f) => f.tip === tip && ["necitit", "partial"].includes(f.stare) && f.pagini)) ? `<p><button data-again>Citește din nou ce nu s-a citit</button></p>` : "";
function actScanNote(t) {
  U.scanNote = t || "";
  if ($("#actScan")) $("#actScan").innerHTML = actScanHtml();
  if ($("#ciScan")) $("#ciScan").innerHTML = actCiHtml();
}
const ACT_CI = { familie: "numele", prenume: "prenumele", cnp: "CNP-ul", serie: "seria", nrci: "numărul actului", loc: "localitatea", strada: "strada" };
function actCiHtml() {                                                     // ce s-a citit din buletine și ce a rămas de completat
  const l = U.files.filter((f) => f.tip === "ci");
  if (!l.length) return `<p class="muted">Pune copiile în folderul Documente, cu numele „CI Nume Proprietar.pdf”, iar datele se completează singure.</p>`;
  const row = (f) => {
    if (f.stare === "scanat") return U.scanStop ? "în așteptare" : "se citește…";
    const lack = Object.entries(ACT_CI).filter(([k]) => !f[k]).map(([, t]) => t);
    return [f.stare === "necitit" ? "necitit; încearcă din nou sau completează de mână" : f.stare === "partial" ? `citit parțial${lack.length ? `, de completat: ${lack.join(", ")}` : ""}` : lack.length ? `de completat: ${lack.join(", ")}` : "citit; compară cu buletinul", ...(f.stare === "necitit" ? [] : f.semne || []), ...(U.ciOdd[f.nume] ? [`în formular e altceva la: ${U.ciOdd[f.nume].join(", ")}`] : [])].join("; ");
  };
  return (U.scanNote ? `<p class="muted">${esc(U.scanNote)}</p>` : U.scanErr ? `<div class="notice warnl">${esc(U.scanErr)}</div>` : "")
    + `<ul class="muted">${l.map((f) => `<li>${esc(f.nume)}: ${esc(row(f))}${(U.ciFree || []).includes(f.nume) ? ` – nu se potrivește cu niciun proprietar de mai jos <button data-addci="${esc(f.nume)}">Adaugă persoana</button>` : ""}${U.ciAsk[f.nume] ? ` – nu e sigur al cui e, alege: ${U.ciAsk[f.nume].map((pid) => [pid, (U.p?.persoane || []).findIndex((x) => x.pid === pid)]).filter(([, i]) => i >= 0).map(([pid, i]) => `<button data-linkci="${esc(f.nume)}" data-to="${pid}">Persoana ${i + 1}</button>`).join(" ")}` : ""}</li>`).join("")}</ul>` + (U.scanNote ? "" : actAgainHtml("ci"));
}
async function actFillPers() {                                             // doar câmpurile goale; ce a scris omul rămâne
  if (!$("#actPers")) return;
  const was = actData().persoane, lot = U.lot, seq = U.seqP = (U.seqP || 0) + 1;
  try {
    const r = await post("/api/actualizare/persoane", { persoane: was, buletine: actSlim().filter((f) => f.tip === "ci") });
    if (lot !== U.lot || seq !== U.seqP) return;
    U.ciFree = r.libere; U.ciOdd = r.diferente;
    U.ciAsk = Object.fromEntries(Object.entries(r.neclare).map(([n, l]) => [n, l.map((i) => was[i].pid)]));
    for (const o of r.persoane) {                                          // după numărul persoanei, nu după locul din listă: între timp unele pot fi scoase
      const box = document.querySelector(`#actPers [data-pid="${o.pid}"]`), old = was.find((x) => x.pid === o.pid);
      if (box && old) box.querySelectorAll("[data-pk]").forEach((e) => {
        const k = e.dataset.pk;
        if (e.type === "checkbox" || e === document.activeElement || !o[k] || U.man.get(o.pid)?.has(k) || e.value.trim() !== String(old[k] ?? "")) return;      // scris sau șters de om
        e.value = o[k];
      });
    }
    actScanNote(U.scanNote); actCheck();
  } catch { /* datele se pot trece de mână */ }
}
function actScanHtml() {
  if (U.scanNote) return `<p class="muted">${esc(U.scanNote)}</p>`;
  const by = (l, one, more, tail = "") => l.length ? `<p class="muted">${l.length === 1 ? one : more} ${esc(l.map((f) => f.nr).join(", "))}.${tail}</p>` : "";
  const none = U.files.filter((f) => f.tip === "act" && f.stare === "necitit"), part = U.files.filter((f) => f.tip === "act" && f.stare === "partial"), bad = U.files.filter((f) => f.tip === "act" && f.stare === "citit" && !(f.fel && f.emitent));
  return (U.scanErr ? `<div class="notice warnl">${esc(U.scanErr)}</div>` : "") + (bad.length ? `<p class="muted">La ${bad.length === 1 ? "actul" : "actele"} ${esc(bad.map((f) => f.nr).join(", "))} nu a reieșit limpede ${bad.every((f) => f.fel) ? "emitentul" : "felul sau emitentul"}. Completează mai jos.</p>` : "")
    + part.map((f) => `<p class="muted">Citit parțial: actul ${esc(f.nr)}. ${esc(f.motiv || "")}${f.fel && f.emitent ? " Felul și emitentul s-au găsit; compară-le cu actul." : " Reia citirea sau completează mai jos."}</p>`).join("") + [...bad, ...part].filter((f) => f.scris).map((f) => `<details class="muted"><summary>Ce a citit modelul din actul ${esc(f.nr)}</summary><pre class="scris">${esc(f.scris)}</pre></details>`).join("")
    + by(none, "Necitit: actul", "Necitite: actele") + by(actWaits("act"), "În așteptare: actul", "În așteptare: actele") + actAgainHtml("act");
}
async function actFill() {                                                 // completează doar rândurile rămase „Act nr. …” sau fără emitent
  const box = $("#a_acte");
  if (!box) return;
  const was = box.value, lot = U.lot, mine = U.touched.has("a:acte"), sent = U.files.filter((f) => f.tip === "act" && f.stare !== "scanat" && !(mine && f.pus));      // un act deja trecut nu se mai trece peste ce a schimbat omul
  try {
    const rows = () => [...document.querySelectorAll("#actB tr[data-b]")].filter((x) => x.querySelector("[data-k=acte]").checked);
    const blds = rows().map((x) => ({ nr: x.querySelector("[data-k=nr]").value, mp: x.querySelector("[data-k=desf]").value.replace(",", "."), mentiuni: x.querySelector("[data-k=mentiuni]").value }));
    const r = await post("/api/actualizare/acte", { constructii: blds, randuri: was.split("\n"), acte: actSlim().filter((f) => f.tip === "act" && sent.some((x) => x.nume === f.nume)), unif: !mine });
    if (lot !== U.lot) return;
    if (!box.isConnected || box.value !== was || document.activeElement === box || $("#actKinds").contains(document.activeElement)) { U.fillLater = true; return; }
    U.fillLater = false;
    for (const f of sent) if (f.stare === "citit" || f.fel && f.emitent) f.pus = true;           // cele necitite se mai pot completa după reluare
    box.value = r.randuri.join("\n"); actKinds();
    const tax = document.querySelectorAll("#actB [data-k=impozit]"), legal = rows();
    if (r.impozit && tax.length && legal.length === 1 && !U.touched.has("b:")) { const i = legal[0].querySelector("[data-k=impozit]"); if (!i.value) i.value = r.impozit; }
    if (!U.touched.has("b:")) for (const [k, by] of [["impozit", r.impozite], ["mp_acte", r.suprafete]]) for (const x of legal) { const i = x.querySelector(`[data-k=${k}]`), v = by?.[x.querySelector("[data-k=nr]").value]; if (v && !i.value) i.value = v; }
    actCheck();
  } catch { /* rândurile se pot completa de mână */ }
}
async function actPropose() {
  if (!U.files.some((f) => f.tip !== "dosar" && f.tip !== "eroare")) { const l = U.files; actNew(); U.files = l; actFiles(); return; }
  const lot = U.lot, seq = ++U.seq;
  let p;
  try { p = await post("/api/actualizare/propune", { fisiere: actSlim() }); } catch (e) { if (lot === U.lot && seq === U.seq) toast(e.message, true); return; }
  if (lot !== U.lot || seq !== U.seq) return;
  const old = U.p && $("#actPers") ? actData() : null;                     // după răspuns, ca să cuprindă și ce s-a scris între timp
  if (!U.touched.has("a:acte")) for (const f of U.files) if (f.tip === "act" && (f.stare === "citit" || f.fel && f.emitent)) f.pus = true;
  const kept = actKept();
  for (const k of ACT_KEEP) if (kept[k]) p[k] = kept[k];
  if (old) {                                                               // ce a scris omul rămâne; ce era doar propus se reface
    for (const t of U.touched) { const [g, k] = t.split(":"); if (g === "a") p[k] = old[k]; if (g === "g") p[k] = old[k]; if (g === "v") p.vecini[k] = old.vecini[k]; }
    for (const o of p.vechi) o.act = old.vechi.find((x) => x.nr === o.nr)?.act || "";
    if (U.touched.has("b:") && JSON.stringify(p.contururi.map((c) => c.mp)) === JSON.stringify(U.p.contururi.map((c) => c.mp))) p.constructii = old.constructii;
  }
  if (old && U.touched.has("p:")) p.persoane = old.persoane;
  for (const o of p.persoane || []) o.pid ||= `p${++U.pid}`;
  U.p = p; actForm();
  if (U.p.contururi.some((c) => c.rol === "teren")) actCheck();
  if (U.files.some((f) => f.tip === "ci" && f.stare !== "scanat")) await actFillPers();
  if (lot !== U.lot) return;
  actScans();
}
const actIn = (k, label, ph = "") => `<div class="form-row"><label for="a_${k}">${label}</label><input id="a_${k}" data-a="${k}" value="${esc(String(U.p[k] ?? ""))}" placeholder="${esc(ph)}"></div>`;
const actArea = (k, label, rows, ph = "") => `<div class="form-row"><label for="a_${k}">${label}</label><textarea id="a_${k}" data-a="${k}" rows="${rows}" placeholder="${esc(ph)}">${esc(String(U.p[k] ?? ""))}</textarea></div>`;
const actBox = (k, label) => `<div class="form-row"><label class="check"><input type="checkbox" data-a="${k}" ${U.p[k] ? "checked" : ""}> ${label}</label></div>`;
const actTick = (g, v, label) => `<label class="check"><input type="checkbox" data-g="${g}" value="${esc(v)}" ${(U.p[g] || []).includes(v) ? "checked" : ""}> ${esc(label)}</label>`;
const actPers = (o, i) => `<fieldset data-p="${i}" data-pid="${o.pid}"><legend>${o.fizica ? "Persoană fizică" : "Firmă sau instituție"} ${i + 1}</legend><div class="agrid four">${ACT_PERS.map(([k, l]) => `<div class="form-row"><label for="p_${i}_${k}">${l}</label><input id="p_${i}_${k}" data-pk="${k}" ${k === "loc" ? 'list="actLocs"' : ""} value="${esc(String(o[k] ?? ""))}" autocomplete="off"></div>`).join("")}
  <div class="form-row"><label for="p_${i}_art">Felul arterei</label><select id="p_${i}_art" data-pk="tip_strada">${Object.entries(ACT_ART).map(([k, t]) => `<option value="${k}" ${(o.tip_strada || "STR") === k ? "selected" : ""}>${t}</option>`).join("")}</select></div></div>
  <label class="check"><input type="checkbox" data-pk="fizica" ${o.fizica ? "checked" : ""}> Persoană fizică</label> <button data-delp="${i}">Scoate persoana</button></fieldset>`;
const actContur = (c, i) => `${c.eticheta ? esc(c.eticheta) + ", " : ""}${esc(c.strat)}, ${num(c.mp)} mp`;

function actForm() {
  const p = U.p, has = (k) => !!p.fisiere[k];
  if (!p.contururi.length) {
    $("#actForm").innerHTML = `<div class="notice warnl">Mai trebuie planul (DXF sau DWG), ca să am conturul terenului.</div>`; $("#actOut").innerHTML = ""; return;
  }
  const land = p.contururi.findIndex((c) => c.rol === "teren");
  const opt = (sel, skip) => p.contururi.map((c, i) => i === skip ? "" : `<option value="${i}" ${i === sel ? "selected" : ""}>${actContur(c, i)}</option>`).join("");
  $("#actForm").innerHTML = `
    ${has("ex") ? "" : `<div class="notice warnl">Lipsește extrasul de carte funciară: construcțiile vechi, proprietarii și suprafața din acte nu se pot verifica.</div>`}
    <h3>Imobilul</h3>
    <div class="agrid">${actIn("adresa", "Adresa, cum apare în piese")}${actIn("ie", "Identificator electronic (IE)")}${actIn("mp_acte", "Suprafața din acte (mp)")}
      <div class="form-row"><label for="a_teren">Conturul terenului</label><select id="a_teren">${land < 0 ? `<option value="">alege…</option>` : ""}${opt(land)}</select></div>
      ${actIn("proprietari", "Proprietari")}${actIn("imprejmuire", "Împrejmuirea: terenul este…", "împrejmuit parțial")}</div>
    <div class="agrid four">${["N", "S", "E", "V"].map((k) => `<div class="form-row"><label for="v_${k}">Vecinătatea la ${k}</label><input id="v_${k}" data-v="${k}" value="${esc(p.vecini[k])}"></div>`).join("")}</div>
    ${p.vechi.length ? `<h3>Construcțiile din cartea funciară</h3>${p.vechi.some((o) => o.act) ? `<p class="muted">Propuse după plan: ${[["ramane", "rămâne"], ["radiere", "se radiază"]].map(([v, t]) => [p.vechi.filter((o) => o.act === v).map((o) => `C${o.nr}`).join(", "), t]).filter(([n]) => n).map(([n, t]) => `${n} ${t}`).join("; ")}. Verifică înainte de generare.</p>` : ""}<div class="scroll"><table class="list"><thead><tr><th>Nr.</th><th>Destinația</th><th>Suprafața</th><th>Ce se întâmplă cu ea</th></tr></thead><tbody>
      ${p.vechi.map((o, i) => `<tr><td>C${o.nr}</td><td>${esc(o.destinatie)}<br><small>${esc(o.situatie)}</small></td><td>${mp(o.mp)} mp</td><td><select data-old="${i}" aria-label="C${o.nr}">${[["", "alege…"], ["radiere", "se radiază"], ["ramane", "rămâne neschimbată"], ["modificare", "se modifică forma"]].map(([v, t]) => `<option value="${v}" ${o.act === v ? "selected" : ""}>${t}</option>`).join("")}</select></td></tr>`).join("")}</tbody></table></div>` : ""}
    <h3>Construcțiile din planul nou</h3>
    <div class="scroll"><table class="list" id="actB"><thead><tr><th>Nr. C</th><th>Conturul</th><th>Destinația</th><th>Cod</th><th>Regim</th><th>Desfășurată (mp)</th><th>Cu acte</th><th>Din acte (mp)</th><th>Mențiuni</th><th>Valoare impozitare</th><th></th></tr></thead><tbody>
      ${p.constructii.map((b, i) => `<tr data-b="${i}"><td><input data-k="nr" value="${esc(String(b.nr))}" size="3" inputmode="numeric" aria-label="Numărul"></td><td><select data-k="contur" aria-label="Conturul">${opt(+b.contur, land)}</select></td>
        <td><input data-k="destinatie" value="${esc(b.destinatie || "")}" placeholder="construcție locuință" aria-label="Destinația"></td><td><select data-k="cod" aria-label="Codul destinației"><option value="">alege…</option>${Object.entries(ACT_COD).map(([k, t]) => `<option value="${k}" ${b.cod === k ? "selected" : ""}>${k} – ${t}</option>`).join("")}</select></td><td><input data-k="regim" value="${esc(b.regim || "")}" size="5" placeholder="P+1E" aria-label="Regimul"></td>
        <td><input data-k="desf" value="${esc(String(b.desf))}" size="6" inputmode="decimal" aria-label="Suprafața desfășurată"></td><td><input type="checkbox" data-k="acte" ${b.acte ? "checked" : ""} aria-label="Cu acte"></td><td><input data-k="mp_acte" value="${esc(String(b.mp_acte ?? ""))}" size="6" inputmode="decimal" aria-label="Suprafața din acte"></td><td><input data-k="mentiuni" value="${esc(b.mentiuni || "")}" placeholder="edificată în anul…" aria-label="Mențiuni"></td><td><input data-k="impozit" value="${esc(b.acte ? b.impozit || "" : "")}" size="9" inputmode="decimal" placeholder="${!b.acte ? "fără acte" : p.vechi.some((o) => +o.nr === +b.nr && o.act === "ramane") ? "0, e înscrisă" : "din certificat"}" ${b.acte ? "" : "disabled"} aria-label="Valoarea de impozitare"></td><td class="act"><button data-delb="${i}">Scoate</button></td></tr>`).join("")}</tbody></table></div>
    ${p.contururi.length > 1 ? `<p><button id="actAdd">Adaugă o construcție</button></p>` : ""}
    <h3>Actele și scopul</h3>
    ${actIn("tip", "Tipul lucrării")}
    ${actArea("acte", "Situația juridică, câte un act pe rând", Math.max(3, Math.min(10, (p.acte || "").split("\n").length)), "Declarație notarială nr. … din … – B.I.N. …")}
    <div id="actScan" aria-live="polite">${actScanHtml()}</div>
    <div id="actKinds"></div>
    ${actArea("scop", "Scopul lucrării, dacă vrei alt text decât cel propus mai jos (începe cu „cu radierea…”)", 2)}
    <h3>CP-ul și DXF-urile</h3>
    ${actBox("gen_dxf", "Fă DXF-ul pentru OCPI și DXF-ul pentru eTerra din PAD.dwg")}
    ${actBox("gen_cp", "Fă CP-ul (.cpxml)")}
    <div id="actCp" ${p.gen_cp ? "" : "hidden"}>
    <p class="muted">Deschide apoi CP-ul în Generare CP și apasă „Validare” înainte de depunere. Datele persoanelor nu se păstrează în Hub: se șterg când închizi pagina.</p>
    <div class="agrid four">${actIn("nr_cp", "Numărul CP-ului", "124")}<div class="form-row"><label for="a_loc">Localitatea, din listă</label><input id="a_loc" data-a="loc" list="actLocs" value="${esc(p.loc || "")}" autocomplete="off"></div>
      ${p.parcele?.length ? "" : `<div class="form-row"><label for="a_cat">Categoria de folosință</label><select id="a_cat" data-a="cat"><option value="">alege…</option>${Object.entries(ACT_CAT).map(([k, t]) => `<option value="${k}" ${p.cat === k ? "selected" : ""}>${k} – ${t}</option>`).join("")}</select></div>`}</div>
    ${p.parcele?.length ? `<div class="scroll"><table class="list"><thead><tr><th>Parcela</th><th>Categoria de folosință</th><th>Suprafața</th><th>Mențiuni</th></tr></thead><tbody>${p.parcele.map((x) => `<tr><td>${x.nr}</td><td>${esc(x.cat)}${ACT_CAT[x.cat] ? ` – ${ACT_CAT[x.cat]}` : ""}</td><td>${x.mp ? `${mp(x.mp)} mp` : "necitită"}</td><td>${esc(x.mentiuni)}</td></tr>`).join("")}</tbody></table></div><p class="muted">Parcelele sunt cele din tabelul A al PAD-ului. Ca să le schimbi, corectează PAD-ul și încarcă-l din nou.</p>` : ""}
    ${p.parcele?.length && new Set(p.parcele.map((x) => x.mentiuni)).size > 1 ? "" : actIn("mentiuni_teren", "Mențiunile parcelei, ca în PAD", "Imprejmuit pe toate laturile cu gard din plasa metalica.")}
    ${actBox("intravilan", "Terenul este în intravilan")}
    <datalist id="actLocs"></datalist><h4>Proprietarii</h4><div id="ciScan" aria-live="polite">${actCiHtml()}</div><div id="actPers">${(p.persoane || []).map(actPers).join("")}</div>
    <p><button id="actAddP">Adaugă o persoană</button></p></div>
    <h3>Măsurătorile</h3>
    <div class="agrid">${has("gps") ? actIn("job_gps", "Lucrarea din GPS (mai multe: despărțite prin „;”)") + actIn("data_gps", "Data măsurătorilor GPS, în aceeași ordine") : ""}${has("ts") ? actIn("job_ts", "Lucrarea din stația totală (mai multe: despărțite prin „;”)") + actIn("data_ts", "Data măsurătorilor cu stația totală, în aceeași ordine") : ""}</div>
    ${p.are_gps ? actIn("aparat_gps", "GPS-ul: model, serie, precizie") + actIn("corectii", "Corecțiile RTK", "utilizând serviciul de poziționare în timp real ROMPOS…") : ""}
    ${p.are_ts ? actIn("aparat_ts", "Stația totală: model, serie, precizie") : ""}
    ${has("ts") ? actArea("statii", "Descrierea stațiilor, în ordinea din carnet", 4) : ""}
    ${actBox("prezenta", "Proprietarul a fost chemat pe teren, iar imobilul a fost exportat din eTerra și introdus în GPS")}
    ${actBox("verificat", "Am verificat limitele în eTerra și Geoportal: nu sunt diferențe sau suprapuneri cu vecinii")}
    ${actBox("releveu", "Lucrarea are și planuri releveu")}
    ${actBox("interior", "Interioarele au fost măsurate cu distomatul, dar releveele nu se atașează")}
    <div id="actDisto" ${p.releveu || p.interior ? "" : "hidden"}>${actIn("aparat_disto", "Distomatul: model și precizie")}</div>
    <h3>Executantul</h3>
    <div class="agrid">${actIn("data", "Data întocmirii")}${actIn("scara", "Scara planului 1:")}${actIn("executant", "Executant", "Ing. …")}${actIn("autorizatie", "Autorizația", "Aut. Seria RO-… Nr. …")}${actIn("categorie", "Categoria autorizației", "A")}</div>
    <h3>Cererea</h3>
    <fieldset><legend>Bife în plus în cerere</legend><small>Cele care reies din lucrare apar singure la verificare.</small>${["modificarea limitei de proprietate", "repoziționare", "alte informații tehnice cu privire la imobil"].map((x) => actTick("op", x, x)).join("")}</fieldset>
    ${actBox("anexe", "Fă și cererea (Anexa 13) și declarația (Anexa 14) în Word")}
    <div id="actAnexe" ${p.anexe ? "" : "hidden"}>
    <p class="muted">Ce rămâne gol apare cu puncte, de completat de mână. Verifică datele cu actul de identitate.</p>
    ${p.persoane?.length ? `<div class="form-row"><label for="actWho">Cine semnează</label><select id="actWho">${p.persoane.map((o, i) => `<option value="${i}" ${o.nume === p.c_nume ? "selected" : ""}>${esc(o.nume)}${o.fizica ? "" : " (firmă: trece reprezentantul)"}</option>`).join("")}</select></div>` : ""}
    <div class="agrid four">${[["c_nume", "Numele"], ["c_localitate", "Localitatea"], ["c_strada", "Strada"], ["c_nr", "Numărul"], ["c_serie", "Seria CI"], ["c_nrci", "Numărul CI"], ["c_cnp", "CNP"], ["c_tel", "Telefon"], ["c_email", "E-mail"], ["ocpi", "OCPI"], ["bcpi", "BCPI"], ["contract", "Contract nr."], ["data_contract", "Data contractului"], ["plata", "Plata (chitanță, card)"], ["suma", "Suma"], ["cod", "Cod serviciu"]].map(([k, l]) => actIn(k, l)).join("")}</div>
    <div class="agrid"><div class="form-row"><label for="a_comunicare">Răspunsul se comunică</label><select id="a_comunicare" data-a="comunicare">${["", "online", "prin poștă", "la sediul biroului teritorial"].map((x) => `<option value="${x}" ${p.comunicare === x ? "selected" : ""}>${x || "alege…"}</option>`).join("")}</select></div>${actIn("notarea", "Partea II, notarea")}${actIn("radierea", "Partea II, radierea")}</div>
    <fieldset><legend>Ce declară proprietarul</legend><small>E pe propria lui răspundere: bifează doar ce ți-a confirmat.</small>${[["limite", "a indicat limitele și vecinii"], ["suprafata", "solicită înscrierea suprafeței măsurate"], ["incerta", "e de acord cu poziționarea incertă"], ["informati", "i-a informat pe toți proprietarii"], ["fara_litigiu", "imobilul nu se află în litigiu"]].map(([k, l]) => actTick("decl", k, l)).join("")}</fieldset></div>
    <div class="acts2"><button class="primary" id="actGo">Verifică</button><button id="actZip">Descarcă piesele (Word)</button><button data-new>Lucrare nouă</button></div>`;
  actKinds();
}
// CP-ul nu spune ce fel de act e fiecare: pentru rândurile „Act nr. …” se alege din listă
const ACT_DOCS = ["Autorizație de construire", "Certificat de atestare a edificării construcției", "Proces verbal de recepție la terminarea lucrărilor", "Raport de expertiză tehnică", "Certificat de performanță energetică", "Certificat de nomenclatură stradală", "Adeverință cu nomenclator stradal", "Adeverință", "H.C.L.", "Certificat de atestare fiscală", "Act de constatare", "Poliță de asigurare obligatorie", "Certificat de urbanism", "Notă de respingere", "Declarație notarială", "Contract de vânzare", "Hotărâre judecătorească", "Certificat de grefă", "Certificat de moștenitor", "Titlu de proprietate"];
function actKinds() {
  const l = $("#a_acte").value.split("\n").map((t, i) => [t.trim(), i, /^Act( notarial)? nr/.test(t), !/\bdin\s+[\d./-]+\s*[–-]\s*\S/.test(t)]).filter(([t, , a, b]) => t && (a || b));
  $("#actKinds").innerHTML = l.length ? `<p class="muted">Completează ce lipsește la actele de mai jos:</p>${l.map(([t, i, kind, who]) => `<div class="form-row two"><label for="${kind ? "k" : "e"}_${i}">${esc(t)}</label><span>${kind ? `<select id="k_${i}" data-line="${i}"><option value="">alege felul…</option>${ACT_DOCS.map((x) => `<option>${x}</option>`).join("")}</select>` : ""}${who ? `<input id="e_${i}" data-who="${i}" placeholder="emitentul: Primăria…, B.I.N. …" aria-label="Emitentul pentru ${esc(t)}">` : ""}</span></div>`).join("")}` : "";
}
function actData() {
  const d = { vecini: {}, vechi: U.p.vechi.map((o) => ({ ...o })), constructii: [], teren: $("#a_teren")?.value ?? "", puncte_carnet: U.pts, op: [], decl: [] };
  document.querySelectorAll("#actForm [data-g]:checked").forEach((e) => d[e.dataset.g].push(e.value));
  document.querySelectorAll("#actForm [data-a]").forEach((e) => { d[e.dataset.a] = e.type === "checkbox" ? e.checked : e.value; });
  document.querySelectorAll("#actForm [data-v]").forEach((e) => { d.vecini[e.dataset.v] = e.value; });
  document.querySelectorAll("#actForm [data-old]").forEach((e) => { d.vechi[+e.dataset.old].act = e.value; });
  document.querySelectorAll("#actB tr[data-b]").forEach((r) => {
    const b = {}; r.querySelectorAll("[data-k]").forEach((e) => { b[e.dataset.k] = e.type === "checkbox" ? e.checked : e.value.trim(); });
    d.constructii.push(b);
  });
  d.persoane = [...document.querySelectorAll("#actPers [data-p]")].map((f) => {
    const o = { ...(U.p.persoane?.find((x) => x.pid === f.dataset.pid) || {}), manual: [...(U.man.get(f.dataset.pid) || [])] }; f.querySelectorAll("[data-pk]").forEach((e) => { o[e.dataset.pk] = e.type === "checkbox" ? e.checked : e.value.trim(); });
    o.localitate = (o.loc || "").split(" (")[0];
    o.nume = [o.familie, o.prenume].filter(Boolean).join(" ").toUpperCase();
    return o;
  });
  return d;
}
function actKeep(d) {
  try { localStorage.setItem("hub.actualizare", JSON.stringify({ ...actKept(), ...Object.fromEntries(ACT_KEEP.filter((k) => d[k]).map((k) => [k, d[k]])) })); } catch { /* fără memorie locală merge la fel */ }
}
// punctele măsurate care nu sunt desenate în PAD: omul alege dacă intră în DXF din carnete
const actAskHtml = (text) => text ? `<div class="notice ${U.pts ? "" : "warnl"}" id="actPts"><b>Punctele măsurate nu sunt toate în PAD. Le iei din carnetele de teren?</b><br>${esc(text)}<div class="acts2"><button data-pts="da" aria-pressed="${U.pts === "da"}" class="${U.pts === "da" ? "primary" : ""}">Da, ia-le din carnete</button><button data-pts="nu" aria-pressed="${U.pts === "nu"}" class="${U.pts === "nu" ? "primary" : ""}">Nu, rămâne ca în PAD</button></div></div>` : "";
const ACT_LVL = { grav: ["bad", "De rezolvat"], atentie: ["warnl", "De verificat"], info: ["", "De știut"], bine: ["ok", "În regulă"] };
async function actCheck(scroll) {
  const d = actData(), go = $("#actGo"), lot = U.lot, seq = ++U.chk;
  if (go) go.disabled = true;
  try {
    const r = await post("/api/actualizare/verifica", { fisiere: actSlim(), date: d });
    if (lot !== U.lot || seq !== U.chk) return;
    U.ask = !!r.puncte && !U.pts;
    const stop = Object.entries(r.oprite || {}).map(([k, why]) => `<li><b>${ACT_PIECE[k] || k}:</b> ${esc(why.join("; "))}</li>`).join("");
    $("#actOut").innerHTML = `<h3>Verificarea</h3>${actAskHtml(r.puncte)}${stop ? `<div class="notice bad"><b>Nu ies ca piese finale</b><ul>${stop}</ul>Până rezolvi, în arhivă intră doar variante marcate „PROVIZORIU”, care nu se depun.</div>` : ""}${Object.entries(ACT_LVL).map(([k, [cls, name]]) => { const l = r.rezultate.filter((x) => x.nivel === k && !(r.puncte && x.text === r.puncte)); return l.length ? `<div class="notice ${cls}"><b>${name} (${l.length})</b><ul>${l.map((x) => `<li><b>${esc(x.titlu)}:</b> ${esc(x.text)}</li>`).join("")}</ul></div>` : ""; }).join("")}
      <div class="notice"><b>Scopul propus în memoriu</b><br>${r.scop ? "Actualizarea documentației cadastrale și a cărții funciare " + esc(r.scop) + "." : "Alege ce se întâmplă cu construcțiile."}<br><br><b>De bifat în cerere</b><ul>${r.bife.map((x) => `<li>${esc(x)}</li>`).join("")}</ul></div>`;
    if (scroll) $("#actOut").scrollIntoView({ behavior: "smooth", block: "start" });
  } catch (e) { if (lot === U.lot && seq === U.chk) $("#actOut").innerHTML = `<div class="notice bad">${esc(e.message)}</div>`; } finally { if (go && (seq === U.chk || lot !== U.lot)) go.disabled = false; }
}
function actRedraw(d) {
  U.p = { ...U.p, ...d, contururi: U.p.contururi.map((c, i) => ({ ...c, rol: i === +d.teren && d.teren !== "" ? "teren" : "" })) };
  actForm();
}
const ACT_STAMP = { lipsa: "Memoriul, inventarele și carnetele au ieșit fără ștampilă: încarc-o din Setări → Ștampilă.", rol: "Memoriul, inventarele și carnetele au ieșit fără ștampilă: o pune doar un cont de administrator.", altul: "Memoriul, inventarele și carnetele au ieșit fără ștampilă: autorizația din formular nu e a ta." };
const ACT_PIECE = { cp: "CP-ul", dxf: "DXF-urile", word: "Memoriul și inventarele" };
async function actZip() {
  const d = actData(), b = $("#actZip"), lot = U.lot;
  if (U.ask && d.gen_dxf) {                                                // întâi răspunsul, apoi arhiva pornește singură
    U.zipLater = true; toast("Alege întâi dacă punctele măsurate se iau din carnete.");
    return $("#actPts")?.scrollIntoView({ behavior: "smooth", block: "center" });
  }
  U.zipLater = false;
  actKeep(d); b.disabled = true;
  try {
    const r = await fetch("/api/actualizare/zip", { method: "POST", headers: { "Content-Type": "application/json", "x-hub-request": "1" }, body: JSON.stringify({ fisiere: actSlim(), date: d }) });
    if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || "Piesele nu au putut fi făcute.");
    saveBlob(await r.blob(), `Actualizare IE ${d.ie || "imobil"}.zip`.replace(/[\\/:*?"<>|]/g, " "));
    if (lot !== U.lot) return;
    const stop = (r.headers.get("x-hub-provizoriu") || "").split(",").filter(Boolean);
    const bare = ACT_STAMP[r.headers.get("x-hub-stampila")];
    if (!stop.length && bare) toast(bare);
    if (stop.length) toast(`${stop.map((k) => ACT_PIECE[k] || k).join(", ")} din arhivă: doar variantă provizorie, nu se depune. Motivele sunt la verificare.`, true);
    actCheck();
  } catch (e) { if (lot === U.lot) toast(e.message, true); } finally { b.disabled = false; }
}
$("#actNewBtn").addEventListener("click", actReset);
$("#actDir").addEventListener("click", () => $("#actDirIn").click());
$("#actDirIn").addEventListener("change", (e) => { const l = [...e.target.files].map((f) => ({ path: f.webkitRelativePath || f.name, file: f })); e.target.value = ""; if (l.length) actFolder(l); });
$("#actPick").addEventListener("click", () => $("#actFile").click());
$("#actFile").addEventListener("change", (e) => { const l = [...e.target.files]; e.target.value = ""; if (l.length) actRead(l); });
for (const ev of ["dragover", "dragleave", "drop"]) $("#actDrop").addEventListener(ev, (e) => {
  e.preventDefault(); e.stopPropagation();
  $("#actDrop").classList.toggle("over", ev === "dragover");
  if (ev !== "drop" || !e.dataTransfer.files.length) return;
  const files = [...e.dataTransfer.files], dirs = [...e.dataTransfer.items].map((i) => i.webkitGetAsEntry?.()).filter((x) => x?.isDirectory);
  if (!dirs.length) return actRead(files);
  const out = [];
  (async () => { for (const d of dirs) await actWalk(d, "", out); await actFolder(out); })().catch(() => toast("Folderul nu a putut fi citit.", true));
});
$("#actFiles").addEventListener("click", (e) => { const i = e.target.dataset.rm; if (i === undefined) return; U.files.splice(+i, 1); actFiles(); actPropose(); });
$("#actOut").addEventListener("click", (e) => {
  if (!e.target.dataset.pts) return;
  const zip = U.zipLater;
  U.pts = e.target.dataset.pts; U.ask = U.zipLater = false;
  if (zip) actZip(); else actCheck();
});
$("#actForm").addEventListener("click", (e) => {
  if (e.target.closest("[data-new]")) return actReset();
  if (e.target.id === "actGo") { actKeep(actData()); return actCheck(true); }
  if (e.target.id === "actZip") return actZip();
  if (e.target.dataset.addci !== undefined) {
    const d = actData(), f = U.files.find((x) => x.tip === "ci" && x.nume === e.target.dataset.addci);
    if (!f) return;
    d.persoane.push({ ...Object.fromEntries(ACT_PERS.map(([k]) => [k, f[k] || ""])), tip_strada: f.tip_strada || "STR", fizica: true, pid: `p${++U.pid}`, ci: f.nume, nume: `${f.familie || f.persoana} ${f.prenume || ""}`.trim().toUpperCase() });
    U.ciFree = U.ciFree.filter((n) => n !== f.nume); U.touched.add("p:"); return actRedraw(d);
  }
  if (e.target.dataset.again !== undefined) return actAgain();
  if (e.target.dataset.linkci !== undefined) {                             // omul spune al cui e buletinul
    const d = actData(), o = d.persoane.find((x) => x.pid === e.target.dataset.to);
    if (!o) return;
    o.ci = e.target.dataset.linkci; delete U.ciAsk[o.ci]; U.touched.add("p:"); actRedraw(d); return actFillPers();
  }
  if (e.target.id === "actAddP" || e.target.dataset.delp !== undefined) {
    const d = actData();
    if (e.target.id === "actAddP") d.persoane.push({ fizica: true, nume: "", pid: `p${++U.pid}` }); else d.persoane.splice(+e.target.dataset.delp, 1);
    U.touched.add("p:"); return actRedraw(d);
  }
  const add = e.target.id === "actAdd", del = e.target.dataset.delb;
  if (!add && del === undefined) return;
  const d = actData(), land = +d.teren;
  if (del !== undefined) d.constructii.splice(+del, 1);
  else {
    const used = new Set(d.constructii.map((b) => +b.contur)), free = (c, k) => k !== land && !used.has(k);
    let i = U.p.contururi.findIndex((c, k) => free(c, k) && c.rol === "constructie");              // ramele planșei din PAD nu sunt construcții
    if (i < 0) i = U.p.contururi.findIndex((c, k) => free(c, k) && c.mp < (U.p.contururi[land]?.mp || Infinity));
    if (i < 0) return toast("Toate contururile din plan sunt deja folosite.", true);
    const nr = Math.max(0, ...d.constructii.map((b) => +b.nr || 0), ...d.vechi.map((o) => o.nr)) + 1;
    d.constructii.push({ nr, contur: i, destinatie: "", regim: "", desf: U.p.contururi[i].mp.toFixed(1), acte: false, mentiuni: "" });
  }
  U.touched.add("b:");
  actRedraw(d);
});
$("#actForm").addEventListener("focusout", () => { if (U.fillLater) setTimeout(() => { if (U.fillLater) { U.fillLater = false; actFill(); } }, 300); });
$("#actForm").addEventListener("input", (e) => {
  const x = e.target.dataset;
  if (x.a) U.touched.add("a:" + x.a); else if (x.g) U.touched.add("g:" + x.g); else if (x.v) U.touched.add("v:" + x.v); else if (x.k) U.touched.add("b:"); else if (x.pk) {
    U.touched.add("p:");
    const pid = e.target.closest("[data-pid]").dataset.pid;
    if (!U.man.has(pid)) U.man.set(pid, new Set());
    U.man.get(pid).add(x.pk);                                              // câmp al omului: nici golit nu se mai completează singur
  }
  if (x.a === "loc" || x.pk === "loc") actPlaces(e.target.value);
});
$("#actForm").addEventListener("change", (e) => {
  if (e.target.dataset.k === "acte") {                                     // la o clădire fără acte nu se trece valoarea de impozitare
    const i = e.target.closest("tr").querySelector("[data-k=impozit]"), on = e.target.checked;
    if (on) i.value ||= i.dataset.was || ""; else { i.dataset.was = i.value; i.value = ""; }
    i.disabled = !on; i.placeholder = on ? "din certificat" : "fără acte";
  }
  if (e.target.id === "actWho") {
    const o = U.p.persoane[+e.target.value];
    for (const k of ["nume", "localitate", "strada", "nr", "serie", "nrci", "cnp", "tel", "email"]) { $("#a_c_" + k).value = o[k] || ""; U.touched.add("a:c_" + k); }
    return;
  }
  if (e.target.dataset.line) {
    const l = $("#a_acte").value.split("\n"), i = +e.target.dataset.line;
    if (e.target.value) { l[i] = l[i].replace(/^Act( notarial)?(?= nr)/, e.target.value); $("#a_acte").value = l.join("\n"); U.touched.add("a:acte"); actKinds(); actCheck(); }
    return;
  }
  if (e.target.dataset.who) {
    const l = $("#a_acte").value.split("\n"), i = +e.target.dataset.who;
    if (e.target.value.trim()) { l[i] = `${l[i].trim().replace(/[\s–-]+$/, "")} – ${e.target.value.trim()}`; $("#a_acte").value = l.join("\n"); U.touched.add("a:acte"); actKinds(); actCheck(); }
    return;
  }
  if (e.target.dataset.a === "gen_cp") $("#actCp").hidden = !e.target.checked;
  if (e.target.dataset.a === "acte") actKinds();
  if (["releveu", "interior"].includes(e.target.dataset.a)) $("#actDisto").hidden = !$("[data-a=releveu]").checked && !$("[data-a=interior]").checked;
  if (e.target.dataset.a === "anexe") $("#actAnexe").hidden = !e.target.checked;
  if (e.target.matches("select, input[type=checkbox]")) actCheck();
});
