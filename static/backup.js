// eSurvey AI Hub — copia de siguranță (Administrare → Setări → Copie de siguranță)
const BAK = "/api/admin/backup";
const gb = (n) => (n >= 1024 ** 3 ? (n / 1024 ** 3).toFixed(1) + " GB" : n >= 1024 ** 2 ? (n / 1024 ** 2).toFixed(1) + " MB" : Math.max(1, Math.round(n / 1024)) + " KB").replace(".", ",");
const when = (t) => new Date(t).toLocaleString("ro-RO", { dateStyle: "medium", timeStyle: "short" });
const isNet = (p) => /^[\\/]{2}/.test(p.trim());

function showBackupAlert(text) {
  const b = $("#bakBanner");
  b.hidden = !text;
  b.innerHTML = text ? `${esc(text)} <button data-x="bak">Deschide copia de siguranță</button>` : "";
  $("#adminBtn").classList.toggle("alert", !!text);
}
$("#bakBanner").addEventListener("click", (e) => { if (e.target.dataset.x) openAdmin("settings", "bak"); });

async function admBackup(el) {
  el.innerHTML = `<p class="muted">Se încarcă…</p>`;
  let st;
  try { st = await api(BAK); } catch (e) { el.innerHTML = `<div class="notice">${esc(e.message)}</div>`; return; }
  const c = st.cfg;
  el.innerHTML = `
    <div id="bkState"></div>
    <div class="grid2">
      <div class="form-row"><label class="check"><input type="checkbox" id="bkOn" ${c.enabled || !c.dest ? "checked" : ""}> Fă o copie în fiecare zi</label></div>
      <div class="form-row two"><div><label for="bkTime">La ora</label><input id="bkTime" type="time" value="${esc(c.time)}"></div>
        <div><label for="bkKeep">Copii păstrate</label><input id="bkKeep" type="number" min="1" max="365" value="${c.keep}"></div></div>
    </div>
    <div class="form-row"><label for="bkDest">Dosarul copiilor, pe server sau pe NAS</label><span class="pick"><input id="bkDest" spellcheck="false" placeholder="E:\\Copii AI Hub   sau   \\\\nas\\copii\\hub" value="${esc(c.dest)}"><button id="bkPick">Răsfoiește</button></span>
      <small class="muted">Alege alt disc decât cel cu datele, ideal un NAS. La salvare, Hub-ul verifică pe loc dacă poate scrie acolo.</small></div>
    <div class="grid2" id="bkNas" hidden>
      <div class="form-row"><label for="bkUser">Utilizator de pe NAS</label><input id="bkUser" autocomplete="off" spellcheck="false" value="${esc(c.nas_user)}"></div>
      <div class="form-row"><label for="bkNasPw">Parola lui</label><input id="bkNasPw" type="password" autocomplete="new-password" placeholder="${c.has_nas_password ? "salvată; scrie doar ca să o schimbi" : ""}"></div>
    </div>
    <div class="grid2">
      <div class="form-row"><label for="bkPw">Parola copiilor (minim 12 caractere)</label><input id="bkPw" type="password" autocomplete="new-password" placeholder="${c.has_passphrase ? "salvată; scrie doar ca să o schimbi" : ""}"></div>
      <div class="form-row"><label for="bkPw2">Repetă parola</label><input id="bkPw2" type="password" autocomplete="new-password"></div>
    </div>
    <p class="muted" style="margin-top:0"><b>Notează parola în afara serverului.</b> Fără ea, copiile nu pot fi deschise de nimeni. Dacă o schimbi, copiile mai vechi se deschid cu parola de atunci.</p>
    <p class="acts"><button class="primary" id="bkSave">Salvează</button> <button id="bkRun" ${c.dest && c.has_passphrase ? "" : "disabled"}>Fă o copie acum</button></p>
    <h4>Copii existente</h4>
    <div id="bkList"><p class="muted">${c.dest ? "Se citește dosarul…" : "Încă nu e ales un dosar."}</p></div>
    <p><button id="bkOther">Restaurează din alt dosar</button></p>
    <div id="bkAside"></div>
    <h4>Ultimele rulări</h4>
    <div id="bkHist"></div>`;
  const nas = () => { $("#bkNas", el).hidden = !isNet($("#bkDest", el).value); };
  $("#bkDest", el).addEventListener("input", nas); nas();

  $("#bkPick", el).addEventListener("click", () => pickFolder($("#bkDest", el), $("#bkUser", el), $("#bkNasPw", el)));

  let was = null;
  const paint = () => {
    const s = st.state, ok = st.last_ok, pct = s.total ? Math.floor(100 * s.done / s.total) : null;
    $("#bkState", el).innerHTML = s.running
      ? `<div class="notice info" role="status">${s.what === "restaurare" ? "Se restaurează" : "Se face o copie"}: ${esc(s.step.toLowerCase())}${pct === null ? "…" : ` ${pct}% din ${gb(s.total)}`}<progress ${pct === null ? "" : `value="${pct}" max="100"`}></progress></div>`
      : st.alert ? `<div class="notice bad" role="alert">${esc(st.alert)}</div>`
      : ok ? `<div class="notice ok">Ultima copie reușită: <b>${esc(when(ok.time))}</b>, ${gb(ok.size)}, recitită și verificată.${ok.note ? `<br>${esc(ok.note)}` : ""}${c.enabled ? "" : " Copia zilnică e oprită."}</div>`
      : `<div class="notice">Nu există încă nicio copie de siguranță.</div>`;
    if (!s.running) $("#bkRun", el).disabled = !(c.dest && c.has_passphrase); else $("#bkRun", el).disabled = true;
    $("#bkHist", el).innerHTML = st.history.length ? `<table class="list"><tbody>${st.history.map((h) => `<tr style="${h.status === "error" ? "color:var(--bad)" : ""}"><td>${esc(when(h.time))}</td>
      <td>${h.kind === "restaurare" ? "Restaurare" : h.trigger === "manual" ? "Copie manuală" : "Copie zilnică"}</td><td>${h.status === "ok" ? `Reușită${h.size ? ", " + gb(h.size) : ""}${h.note ? "<br>" + esc(h.note) : ""}` : h.status === "running" ? "În lucru" : "Eșuată: " + esc(h.error)}</td></tr>`).join("")}</tbody></table>` : `<p class="muted">Nimic încă.</p>`;
    $("#bkAside", el).innerHTML = st.aside ? `<div class="notice">Datele dinainte de ultima restaurare sunt păstrate în dosarul „inainte_de_restaurare” și ocupă loc. <button id="bkAsideDel">Șterge-le</button></div>` : "";
  };
  const list = async () => {
    const box = $("#bkList", el);
    if (!c.dest) return;
    try {
      const r = await post(BAK + "/copies", {});
      box.innerHTML = (r.same_disk ? `<div class="notice">Copiile stau pe același disc cu datele. Dacă discul se strică, se pierd amândouă.</div>` : "") + copiesTable(r.copies) + `<p class="muted">${gb(r.free)} liberi în dosarul copiilor.</p>`;
    } catch (e) { box.innerHTML = `<div class="notice bad">${esc(e.message)}</div>`; }
  };
  // Cât rulează ceva, starea se cere la fiecare secundă; se oprește când pagina se închide.
  const follow = async () => {
    while (el.isConnected) {
      let r;
      try { r = await fetch(BAK, { headers: { "x-hub-request": "1" } }); } catch { r = null; }
      if (r && r.status === 401 && was === "restaurare") return restored();
      if (r && r.status === 401) { location.href = "/login"; return; }
      if (r && r.ok) {
        st = await r.json();
        paint();
        if (!st.state.running) {
          const last = st.history[0];
          if (was) toast(last?.status === "ok" ? "Copia e gata și verificată." : last?.error || "Nu a reușit.", last?.status !== "ok");
          was = null;
          showBackupAlert(st.alert);
          return list();
        }
        was = st.state.what;
      }
      await new Promise((ok) => setTimeout(ok, 1000));
    }
  };
  paint(); list();
  if (st.state.running) follow();

  $("#bkSave", el).addEventListener("click", async (e) => {
    if ($("#bkPw", el).value !== $("#bkPw2", el).value) return toast("Parolele copiilor nu coincid.", true);
    const code = await askCode("Schimbi unde și cum se salvează datele Hub-ului.");
    if (code === null) return;
    e.target.disabled = true; e.target.textContent = "Verific dosarul…";
    try {
      await post(BAK, { enabled: $("#bkOn", el).checked, time: $("#bkTime", el).value, keep: +$("#bkKeep", el).value, dest: $("#bkDest", el).value,
        nas_user: $("#bkUser", el).value, nas_password: $("#bkNasPw", el).value, passphrase: $("#bkPw", el).value, code });
      toast("Salvat. Hub-ul poate scrie în dosarul ales.");
      admBackup(el);
    } catch (err) { toast(err.message, true); $("#bkState", el).innerHTML = `<div class="notice bad" role="alert">${esc(err.message)}</div>`; $("#bkState", el).scrollIntoView({ block: "nearest" }); }
    e.target.disabled = false; e.target.textContent = "Salvează";
  });
  $("#bkRun", el).addEventListener("click", async (e) => {
    e.target.disabled = true;
    try { await post(BAK + "/run", {}); was = "copie"; follow(); } catch (err) { toast(err.message, true); e.target.disabled = false; }
  });
  $("#bkOther", el).addEventListener("click", () => otherFolder((src) => { was = "restaurare"; follow(); return src; }));
  $("#bkList", el).addEventListener("click", (e) => { if (e.target.dataset.copy) askRestore(e.target.dataset.copy, {}, () => { was = "restaurare"; follow(); }); });
  $("#bkAside", el).addEventListener("click", async (e) => {
    if (e.target.id !== "bkAsideDel") return;
    const ok = await confirmBox("Ștergi definitiv datele dinainte de ultima restaurare. Fă asta doar după ce ai verificat că totul e la loc.", "Șterge");
    if (!ok) return;
    try { await api(BAK + "/aside", { method: "DELETE" }); toast("Șterse."); admBackup(el); } catch (err) { toast(err.message, true); }
  });
}

