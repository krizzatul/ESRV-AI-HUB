document.getElementById("ochi").addEventListener("click", (e) => {
  const pw = document.getElementById("f").password, on = pw.type === "password";
  pw.type = on ? "text" : "password";
  e.currentTarget.setAttribute("aria-pressed", on);
  pw.focus();
});

document.getElementById("f").addEventListener("submit", async (e) => {
  e.preventDefault();
  const f = e.target, err = document.getElementById("err"), btn = f.querySelector(".auth-go");
  err.textContent = "";
  btn.disabled = true;
  try {
    const r = await fetch("/api/login", {
      method: "POST",
      headers: { "Content-Type": "application/json", "x-hub-request": "1" },
      body: JSON.stringify({ username: f.username.value, password: f.password.value, code: f.code.value }),
    });
    const d = await r.json().catch(() => ({}));
    if (r.ok && d.need_code) {       // doar în birou: parola e bună, contul are 2FA; câmpul apare pe aceeași pagină
      f.code.hidden = false; f.code.required = true;
      f.code.focus();
      return;
    }
    if (r.ok) {
      try { sessionStorage.setItem("hub_prev", JSON.stringify(d.previous || null)); } catch { /* fără stocare */ }
      location.href = "/";
      return;
    }
    err.textContent = d.detail || "Eroare la autentificare.";
    f.code.value = "";
  } catch {
    err.textContent = "Serverul nu răspunde.";
  } finally {
    btn.disabled = false;
  }
});
