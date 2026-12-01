/* AtherCodeGit — الملف العام لأي مستخدم: بياناته، منظماته، مستودعاته الظاهرة. */
(function () {
  UI.mount("repos.html");
  const body = () => document.getElementById("pageBody");
  const uname = new URLSearchParams(location.search).get("u") || "";

  if (!uname) {
    body().innerHTML = UI.blankslate("user", "لم يُحدد مستخدم",
      `استعرض المستخدمين من صفحة <a href="explore.html">استكشاف</a>.`);
    return;
  }
  load();

  async function load() {
    body().innerHTML = UI.skeleton(5);
    try {
      const u = await API.get(`/users/${encodeURIComponent(uname)}`);
      const isMe = API.Store.user && API.Store.user.username === u.username;
      body().innerHTML = `
        <div class="profile-head">
          ${UI.avatar(u.display_name || u.username, "lg")}
          <div class="info">
            <h1>${UI.esc(u.display_name || u.username)} ${u.is_staff ? UI.badge("accent", "فريق المنصة") : ""}</h1>
            <div class="uname mono">@${UI.esc(u.username)}</div>
            ${u.bio ? `<p style="margin:8px 0 0;">${UI.esc(u.bio)}</p>` : ""}
            <div class="profile-meta">
              <span>${ICON("repo", 14)} ${u.repos_count} مستودع</span>
              <span>${ICON("clock", 14)} انضم ${UI.date(u.date_joined)}</span>
              ${u.location ? `<span>${ICON("pin", 14)} ${UI.esc(u.location)}</span>` : ""}
              ${u.website ? `<a href="${UI.esc(u.website)}" target="_blank" rel="noopener">${ICON("globe", 14)} ${UI.esc(u.website)}</a>` : ""}
            </div>
          </div>
          ${isMe ? `<div style="display:flex; flex-direction:column; gap:8px;">
            <a class="btn" href="profile.html">${ICON("settings", 14)} تعديل ملفي</a>
            <a class="btn ghost" href="user.html?u=${encodeURIComponent(u.username)}">${ICON("refresh", 14)} تحديث</a>
          </div>` : ""}
        </div>

        ${u.orgs && u.orgs.length ? `
          <div class="row-item" style="margin-bottom:10px; gap:8px;">
            <span class="muted">${ICON("org", 14)} المنظمات:</span>
            ${u.orgs.map(o => `<a class="chip" href="org.html?name=${encodeURIComponent(o.name)}"><span class="dot"></span>${UI.esc(o.display_name || o.name)}</a>`).join("")}
          </div>` : ""}

        <div class="card">
          <div class="card-head">${ICON("repo", 16)} <b>المستودعات</b> <span class="badge accent">${(u.repos || []).length}</span></div>
          <div class="list">
            ${(u.repos || []).map(r => `
              <div class="row-item">
                ${ICON("repo", 17)}
                <div class="grow">
                  <a class="title" href="repo.html?repo=${encodeURIComponent(r.full_name)}">${UI.esc(r.full_name)}</a>
                  <div class="sub">${UI.esc(r.description || "بدون وصف")} · حُدّث ${UI.ago(r.updated_at)}</div>
                </div>
                ${UI.stateBadge(r.visibility)}
                <span class="badge">${ICON("star", 12)} ${r.stars_count}</span>
                <span class="badge">${ICON("fork", 12)} ${r.forks_count}</span>
              </div>`).join("") || UI.empty("repo", "لا مستودعات عامة لهذا المستخدم")}
          </div>
        </div>`;
    } catch (e) {
      body().innerHTML = UI.blankslate("warn", "المستخدم غير موجود", e.message,
        `<a class="btn" href="explore.html">استكشاف</a>`);
    }
  }
})();