function copiesTable(rows) {
  return rows.length ? `<table class="list"><tbody>${rows.map((r) => `<tr><td>${esc(when(r.created))}</td><td>${gb(r.size)}</td><td class="act"><button data-copy="${esc(r.name)}">Restaurează</button></td></tr>`).join("")}</tbody></table>`
    : `<p class="muted">Nicio copie în acest dosar.</p>`;
}

function confirmBox(text, yes) {
  return new Promise((res) => {
    const m = modal("Confirmare", `<p style="margin-top:0">${esc(text)}</p>`, `<button data-x="no">Anulează</button><button class="danger" data-x="yes">${esc(yes)}</button>`);
    m.addEventListener("click", (e) => { if (e.target.dataset.x) { m.remove(); res(e.target.dataset.x === "yes"); } });
  });
}

function restored() {
  modal("Restaurare terminată", `<p style="margin-top:0">Datele din copie sunt la loc. Toate sesiunile s-au închis: intră din nou, cu un cont și o parolă <b>din copie</b>.</p>`,
    `<button class="primary" data-x="go">Autentificare</button>`, "", true).addEventListener("click", (e) => { if (e.target.dataset.x) location.href = "/login"; });
}

// Pe o instalare nouă: copiile sunt într-un dosar care nu e încă în setări.
function otherFolder(started) {
  const m = modal("Restaurează din alt dosar", `
    <div class="form-row"><label for="ofDest">Dosarul în care sunt copiile</label><span class="pick"><input id="ofDest" spellcheck="false" placeholder="E:\\Copii AI Hub   sau   \\\\nas\\copii\\hub"><button data-x="pick">Răsfoiește</button></span></div>
    <div class="grid2" id="ofNas" hidden><div class="form-row"><label for="ofUser">Utilizator de pe NAS</label><input id="ofUser" autocomplete="off"></div>
      <div class="form-row"><label for="ofPw">Parola lui</label><input id="ofPw" type="password" autocomplete="new-password"></div></div>
    <div id="ofList" aria-live="polite"></div>`, `<button data-x="no">Închide</button><button class="primary" data-x="find">Caută copii</button>`);
  const src = () => ({ dest: $("#ofDest", m).value, nas_user: $("#ofUser", m).value, nas_password: $("#ofPw", m).value });
  $("#ofDest", m).addEventListener("input", () => { $("#ofNas", m).hidden = !isNet($("#ofDest", m).value); });
  $("#ofDest", m).focus();
  m.addEventListener("click", async (e) => {
    const t = e.target;
    if (t.dataset.x === "no") m.remove();
    if (t.dataset.x === "pick") pickFolder($("#ofDest", m), $("#ofUser", m), $("#ofPw", m));
    if (t.dataset.copy) askRestore(t.dataset.copy, src(), () => { m.remove(); started(); });
    if (t.dataset.x === "find") {
      t.disabled = true; $("#ofList", m).innerHTML = `<p class="muted">Caut…</p>`;
      try { $("#ofList", m).innerHTML = copiesTable((await post(BAK + "/copies", src())).copies); }
      catch (err) { $("#ofList", m).innerHTML = `<div class="notice bad">${esc(err.message)}</div>`; }
      t.disabled = false;
    }
  });
}

