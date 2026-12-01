/* AtherCodeGit — إنشاء حساب */
UI.mount(null);

document.getElementById("regForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const f = e.target;
  const btn = document.getElementById("submitBtn");
  btn.disabled = true; btn.textContent = "جارٍ إنشاء الحساب…";
  try {
    await API.post("/users/register", {
      username: f.username.value.trim(),
      email: f.email.value.trim(),
      password: f.password.value,
      display_name: f.display_name.value.trim(),
    });
    UI.ok("تم إنشاء الحساب! سجّل الدخول الآن.");
    setTimeout(() => location.href = "login.html", 900);
  } catch (err) {
    UI.err(err);
  } finally {
    btn.disabled = false; btn.textContent = "إنشاء الحساب";
  }
});
