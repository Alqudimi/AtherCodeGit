/* AtherCodeGit — الملف الشخصي: بيانات، كلمة مرور، TOTP، توكنات، SSH */
if (UI.requireAuth()) { UI.mount("profile.html"); init(); }

async function init() {
  await loadProfile();
  loadTokens();
  loadSSH();
  loadTOTP();
}

async function loadProfile() {
  const u = await API.get("/user");
  const f = document.getElementById("profileForm");
  document.getElementById("pUsername").value = u.username;
  document.getElementById("pEmail").value = u.email;
  f.display_name.value = u.display_name || "";
  f.bio.value = u.bio || "";
  f.location.value = u.location || "";
  f.website.value = u.website || "";
  f.addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      const updated = await API.patch("/user", {
        display_name: f.display_name.value, bio: f.bio.value,
        location: f.location.value, website: f.website.value,
      });
      API.Store.user = updated; UI.ok("حُفظ الملف الشخصي"); UI.mount("profile.html");
    } catch (err) { UI.err(err); }
  });
  document.getElementById("pwForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    try { await API.post("/user/password", { current_password: e.target.current_password.value, new_password: e.target.new_password.value }); UI.ok("غُيّرت كلمة المرور"); e.target.reset(); }
    catch (err) { UI.err(err); }
  });
}

/* ---------- TOTP ---------- */
async function loadTOTP() {
  const u = await API.get("/user");
  document.getElementById("totpBox").innerHTML = `
    <p class="muted">${u.totp_enabled ? "TOTP مفعّل لحسابك." : "تفعيلها يطلب رمزاً من تطبيق المصادقة عند كل دخول."}</p>
    <button class="btn ${u.totp_enabled ? "danger" : ""}" id="totpSetupBtn">${u.totp_enabled ? "إعادة الإعداد/التعطيل" : "إعداد TOTP"}</button>`;
  document.getElementById("totpSetupBtn").addEventListener("click", async () => {
    try {
      const s = await API.post("/user/totp/setup", {});
      const m = UI.modal(`
        <h3>إعداد المصادقة الثنائية</h3>
        <p class="muted">أضف هذا السر إلى تطبيق المصادقة (Google Authenticator وغيره):</p>
        <pre class="codeblock" style="text-align:center; font-size:1.1rem;">${UI.esc(s.secret)}</pre>
        <p class="muted" style="word-break:break-all; direction:ltr; font-size:.78rem;">${UI.esc(s.provisioning_uri)}</p>
        <form id="totpVerify">
          <label class="field"><span>أدخل الرمز الظاهر في التطبيق</span>
            <input name="code" inputmode="numeric" maxlength="6" required></label>
          <div class="actions">
            <button type="button" class="btn ghost" data-close>إلغاء</button>
            <button class="btn primary">تفعيل</button></div>
        </form>`);
      m.el.querySelector("#totpVerify").addEventListener("submit", async (e) => {
        e.preventDefault();
        try {
          await API.post("/user/totp/verify", { code: e.target.code.value.trim(), enable: true });
          UI.ok("تم تفعيل TOTP"); m.close(); loadTOTP();
        } catch (err) { UI.err(err); }
      });
    } catch (err) { UI.err(err); }
  });
}

/* ---------- التوكنات ---------- */
async function loadTokens() {
  const list = document.getElementById("tokenList");
  try {
    const tokens = await API.get("/user/tokens");
    const rows = tokens.results || tokens || [];
    list.innerHTML = rows.map(t => `
      <div class="row-item">${ICON("token", 16)}
        <div class="grow"><b>${UI.esc(t.name)}</b>
          <div class="sub mono">${UI.esc((t.token_prefix || t.prefix || "gft_") + "…")} · ${t.scopes?.join(", ") || ""}</div></div>
        <span class="muted">${UI.date(t.created_at)}</span>
        <button class="btn sm danger" data-revoke="${t.id}">إبطال</button>
      </div>`).join("") || UI.empty("token", "لا توكنات نشطة");
    list.querySelectorAll("[data-revoke]").forEach(b => b.addEventListener("click", async () => {
      if (!confirm("إبطال التوكن؟ من يستخدمه سيُمنح فوراً.")) return;
      try { await API.del(`/user/tokens/${b.dataset.revoke}`); UI.ok("أُبطل التوكن"); loadTokens(); }
      catch (e) { UI.err(e); }
    }));
  } catch (e) { list.innerHTML = UI.empty("warn", e.message); }
}

