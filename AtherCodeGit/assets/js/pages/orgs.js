/* AtherCodeGit — صفحة المنظمات: قائمة منظماتي + إنشاء منظمة جديدة. */
(function () {
  if (!UI.requireAuth()) return;
  UI.mount("orgs.html");
  const body = () => document.getElementById("pageBody");

  init();

  async function init() {
    body().innerHTML = UI.skeleton(4);
    try {
      const data = await API.get("/orgs");
      const orgs = data.results || data.orgs || data || [];
      body().innerHTML = `
        <div class="page-head">
          <div><h1>المنظمات</h1><p>اجمع المستودعات والفرق تحت مظلة واحدة بأدوار متدرجة</p></div>
          <button class="btn primary" id="newOrgBtn">${ICON("plus", 14)} منظمة جديدة</button>
        </div>
        <div class="grid cols-3">
          ${orgs.map(o => `
            <a class="card hoverable" style="color:var(--text); display:flex; flex-direction:column; gap:8px;" href="org.html?name=${encodeURIComponent(o.name)}">
              <div class="row-item">
                ${UI.avatar(o.display_name || o.name, "org")}
                <div><b style="font-size:1.05rem;">${UI.esc(o.display_name || o.name)}</b>
                  <div class="muted mono" style="font-size:.82rem;">@${UI.esc(o.name)}</div></div>
              </div>
              ${o.description ? `<p class="muted" style="margin:0; font-size:.88rem;">${UI.esc(o.description.slice(0, 110))}</p>` : ""}
            </a>`).join("") || UI.blankslate("org", "لا منظمات بعد", "أنشئ منظمة لجمع مستودعات فريقك.", `<button class="btn primary" id="emptyNewOrg">${ICON("plus", 14)} إنشاء منظمة</button>`)}
        </div>`;
      document.getElementById("newOrgBtn")?.addEventListener("click", openNewOrg);
      document.getElementById("emptyNewOrg")?.addEventListener("click", openNewOrg);
    } catch (e) { body().innerHTML = UI.empty("warn", e.message); }
  }

  function openNewOrg() {
    const m = UI.modal(`
      <h3>${ICON("org", 17)} منظمة جديدة</h3>
      <form id="newOrgForm">
        <label class="field"><span>المعرّف (لاتيني، يظهر في الروابط)</span>
          <input name="name" required pattern="[A-Za-z0-9][A-Za-z0-9_.\\-]{1,38}" placeholder="ather-labs">
          <div class="hint">سيصبح رابط المنظمة: user.html-style @${UI.esc(API.Store.user?.username || "")} → <span class="mono">@المعرّف</span></div></label>
        <label class="field"><span>الاسم الظاهر</span><input name="display_name" placeholder="Ather Labs"></label>
        <label class="field"><span>الوصف</span><textarea name="description" rows="3"></textarea></label>
        <label class="field"><span>الظهور</span>
          <select name="visibility"><option value="public">عام</option><option value="private">خاص</option></select></label>
        <div class="actions">
          <button type="button" class="btn ghost" data-close>إلغاء</button>
          <button class="btn primary">${ICON("plus", 14)} إنشاء</button>
        </div>
      </form>`);
    m.el.querySelector("#newOrgForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      const f = e.target;
      try {
        const org = await API.post("/orgs", {
          name: f.name.value.trim(), display_name: f.display_name.value.trim(),
          description: f.description.value.trim(), visibility: f.visibility.value,
        });
        UI.ok("أُنشئت المنظمة");
        setTimeout(() => location.href = "org.html?name=" + encodeURIComponent(org.name || f.name.value.trim()), 500);
      } catch (err) { UI.err(err); }
    });
  }
})();
