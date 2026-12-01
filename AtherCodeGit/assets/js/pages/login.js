/* AtherCodeGit — صفحة تسجيل الدخول */
UI.mount(null);
if (API.Store.token) location.href = "dashboard.html";

document.getElementById("loginForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const f = e.target;
  const btn = document.getElementById("submitBtn");
  btn.disabled = true; btn.textContent = "جارٍ الدخول…";
  try {
    const payload = { username: f.username.value.trim(), password: f.password.value };
    const otp = f.otp ? f.otp.value.trim() : "";
    if (otp) payload.otp = otp;
    const data = await API.post("/users/login", payload);
    API.Store.token = data.token;
    API.Store.user = data.user;
    UI.ok("أهلاً بعودتك " + (data.user.display_name || data.user.username));
    const next = new URLSearchParams(location.search).get("next");
    setTimeout(() => location.href = next || "dashboard.html", 500);
  } catch (err) {
    if (String(err.message).includes("TOTP") || err.status === 400) {
      document.getElementById("otpField").style.display = "";
    }
    UI.err(err);
  } finally {
    btn.disabled = false; btn.textContent = "دخول";
  }
});
