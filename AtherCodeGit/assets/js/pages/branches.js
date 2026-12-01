/* AtherCodeGit — صفحة الفروع: قائمة، إنشاء، حذف، وحماية الفروع. */
(function () {
  if (!UI.requireAuth()) return;
  UI.mount("repos.html");
  const P = RepoPage;
  const body = () => document.getElementById("pageBody");

  P.ready("branches", render);

  async function render() {
    body().innerHTML = UI.skeleton(6);
    try {
      const [branches, protections] = await Promise.all([
        API.get(`/repos/${P.fullName}/branches`),
        API.get(`/repos/${P.fullName}/branch-protections`).catch(() => ({ protections: [] })),
      ]);
      const brs = branches.branches || [];
      const canWrite = P.canWrite;
      body().innerHTML = `
        <div class="cols-main-side grid">
          <div class="card">
            <div class="card-head">
              ${ICON("branch", 17)} <b>الفروع</b> <span class="badge accent">${brs.length}</span>
              ${canWrite ? `<form id="newBranchForm" class="inline-form" style="margin-inline-start:auto;">
                <input name="branch" placeholder="اسم فرع جديد" required pattern="[A-Za-z0-9._/\\-]{1,80}" style="width:190px;">
                <button class="btn primary sm">${ICON("plus", 13)} إنشاء</button>
              </form>` : ""}
            </div>
            <div class="list">
              ${brs.map(b => `
                <div class="row-item">
                  ${ICON("branch", 16)}
                  <div class="grow">
                    <a class="title mono" href="${P.link("commits", { ref: b.name })}">${UI.esc(b.name)}</a>
                    <div class="sub mono">${UI.esc((b.sha || "").slice(0, 12))}${b.is_default ? " · الفرع الافتراضي" : ""}</div>
                  </div>
                  ${b.is_default ? UI.badge("accent", "افتراضي") : ""}
                  ${canWrite ? `<button class="btn sm danger" data-del="${UI.esc(b.name)}" ${b.is_default ? "disabled title=\"لا يمكن حذف الفرع الافتراضي\"" : ""}>${ICON("trash", 13)} حذف</button>` : ""}
                </div>`).join("") || UI.empty("branch", "لا فروع بعد — ابدأ بـ git push")}
            </div>
          </div>
          <div class="card">
            <h3>${ICON("shield", 16)} حماية الفروع</h3>
            <div class="list" id="protList">
              ${(protections.protections || []).map(p => `
                <div class="row-item">
                  ${ICON("lock", 15)}
                  <div class="grow">
                    <span class="title mono">${UI.esc(p.pattern)}</span>
                    <div class="sub">دفع إجباري: ${p.allow_force_push ? "مسموح" : "ممنوع"} · حذف: ${p.allow_deletion ? "مسموح" : "ممنوع"} · مراجعات مطلوبة: ${p.required_approvals}</div>
                  </div>
                  ${canWrite ? `<button class="icon-btn" data-unprot="${p.id}" title="إزالة الحماية">${ICON("x", 14)}</button>` : ""}
                </div>`).join("") || `<div class="muted">لا قواعد حماية — كل الفروع حرّة</div>`}
            </div>
            ${canWrite ? `
            <hr class="sep">
            <form id="protForm">
              <label class="field"><span>نمط الفرع المحمي (مثل main أو release/*)</span><input name="pattern" required placeholder="main"></label>
              <div class="form-row">
                <label class="field"><span>مراجعات مطلوبة للدمج</span><input type="number" name="required_approvals" value="1" min="0" max="10"></label>
                <label class="field"><span>السماح بالدفع الإجباري</span><select name="allow_force_push"><option value="false">لا (موصى به)</option><option value="true">نعم</option></select></label>
                <label class="field"><span>السماح بالحذف</span><select name="allow_deletion"><option value="false">لا (موصى به)</option><option value="true">نعم</option></select></label>
              </div>
              <button class="btn primary sm">${ICON("shield", 13)} إضافة الحماية</button>
            </form>` : `<p class="muted">تحتاج صلاحية كتابة لإدارة الحماية</p>`}
          </div>
        </div>`;

      if (canWrite) {
        body().querySelectorAll("[data-del]").forEach(btn => btn.addEventListener("click", async () => {
          if (!(await UI.confirm("حذف الفرع", `سيُحذف الفرع ${btn.dataset.del} نهائياً من المستودع.`, { confirmText: "حذف الفرع" }))) return;
          try {
            await API.del(`/repos/${P.fullName}/branch?branch=${encodeURIComponent(btn.dataset.del)}`);
            UI.ok("حُذف الفرع"); render();
          } catch (e) { UI.err(e); }
        }));
        body().querySelectorAll("[data-unprot]").forEach(btn => btn.addEventListener("click", async () => {
          try { await API.del(`/repos/${P.fullName}/branch-protections/${btn.dataset.unprot}`); UI.ok("أزيلت الحماية"); render(); }
          catch (e) { UI.err(e); }
        }));
        const nf = body().querySelector("#newBranchForm");
        if (nf) nf.addEventListener("submit", async (e) => {
          e.preventDefault();
          try {
            await API.post(`/repos/${P.fullName}/branch`, { branch: nf.branch.value.trim() });
            UI.ok("أُنشئ الفرع"); render();
          } catch (err) { UI.err(err); }
        });
        const pf = body().querySelector("#protForm");
        if (pf) pf.addEventListener("submit", async (e) => {
          e.preventDefault();
          try {
            await API.post(`/repos/${P.fullName}/branch-protections`, {
              pattern: pf.pattern.value.trim(), required_approvals: +pf.required_approvals.value,
              allow_force_push: pf.allow_force_push.value === "true", allow_deletion: pf.allow_deletion.value === "true",
            });
            UI.ok("تمت إضافة الحماية"); render();
          } catch (err) { UI.err(err); }
        });
      }
    } catch (e) { body().innerHTML = UI.empty("warn", e.message); }
  }
})();
