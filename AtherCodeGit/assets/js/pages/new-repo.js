/* AtherCodeGit — إنشاء مستودع جديد: تحت حسابك أو إحدى منظماتك، مع اختيار قاعدة تخزين للمشرفين. */
(function () {
  if (!UI.requireAuth()) return;
  UI.mount("repos.html");
  const body = () => document.getElementById("pageBody");
  const params = new URLSearchParams(location.search);
  const presetOrg = params.get("org") || "";

  init();

  async function init() {
    body().innerHTML = UI.skeleton(4);
    /* منظماتي حيث أملك دور صائن أو أعلى */
    let orgOptions = [];
    try {
      const orgs = await API.get("/orgs");
      orgOptions = (orgs.results || orgs.orgs || orgs || []).map(o => ({ name: o.name, display_name: o.display_name || o.name }));
    } catch { /* بلا منظمات */ }

    /* قواعد التخزين (للمشرفين) */
    let backends = [];
    try {
      const pool = await API.get("/storage/pool");
      backends = (pool.backends || []).filter(b => b.is_active && !b.is_full);
    } catch { /* ليس مشرفاً */ }

    body().innerHTML = `
      <div class="narrow" style="max-width:720px; margin:0 auto;">
        <div class="page-head">
          <div><h1>${ICON("repo", 22)} مستودع جديد</h1><p>يُهيّأ مستودع Git حقيقي فور الإنشاء — استنسخه وادفع إليه مباشرة</p></div>
        </div>
        <div class="card pad-lg">
          <form id="newRepoForm">
            <label class="field"><span>المالك</span>
              <select name="org">
                <option value="">${UI.esc(API.Store.user?.display_name || API.Store.user?.username || "")} — حسابي</option>
                ${orgOptions.map(o => `<option value="${UI.esc(o.name)}" ${o.name === presetOrg ? "selected" : ""}>${UI.esc(o.display_name)} — منظمة</option>`).join("")}
              </select></label>
            <label class="field"><span>اسم المستودع</span>
              <input name="name" required pattern="[A-Za-z0-9][A-Za-z0-9_.\\-]{0,99}" placeholder="my-awesome-project">
              <div class="hint">حروف لاتينية وأرقام وشرطات فقط — سيصبح رابط الاستنساخ <span class="mono">/git/&lt;مالك&gt;/&lt;الاسم&gt;.git</span></div></label>
            <label class="field"><span>الوصف (اختياري)</span>
              <textarea name="description" rows="3" placeholder="ماذا يفعل هذا المشروع؟"></textarea></label>
            <div class="form-row">
              <label class="field"><span>الظهور</span>
                <select name="visibility">
                  <option value="public">عام — الجميع يستطيع الاستنساخ</option>
                  <option value="internal">داخلي — المسجلون فقط</option>
                  <option value="private">خاص — أنا والمتعاونون فقط</option>
                </select></label>
              <label class="field"><span>الفرع الافتراضي</span><input name="default_branch" value="main"></label>
            </div>
            <label class="field"><span>الموضوعات (اختياري — فواصل)</span>
              <input name="topics" placeholder="api, storage, python"></label>
            ${backends.length ? `
            <label class="field"><span>قاعدة التخزين الرئيسية (للمشرفين — اختياري)</span>
              <select name="storage_backend">
                <option value="">اختيار تلقائي (توزيع التجمع الذكي)</option>
                ${backends.map(b => `<option value="${b.id}">${UI.esc(b.name)} (${UI.esc(b.engine)}) — متبقي ${UI.bytes(b.free_bytes)}</option>`).join("")}
              </select>
              <div class="hint">عند امتلائها يتوزع الباقي على بقية قواعد التجمع تلقائياً</div></label>` : ""}
            <div class="actions" style="justify-content:flex-start;">
              <button class="btn primary lg">${ICON("plus", 15)} إنشاء المستودع</button>
              <a class="btn ghost" href="repos.html">إلغاء</a>
            </div>
          </form>
        </div>
      </div>`;

    body().querySelector("#newRepoForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      const f = e.target;
      const payload = {
        name: f.name.value.trim(), description: f.description.value.trim(),
        visibility: f.visibility.value, default_branch: f.default_branch.value.trim() || "main",
        topics: f.topics.value.split(",").map(s => s.trim()).filter(Boolean),
      };
      if (f.org && f.org.value) payload.org = f.org.value;
      if (f.storage_backend && f.storage_backend.value) payload.storage_backend = f.storage_backend.value;
      const btn = f.querySelector("button[type=submit], button.primary");
      btn.disabled = true;
      try {
        const repo = await API.post("/repos", payload);
        UI.ok("تم إنشاء المستودع!");
        setTimeout(() => location.href = "repo.html?repo=" + encodeURIComponent(repo.full_name), 600);
      } catch (err) { UI.err(err); btn.disabled = false; }
    });
  }
})();