function askRestore(name, src, started) {
  const own = !src.dest;
  const m = modal("Restaurează copia", `<div class="form-row"><label for="rsPw">Parola copiei</label><input id="rsPw" type="password" autocomplete="off" placeholder="${own ? "gol = parola din setări" : ""}"></div><div id="rsInfo" aria-live="polite"></div>`,
    `<button data-x="no">Anulează</button><button class="primary" data-x="look">Deschide copia</button>`);
  const body = () => ({ ...src, name, passphrase: $("#rsPw", m).value });
  $("#rsPw", m).focus();
  m.addEventListener("click", async (e) => {
    const x = e.target.dataset.x;
    if (x === "no") m.remove();
    if (x === "look") {
      e.target.disabled = true; $("#rsInfo", m).innerHTML = `<p class="muted">Deschid copia…</p>`;
      try {
        const r = await post(BAK + "/inspect", body());
        $("#rsInfo", m).innerHTML = `<p>Copie din <b>${esc(when(r.created))}</b>, de pe serverul ${esc(r.host)}, Hub ${esc(r.hub_version)}: ${r.chats} conversații, ${r.docs} documente, ${gb(r.size)}.<br>
          Conturi: ${Object.entries(r.accounts).map(([u, v]) => esc(u) + (v === "admin" ? " (administrator)" : "")).join(", ")}.</p>
          <div class="notice bad">Conturile, conversațiile, documentele, șabloanele și setările de acum sunt <b>înlocuite</b> cu cele din copie. Toți utilizatorii sunt deconectați, iar răspunsurile în curs se opresc. Adresa și portul Hub-ului rămân cele de acum. Datele actuale se păstrează alături, până le ștergi.</div>`;
        $("#rsPw", m).disabled = true;
        e.target.dataset.x = "go"; e.target.className = "danger"; e.target.textContent = "Înlocuiește datele";
      } catch (err) { $("#rsInfo", m).innerHTML = `<div class="notice bad">${esc(err.message)}</div>`; }
      e.target.disabled = false;
    }
    if (x === "go") {
      const code = await askCode("Înlocuiești toate datele Hub-ului cu cele din copie.");
      if (code === null) return;
      e.target.disabled = true;
      try { await post(BAK + "/restore", { ...body(), code }); m.remove(); started(); }
      catch (err) { toast(err.message, true); e.target.disabled = false; }
    }
  });
}

