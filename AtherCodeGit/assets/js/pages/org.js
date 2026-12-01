/* AtherCodeGit — صفحة المنظمة: الملف، الأعضاء (إضافة/أدوار/إزالة)، مستودعات المنظمة. */
(function () {
  if (!UI.requireAuth()) return;
  UI.mount("orgs.html");
  const body = () => document.getElementById("pageBody");
  const name = new URLSearchParams(location.search).get("name") || "";

  const ROLE_AR = { owner: "مالك", admin: "مشرف", maintainer: "صائن", developer: "مطور", reporter: "مُبلِّغ", guest: "ضيف" };

  if (!name) { body().innerHTML = UI.blankslate("org", "لم تُحدد منظمة", "اختر منظمة من قائمة منظماتك."); return; }
  init();

  async function init() {
    body().innerHTML = UI.skeleton(5);
    try {
      const [org, members, repos] = await Promise.all([
        API.get(`/orgs/${encodeURIComponent(name)}`),
        API.get(`/orgs/${encodeURIComponent(name)}/members`).catch(() => ({ members: [] })),
        API.get(`/orgs/${encodeURIComponent(name)}/repos`).catch(() => ({ repos: [] })),
      ]);
      const myRole = (members.members || []).find(m => m.user?.username === API.Store.user?.username)?.role;
      const isAdmin = ["owner", "admin"].includes(myRole);
      const isMaintainer = isAdmin || myRole === "maintainer";

      body().innerHTML = `
        <div class="profile-head">
          ${UI.avatar(org.display_name || org.name, "lg org")}
          <div class="info">
            <h1>${UI.esc(org.display_name || org.name)} ${UI.stateBadge(org.visibility)}</h1>
            <div class="uname mono">@${UI.esc(org.name)}</div>
            ${org.description ? `<p style="margin:8px 0 0;">${UI.esc(org.description)}</p>` : `<p class="muted" style="margin:8px 0 0;">بدون وصف</p>`}
            <div class="profile-meta">
              <span>${ICON("repo", 14)} ${(repos.repos || []).length} مستودع · ${ICON("users", 14)} ${(members.members || []).length} عضو</span>
              ${myRole ? `<span>${ICON("shield", 14)} دورك: <b>${ROLE_AR[myRole] || myRole}</b></span>` : ""}
            </div>
          </div>
          ${isMaintainer ? `<a class="btn primary" href="new-repo.html?org=${encodeURIComponent(name)}">${ICON("plus", 14)} مستودع للمنظمة</a>` : ""}
        </div>

        <div class="cols-main-side grid">
          <div class="card">
            <h3>${ICON("repo", 16)} مستودعات المنظمة</h3>
            <div class="list">
              ${(repos.repos || []).map(r => `
                <div class="row-item">
                  ${ICON("repo", 17)}
                  <div class="grow">
                    <a class="title" href="repo.html?repo=${encodeURIComponent(r.full_name)}">${UI.esc(r.full_name)}</a>
                    <div class="sub">${UI.esc(r.description || "بدون وصف")}</div>
                  </div>
                  ${UI.stateBadge(r.visibility)}
                  <span class="badge">${ICON("star", 12)} ${r.stars_count}</span>
                  <span class="badge">${ICON("issue", 12)} ${r.open_issues_count}</span>
                </div>`).join("") || UI.empty("repo", "لا مستودعات بعد في هذه المنظمة")}
            </div>
          </div>
          <div class="card">
            <h3>${ICON("users", 16)} الأعضاء</h3>
            <div class="list">
              ${(members.members || []).map(m => `
                <div class="row-item">
                  ${UI.avatar(m.user?.username || "؟", "sm")}
                  <div class="grow">
                    <a href="user.html?u=${encodeURIComponent(m.user?.username || "")}"><b>${UI.esc(m.user?.display_name || m.user?.username || "؟")}</b></a>
                    <div class="sub mono">@${UI.esc(m.user?.username || "")}</div>
                  </div>
                  ${isAdmin ? `
                    <select class="compact" data-role="${UI.esc(m.user?.username || "")}" style="width:auto;">
                      ${Object.entries(ROLE_AR).map(([k, ar]) =>
                        `<option value="${k}" ${m.role === k ? "selected" : ""}>${ar}</option>`).join("")}
                    </select>
                    ${m.user?.username !== org.owner ? `<button class="icon-btn" data-rm="${UI.esc(m.user?.username || "")}" title="إزالة">${ICON("x", 14)}</button>` : ""}` :
                    UI.badge("accent", ROLE_AR[m.role] || m.role)}
                </div>`).join("") || `<div class="muted">لا أعضاء</div>`}
            </div>
            ${isAdmin ? `
              <hr class="sep">
              <form id="addMemberForm" class="inline-form">
                <label class="field" style="flex:2;"><span>اسم المستخدم</span><input name="username" required placeholder="username"></label>
                <label class="field"><span>الدور</span>
                  <select name="role">${Object.entries(ROLE_AR).filter(([k]) => k !== "owner").map(([k, ar]) => `<option value="${k}">${ar}</option>`).join("")}</select></label>
                <button class="btn primary" style="margin-bottom:2px;">${ICON("plus", 13)} إضافة</button>
              </form>` : ""}
          </div>
        </div>`;

      if (isAdmin) {
        const amf = body().querySelector("#addMemberForm");
        if (amf) amf.addEventListener("submit", async (e) => {
          e.preventDefault();
          try {
            await API.post(`/orgs/${encodeURIComponent(name)}/members`, {
              username: amf.username.value.trim(), role: amf.role.value,
            });
            UI.ok("أُضيف العضو"); init();
          } catch (err) { UI.err(err); }
        });
        body().querySelectorAll("[data-rm]").forEach(b => b.addEventListener("click", async () => {
          if (!(await UI.confirm("إزالة عضو", `سيفقد ${b.dataset.rm} عضويته في المنظمة.`, { confirmText: "إزالة" }))) return;
          try {
            await API.del(`/orgs/${encodeURIComponent(name)}/members?username=${encodeURIComponent(b.dataset.rm)}`);
            UI.ok("أزيل العضو"); init();
          } catch (e) { UI.err(e); }
        }));
        body().querySelectorAll("[data-role]").forEach(sel => sel.addEventListener("change", async () => {
          try {
            await API.post(`/orgs/${encodeURIComponent(name)}/members`, {
              username: sel.dataset.role, role: sel.value,
            });
            UI.ok("حُدّث الدور");
          } catch (e) { UI.err(e); init(); }
        }));
      }
    } catch (e) {
      body().innerHTML = UI.blankslate("lock", "تعذر فتح المنظمة", e.message,
        `<a class="btn" href="orgs.html">كل المنظمات</a>`);
    }
  }
})();
