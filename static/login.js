document.getElementById("f").addEventListener("submit", async (e) => {
  e.preventDefault();
  const f = e.target, err = document.getElementById("err"), btn = f.querySelector("button");
  err.textContent = "";
  btn.disabled = true;
  try {
    const r = await fetch("/api/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ username: f.username.value, password: f.password.value, code: f.code.value }),
    });
    const d = await r.json().catch(() => ({}));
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