// Dosarele serverului (nu ale calculatorului din fața ta), așa cum le vede Hub-ul. Completează câmpurile formularului.
function pickFolder(dest, user, pw) {
  const m = modal("Alege dosarul", `
    <p class="muted" style="margin-top:0">Vezi discurile <b>serverului</b>. Pentru NAS, scrie sus \\\\nume-nas\\partajare și apasă Deschide.</p>
    <div class="form-row"><span class="pick"><input id="pfPath" spellcheck="false" aria-label="Calea" value="${esc(dest.value)}"><button data-x="open">Deschide</button></span></div>
    <div class="grid2" id="pfNas" hidden><div class="form-row"><label for="pfUser">Utilizator de pe NAS</label><input id="pfUser" autocomplete="off" spellcheck="false" value="${esc(user.value)}"></div>
      <div class="form-row"><label for="pfPw">Parola lui</label><input id="pfPw" type="password" autocomplete="new-password" placeholder="${esc(pw.placeholder)}"></div></div>
    <div id="pfErr" aria-live="polite"></div>
    <div class="folders" id="pfList"></div>`,
  `<button data-x="new" style="margin-right:auto" disabled>Dosar nou</button><button data-x="no">Anulează</button><button class="primary" data-x="ok" disabled>Alege acest dosar</button>`);
  const inp = $("#pfPath", m), ok = $("[data-x=ok]", m), mk = $("[data-x=new]", m);
  $("#pfPw", m).value = pw.value;
  let cur = "", asked = 0;
  const nas = () => { $("#pfNas", m).hidden = !isNet(inp.value); };
  const go = async (path, extra = {}) => {
    const mine = ++asked;
    $("#pfErr", m).innerHTML = "";
    ok.disabled = mk.disabled = true;
    $("#pfList", m).innerHTML = `<p class="muted">Se deschide…</p>`;
    try {
      const r = await post(BAK + "/browse", { dest: path, nas_user: $("#pfUser", m).value, nas_password: $("#pfPw", m).value, ...extra });
      if (mine !== asked) return;
      cur = r.path; inp.value = cur; ok.disabled = mk.disabled = !cur;
      const row = (p, name, label = "") => `<button data-go="${esc(p)}"><span>${esc(name)}</span><small class="muted">${esc(label)}</small></button>`;
      $("#pfList", m).innerHTML = (r.parent === null ? "" : row(r.parent, r.parent ? "↑ Un nivel mai sus" : "↑ Discurile serverului")) + r.folders.map((f) => row(f.path, f.name, f.label)).join("")
        + (r.copies ? `<p class="muted">Aici ${r.copies === 1 ? "e o copie" : `sunt ${r.copies} copii`} AI Hub.</p>` : cur && !r.folders.length ? `<p class="muted">Niciun dosar aici.</p>` : "");
    } catch (e) {
      if (mine !== asked) return;
      $("#pfErr", m).innerHTML = `<div class="notice bad">${esc(e.message)}</div>`;
      $("#pfList", m).innerHTML = `<button data-go="">↑ Discurile serverului</button>${cur && cur !== path ? `<button data-go="${esc(cur)}">Înapoi la ${esc(cur)}</button>` : ""}`;
    }
    nas();
  };
  inp.addEventListener("input", () => { nas(); ok.disabled = mk.disabled = true; });
  m.addEventListener("keydown", (e) => { if (e.key === "Enter" && e.target.tagName === "INPUT") go(inp.value); });
  m.addEventListener("click", async (e) => {
    const g = e.target.closest("[data-go]"), x = e.target.dataset.x;
    if (g) go(g.dataset.go);
    if (x === "no") m.remove();
    if (x === "open") go(inp.value);
    if (x === "new") {
      const q = modal("Dosar nou", `<div class="form-row"><label for="nfName">Numele dosarului</label><input id="nfName" value="Copii AI Hub"></div>`, `<button data-x="no">Anulează</button><button class="primary" data-x="yes">Creează</button>`);
      $("#nfName", q).select();
      const name = await new Promise((res) => {
        q.addEventListener("keydown", (ev) => { if (ev.key === "Enter") { ev.preventDefault(); res($("#nfName", q).value); } });
        q.addEventListener("click", (ev) => { if (ev.target.dataset.x) res(ev.target.dataset.x === "yes" ? $("#nfName", q).value : ""); });
      });
      q.remove();
      if (name.trim()) go(cur, { new: name });
    }
    if (x === "ok") {
      dest.value = cur;
      if (isNet(cur)) { user.value = $("#pfUser", m).value; pw.value = $("#pfPw", m).value; }
      dest.dispatchEvent(new Event("input"));
      m.remove();
    }
  });
  go(dest.value);
}
