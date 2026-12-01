/* AtherCodeGit — صفحة الإصدارات: الوسوم والإصدارات مع إنشاء وسم جديد. */
(function () {
  if (!UI.requireAuth()) return;
  UI.mount("repos.html");
  const P = RepoPage;
  const body = () => document.getElementById("pageBody");

  P.ready("releases", render);

  async function render() {
    body().innerHTML = UI.skeleton(4);
    try {
      const [tags, releases] = await Promise.all([
        API.get(`/repos/${P.fullName}/tags`).catch(() => ({ tags: [] })),
        API.get(`/repos/${P.fullName}/releases`).catch(() => ({ releases: [] })),
      ]);
      const tagList = tags.tags || [];
      const relList = releases.releases || [];
      const relTags = new Set(relList.map(r => r.tag_name));
      body().innerHTML = `
        <div class="row-item" style="margin-bottom:14px;">
          <h2 style="margin:0;">الإصدارات والوسوم</h2>
          ${P.canWrite ? `<button class="btn primary" id="newTagBtn" style="margin-inline-start:auto;">${ICON("tag", 14)} وسم جديد</button>` : ""}
        </div>

        ${relList.length ? `<h3 style="margin-bottom:8px;">${ICON("rocket", 16)} الإصدارات</h3>
        <div class="grid cols-2" style="margin-bottom:20px;">
          ${relList.map(rel => `
            <div class="card">
              <div class="card-head">
                ${ICON("tag", 15)} <b class="mono">${UI.esc(rel.tag_name)}</b>
                ${rel.name && rel.name !== rel.tag_name ? `<b>${UI.esc(rel.name)}</b>` : ""}
                <span class="muted" style="margin-inline-start:auto;">${UI.ago(rel.created_at)}</span>
              </div>
              ${rel.body ? `<div class="md-body">${UI.md(rel.body)}</div>` : `<p class="muted">بدون ملاحظات</p>`}
            </div>`).join("")}
        </div>` : ""}

        <div class="card">
          <div class="card-head">${ICON("tag", 16)} <b>الوسوم</b> <span class="badge accent">${tagList.length}</span></div>
          <div class="list">
            ${tagList.map(t => `
              <div class="row-item">
                ${ICON("tag", 15)}
                <div class="grow">
                  <span class="title mono">${UI.esc(t.name)}</span>
                  <div class="sub mono">${UI.esc((t.sha || "").slice(0, 12))}</div>
                </div>
                ${relTags.has(t.name) ? UI.badge("merged", "إصدار") : ""}
                <a class="btn sm ghost" href="commits.html?repo=${encodeURIComponent(P.fullName)}&sha=${UI.esc(t.sha)}">الالتزام</a>
              </div>`).join("") || UI.empty("tag", "لا وسوم بعد — أنشئ أول وسم أو ارفع v1.0.0")}
          </div>
        </div>`;

      const nb = document.getElementById("newTagBtn");
      if (nb) nb.addEventListener("click", () => {
        const m = UI.modal(`
          <h3>${ICON("tag", 16)} وسم جديد</h3>
          <form id="tagForm">
            <label class="field"><span>اسم الوسم</span><input name="name" required placeholder="v1.0.0" pattern="[A-Za-z0-9._\\-]{1,60}"></label>
            <label class="field"><span>الفرع أو الهاش الهدف</span><input name="target" value="${UI.esc(P.ref)}" class="mono"></label>
            <label class="field"><span>رسالة الوسم (اختياري)</span><input name="message" placeholder="أول إصدار مستقر"></label>
            <div class="actions">
              <button type="button" class="btn ghost" data-close>إلغاء</button>
              <button class="btn primary">إنشاء الوسم</button>
            </div>
          </form>`);
        m.el.querySelector("#tagForm").addEventListener("submit", async (e) => {
          e.preventDefault();
          const f = e.target;
          try {
            await API.post(`/repos/${P.fullName}/tag`, { name: f.name.value.trim(), target: f.target.value.trim() });
            UI.ok("أُنشئ الوسم"); m.close(); render();
          } catch (err) { UI.err(err); }
        });
      });
    } catch (e) { body().innerHTML = UI.empty("warn", e.message); }
  }
})();
