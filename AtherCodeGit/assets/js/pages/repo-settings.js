/* AtherCodeGit — إعدادات المستودع: عام، متعاونون، معلومات، منطقة الخطر. */
(function () {
  if (!UI.requireAuth()) return;
  UI.mount("repos.html");
  const P = RepoPage;
  const body = () => document.getElementById("pageBody");

  P.ready("settings", async () => {
    if (!P.canWrite) {
      body().innerHTML = UI.blankslate("lock", "لا صلاحية",
        "الإعدادات متاحة لمالك المستودع والمتعاونين بصلاحية إدارة فقط.");
      return;
    }
    await render();
  });

  async function render() {
    body().innerHTML = UI.skeleton(4);
    try {
      const [collab, branches, labelsD, msD] = await Promise.all([
        API.get(`/repos/${P.fullName}/collaborators`).catch(() => ({ collaborators: [] })),
        API.get(`/repos/${P.fullName}/branches`).catch(() => ({ branches: [] })),
        API.get(`/repos/${P.fullName}/labels`).catch(() => ({ labels: [] })),
        API.get(`/repos/${P.fullName}/milestones`).catch(() => ({ milestones: [] })),
      ]);
      const r = P.repo;
      body().innerHTML = `
        <div class="grid cols-2">
          <div>
            <div class="card" style="margin-bottom:16px;">
              <h3>${ICON("settings", 16)} عام</h3>
              <form id="editRepoForm">
                <label class="field"><span>الاسم</span><input name="name" value="${UI.esc(r.name)}" required pattern="[A-Za-z0-9][A-Za-z0-9_.\\-]{0,99}"></label>
                <label class="field"><span>الوصف</span><textarea name="description">${UI.esc(r.description || "")}</textarea></label>
                <div class="form-row">
                  <label class="field"><span>الظهور</span>
                    <select name="visibility">
                      <option value="public" ${r.visibility === "public" ? "selected" : ""}>عام — الجميع يستطيع القراءة</option>
                      <option value="internal" ${r.visibility === "internal" ? "selected" : ""}>داخلي — المسجلون فقط</option>
                      <option value="private" ${r.visibility === "private" ? "selected" : ""}>خاص — أنا والمتعاونون</option>
                    </select></label>
                  <label class="field"><span>الفرع الافتراضي</span>
                    <select name="default_branch">
                      ${(branches.branches || []).map(b => `<option value="${UI.esc(b.name)}" ${b.name === r.default_branch ? "selected" : ""}>${UI.esc(b.name)}</option>`).join("")}
                      ${!(branches.branches || []).length ? `<option value="${UI.esc(r.default_branch)}">${UI.esc(r.default_branch)}</option>` : ""}
                    </select></label>
                </div>
                <label class="field"><span>الصفحة الرئيسية</span><input name="homepage" value="${UI.esc(r.homepage || "")}" placeholder="https://…"></label>
                <label class="field"><span>الموضوعات (فواصل)</span><input name="topics" value="${UI.esc((r.topics || []).join(", "))}" placeholder="api, storage, python"></label>
                <button class="btn primary">${ICON("check", 14)} حفظ التعديلات</button>
              </form>
            </div>
            <div class="card">
              <h3>${ICON("users", 16)} المتعاونون</h3>
              <div class="list">
                ${(collab.collaborators || []).map(c => `
                  <div class="row-item">
                    ${UI.avatar(c.user || "؟", "sm")}
                    <div class="grow"><b>${UI.esc(c.user || "؟")}</b> <span class="muted">${UI.esc(c.role || "")}</span></div>
                    <button class="icon-btn" data-rm="${UI.esc(c.user || "")}" title="إزالة">${ICON("x", 14)}</button>
                  </div>`).join("") || `<div class="muted">لا متعاونين — المستودع لك وحدك</div>`}
              </div>
              <form id="addCollabForm" class="inline-form" style="margin-top:12px;">
                <label class="field" style="flex:2;"><span>اسم المستخدم</span><input name="username" required placeholder="username"></label>
                <label class="field"><span>الدور</span>
                  <select name="role"><option value="pull">قراءة</option><option value="push">كتابة</option><option value="admin">إدارة</option></select></label>
                <button class="btn primary" style="margin-bottom:2px;">${ICON("plus", 13)} إضافة</button>
              </form>
            </div>
          </div>
          <div>
            <div class="card" style="margin-bottom:16px;">
              <h3>${ICON("info", 16)} معلومات</h3>
              <table class="tbl">
                <tr><td>المعرّف</td><td class="mono">${r.id}</td></tr>
                <tr><td>المالك</td><td><a href="user.html?u=${encodeURIComponent(r.owner)}">${UI.esc(r.owner)}</a></td></tr>
                <tr><td>أُنشئ</td><td>${UI.date(r.created_at)}</td></tr>
                <tr><td>آخر تحديث</td><td>${UI.date(r.updated_at)}</td></tr>
                <tr><td>الحجم</td><td class="mono">${UI.bytes(r.size_bytes)}</td></tr>
                <tr><td>رابط الاستنساخ</td><td class="mono" style="direction:ltr; word-break:break-all;">${UI.esc(r.clone_url_http || API.cloneUrl(r.full_name))}</td></tr>
              </table>
            </div>
            <div class="card" style="border-color:var(--red);">
              <h3 style="color:var(--red);">${ICON("warn", 16)} منطقة الخطر</h3>
              <p class="muted">حذف المستودع يزيل كائناته من كل قواعد التجمع ويحرر المساحة. لا يمكن التراجع.</p>
              <button class="btn danger" id="deleteRepoBtn">${ICON("trash", 14)} حذف المستودع نهائياً</button>
            </div>
          </div>
        </div>

        <div class="grid cols-2" style="margin-top:16px;">
          <div class="card">
            <h3>${ICON("tag", 16)} التصنيفات</h3>
            <p class="muted" style="font-size:.82rem;">تُطبّق على المشاكل وطلبات الدمج — تتوفر في الشريط الجانبي لكل عنصر.</p>
            <div class="list">
              ${(labelsD.labels || []).map(l => `
                <div class="row-item" style="flex-wrap:wrap; gap:6px;">
                  <input type="color" value="${UI.esc(l.color || "#6c8cff")}" data-color-in="${l.id}" style="width:30px; height:26px; padding:0; border:1px solid var(--border); border-radius:6px; background:none; cursor:pointer;">
                  <input value="${UI.esc(l.name)}" data-name-in="${l.id}" style="width:140px;">
                  <span class="chip on"><span class="dot" style="background:${UI.esc(l.color)}"></span>${UI.esc(l.name)}</span>
                  <span style="margin-inline-start:auto; display:flex; gap:4px;">
                    <button class="icon-btn" data-save-label="${l.id}" title="حفظ">${ICON("check", 13)}</button>
                    <button class="icon-btn" data-del-label="${l.id}" title="حذف">${ICON("trash", 13)}</button>
                  </span>
                </div>`).join("") || `<div class="muted">لا تصنيفات بعد</div>`}
            </div>
            <form id="addLabelForm" class="inline-form" style="margin-top:12px;">
              <input type="color" name="color" value="#6c8cff" style="width:36px; padding:0; border:1px solid var(--border); border-radius:6px; height:30px; background:none;">
              <input name="name" placeholder="اسم التصنيف" required style="flex:1;">
              <button class="btn sm primary">${ICON("plus", 13)} إضافة</button>
            </form>
          </div>
          <div class="card">
            <h3>${ICON("pin", 16)} المحطات</h3>
            <p class="muted" style="font-size:.82rem;">محطات زمنية تجمع المشاكل نحو إصدار قادم مع شريط تقدم حي.</p>
            <div class="list">
              ${(msD.milestones || []).map(m => {
                const total = (m.open_count ?? 0) + (m.closed_count ?? 0);
                const pct = total ? Math.round((m.closed_count ?? 0) / total * 100) : 0;
                return `
                <div class="row-item" style="flex-wrap:wrap;">
                  <div class="grow" style="min-width:180px;">
                    <b>${UI.esc(m.title)}</b> ${m.state === "closed" ? UI.badge("closed", "مغلقة") : ""}
                    <div class="sub">${UI.date(m.due_on)}${m.description ? " · " + UI.esc(m.description) : ""}</div>
                    <div class="ms-progress"><i style="width:${pct}%"></i></div>
                    <div class="sub muted">${m.closed_count ?? 0}/${total} مغلقة (${pct}%)</div>
                  </div>
                  <span style="display:flex; gap:4px;">
                    <button class="btn xs" data-ms-toggle="${m.id}" data-to="${m.state === "open" ? "closed" : "open"}">${m.state === "open" ? "إغلاق" : "فتح"}</button>
                    <button class="icon-btn" data-ms-del="${m.id}" title="حذف">${ICON("trash", 13)}</button>
                  </span>
                </div>`;
              }).join("") || `<div class="muted">لا محطات بعد</div>`}
            </div>
            <form id="addMsForm" class="inline-form" style="margin-top:12px;">
              <input name="title" placeholder="عنوان المحطة v1.2" required style="flex:1;">
              <input name="due" type="date" style="width:150px;">
              <button class="btn sm primary">${ICON("plus", 13)} إضافة</button>
            </form>
          </div>
        </div>`;

      body().querySelector("#editRepoForm").addEventListener("submit", async (e) => {
        e.preventDefault();
        const f = e.target;
        try {
          await API.patch(`/repos/${P.fullName}`, {
            name: f.name.value.trim(),
            description: f.description.value, visibility: f.visibility.value,
            default_branch: f.default_branch.value.trim(), homepage: f.homepage.value,
            topics: f.topics.value.split(",").map(s => s.trim()).filter(Boolean),
          });
          UI.ok("حُفظت التعديلات");
          setTimeout(() => location.href = `repo-settings.html?repo=${encodeURIComponent(f.name.value.trim() === P.repo.name ? P.fullName : P.repo.owner + "/" + f.name.value.trim())}`, 500);
        } catch (err) { UI.err(err); }
      });

      const acf = body().querySelector("#addCollabForm");
      if (acf) acf.addEventListener("submit", async (e) => {
        e.preventDefault();
        try {
          await API.post(`/repos/${P.fullName}/collaborators`, { username: acf.username.value.trim(), role: acf.role.value });
          UI.ok("أُضيف المتعاون"); render();
        } catch (err) { UI.err(err); }
      });
      body().querySelectorAll("[data-rm]").forEach(b => b.addEventListener("click", async () => {
        if (!(await UI.confirm("إزالة متعاون", `سيفقد ${b.dataset.rm} صلاحياته على المستودع.`, { confirmText: "إزالة" }))) return;
        try { await API.del(`/repos/${P.fullName}/collaborators?username=${encodeURIComponent(b.dataset.rm)}`); UI.ok("أزيل"); render(); }
        catch (e) { UI.err(e); }
      }));

      body().querySelector("#deleteRepoBtn").addEventListener("click", async () => {
        if (!(await UI.confirm(`حذف ${P.fullName}؟`, "اكتب اسم المستودع للتأكيد النهائي — إجراء لا يمكن التراجع عنه.", { confirmText: "حذف نهائي" }))) return;
        try {
          await API.del(`/repos/${P.fullName}`);
          UI.ok("حُذف المستودع");
          setTimeout(() => location.href = "repos.html", 700);
        } catch (err) { UI.err(err); }
      });

      bindOrg(labelsD, msD);
    } catch (e) { body().innerHTML = UI.empty("warn", e.message); }
  }

  /* ================= التصنيفات والمحطات ================= */
  function bindOrg(labelsD, msD) {
    /* إضافة تصنيف */
    body().querySelector("#addLabelForm")?.addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        await API.post(`/repos/${P.fullName}/labels`, { name: e.target.name.value.trim(), color: e.target.color.value });
        UI.ok("أُنشئ التصنيف"); render();
      } catch (err) { UI.err(err); }
    });
    /* حفظ تعديل تصنيف (لون + اسم) */
    body().querySelectorAll("[data-save-label]").forEach(b => b.addEventListener("click", async () => {
      const id = b.dataset.saveLabel;
      const color = body().querySelector(`[data-color-in="${id}"]`).value;
      const name = body().querySelector(`[data-name-in="${id}"]`).value.trim();
      if (!name) { UI.err("الاسم مطلوب"); return; }
      try {
        await API.patch(`/repos/${P.fullName}/labels/${id}`, { name, color });
        UI.ok("حُفظ التعديل"); render();
      } catch (err) { UI.err(err); }
    }));
    /* حذف تصنيف */
    body().querySelectorAll("[data-del-label]").forEach(b => b.addEventListener("click", async () => {
      if (!(await UI.confirm("حذف التصنيف", "سيُزال من المشاكل وطلبات الدمج المرتبطة به.", { confirmText: "حذف" }))) return;
      try { await API.del(`/repos/${P.fullName}/labels/${b.dataset.delLabel}`); UI.ok("حُذف"); render(); }
      catch (err) { UI.err(err); }
    }));
    /* إضافة محطة */
    body().querySelector("#addMsForm")?.addEventListener("submit", async (e) => {
      e.preventDefault();
      const due = e.target.due.value ? new Date(e.target.due.value).toISOString() : null;
      try {
        await API.post(`/repos/${P.fullName}/milestones`,
          { title: e.target.title.value.trim(), due_on: due });
        UI.ok("أُنشئت المحطة"); render();
      } catch (err) { UI.err(err); }
    });
    /* إغلاق/فتح محطة */
    body().querySelectorAll("[data-ms-toggle]").forEach(b => b.addEventListener("click", async () => {
      try {
        await API.patch(`/repos/${P.fullName}/milestones/${b.dataset.msToggle}`, { state: b.dataset.to });
        UI.ok(b.dataset.to === "closed" ? "أُغلقت المحطة" : "أُعيد فتحها"); render();
      } catch (err) { UI.err(err); }
    }));
    /* حذف محطة */
    body().querySelectorAll("[data-ms-del]").forEach(b => b.addEventListener("click", async () => {
      if (!(await UI.confirm("حذف المحطة", "المشاكل المرتبطة ستبقى بلا محطة.", { confirmText: "حذف" }))) return;
      try { await API.del(`/repos/${P.fullName}/milestones/${b.dataset.msDel}`); UI.ok("حُذفت"); render(); }
      catch (err) { UI.err(err); }
    }));
  }
})();