document.getElementById("newTokenBtn").innerHTML = ICON("plus", 14) + " توكن جديد";
document.getElementById("newTokenBtn").addEventListener("click", () => {
  const m = UI.modal(`
    <h3>توكن وصول جديد</h3>
    <form id="tkForm">
      <label class="field"><span>الاسم</span><input name="name" required placeholder="جهاز العمل"></label>
      <label class="field"><span>النطاقات</span>
        <div style="display:grid; grid-template-columns:1fr 1fr; gap:6px; font-size:.9rem;">
          ${["repo", "issues", "pulls", "ci", "admin:org", "admin"].map(s =>
            `<label><input type="checkbox" name="scope" value="${s}" ${["repo", "issues", "pulls"].includes(s) ? "checked" : ""}> ${s}</label>`).join("")}
        </div></label>
      <div class="actions"><button type="button" class="btn ghost" data-close>إلغاء</button>
        <button class="btn primary">إنشاء</button></div>
    </form>`);
  m.el.querySelector("#tkForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const scopes = [...e.target.querySelectorAll("input[name=scope]:checked")].map(i => i.value);
    try {
      const r = await API.post("/user/tokens", { name: e.target.name.value.trim(), scopes });
      m.close();
      const done = UI.modal(`
        <h3>احفظ التوكن الآن</h3>
        <pre class="codeblock" style="font-size:1rem;">${UI.esc(r.token)}</pre>
        <p class="muted">يظهر مرة واحدة فقط — يُخزَّن هش SHA-256 في الخادم.</p>
        <div class="actions"><button class="btn primary" data-close>حفظته</button></div>`);
      done.el.querySelector("[data-close]").addEventListener("click", loadTokens);
    } catch (err) { UI.err(err); }
  });
});

/* ---------- SSH ---------- */
async function loadSSH() {
  const list = document.getElementById("sshList");
  try {
    const keys = await API.get("/user/ssh-keys");
    const rows = keys.results || keys || [];
    list.innerHTML = rows.map(k => `
      <div class="row-item">${ICON("key", 16)}
        <div class="grow"><b>${UI.esc(k.name)}</b>
          <div class="sub mono" style="word-break:break-all;">${UI.esc(k.fingerprint)}</div></div>
        <button class="btn sm danger" data-del="${k.id}">حذف</button>
      </div>`).join("") || UI.empty("key", "لا مفاتيح SSH");
    list.querySelectorAll("[data-del]").forEach(b => b.addEventListener("click", async () => {
      try { await API.del(`/user/ssh-keys/${b.dataset.del}`); UI.ok("حُذف المفتاح"); loadSSH(); }
      catch (e) { UI.err(e); }
    }));
  } catch (e) { list.innerHTML = UI.empty("warn", e.message); }
}

document.getElementById("newSSHBtn").innerHTML = ICON("plus", 14) + " إضافة مفتاح";
document.getElementById("newSSHBtn").addEventListener("click", () => {
  const m = UI.modal(`
    <h3>مفتاح SSH عمومي</h3>
    <form id="sshForm">
      <label class="field"><span>الاسم</span><input name="name" required placeholder="laptop-work"></label>
      <label class="field"><span>المحتوى (ssh-ed25519 AAAA…)</span>
        <textarea name="key_data" required class="mono" style="min-height:90px;"></textarea></label>
      <div class="actions"><button type="button" class="btn ghost" data-close>إلغاء</button>
        <button class="btn primary">إضافة</button></div>
    </form>`);
  m.el.querySelector("#sshForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      await API.post("/user/ssh-keys", { name: e.target.name.value.trim(), key_data: e.target.key_data.value.trim() });
      UI.ok("أُضيف المفتاح"); m.close(); loadSSH();
    } catch (err) { UI.err(err); }
  });
});
