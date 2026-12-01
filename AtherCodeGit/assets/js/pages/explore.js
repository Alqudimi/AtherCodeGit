/* AtherCodeGit — استكشاف وبحث شامل: مستودعات، مستخدمون، مشاكل */
UI.mount("explore.html");

const results = document.getElementById("results");
document.querySelector("#searchForm button").innerHTML = ICON("search", 15) + " بحث";

async function search(q) {
  results.innerHTML = UI.skeleton(4);
  try {
    const data = await API.get("/search?q=" + encodeURIComponent(q));
    const secs = [];
    secs.push(`<div class="card" style="margin-bottom:18px;">
      <div class="card-head">${ICON("repo", 16)} <b>المستودعات</b> <span class="badge accent">${data.repositories.length}</span></div>
      <div class="list">${data.repositories.length ? data.repositories.map(r => `
        <div class="row-item">
          ${ICON("repo", 18)}
          <div class="grow">
            <a class="title" href="repo.html?repo=${encodeURIComponent(r.full_name)}">${UI.esc(r.full_name)}</a>
            <div class="sub">${UI.esc(r.description || "بدون وصف")}</div>
          </div>
          ${UI.stateBadge(r.visibility)}
          <span class="badge">${ICON("star", 12)} ${r.stars_count}</span>
        </div>`).join("") : UI.empty("repo", "لا نتائج في المستودعات")}</div></div>`);
    secs.push(`<div class="card" style="margin-bottom:18px;">
      <div class="card-head">${ICON("user", 16)} <b>المستخدمون</b> <span class="badge accent">${data.users.length}</span></div>
      <div class="list">${data.users.length ? data.users.map(u => `
        <div class="row-item">
          ${UI.avatar(u.username, "sm")}
          <div class="grow">
            <a class="title" href="user.html?u=${encodeURIComponent(u.username)}">@${UI.esc(u.username)}</a>
            <div class="sub">${UI.esc(u.display_name || "")}</div>
          </div>
        </div>`).join("") : UI.empty("user", "لا نتائج في المستخدمين")}</div></div>`);
    secs.push(`<div class="card">
      <div class="card-head">${ICON("issue", 16)} <b>المشاكل</b> <span class="badge accent">${data.issues.length}</span></div>
      <div class="list">${data.issues.length ? data.issues.map(i => `
        <div class="row-item">
          ${ICON("issue", 18)}
          <div class="grow">
            <a class="title" href="issues.html?repo=${encodeURIComponent(i.repo)}&n=${i.number}">${UI.esc(i.title)}</a>
            <div class="sub">${UI.esc(i.repo)} · #${i.number}${i.snippet ? " — " + UI.esc(i.snippet.slice(0, 120)) : ""}</div>
          </div>
        </div>`).join("") : UI.empty("issue", "لا نتائج في المشاكل")}</div></div>`);
    /* نتائج الفهرس الإضافية: طلبات دمج وREADME (فهرس نصي خفيف) */
    const extra = (data.docs || []).filter(d => d.doc_type === "pr" || d.doc_type === "readme");
    if (extra.length) {
      secs.push(`<div class="card">
        <div class="card-head">${ICON("search", 16)} <b>نتائج إضافية من الفهرس</b> <span class="badge accent">${extra.length}</span></div>
        <div class="list">${extra.map(x => `
          <div class="row-item">
            ${ICON(x.doc_type === "pr" ? "pull" : "book", 18)}
            <div class="grow">
              <a class="title" href="${UI.esc(x.url_hint || "#")}">${UI.esc(x.title)}</a>
              <div class="sub">${x.doc_type === "pr" ? "طلب دمج" : "قراءة المستودع"} · ${UI.esc(x.owner)}${x.snippet ? " — " + UI.esc(x.snippet.slice(0, 120)) : ""}</div>
            </div>
          </div>`).join("")}</div></div>`);
    }
    results.innerHTML = secs.join("");
  } catch (e) { results.innerHTML = UI.empty("warn", e.message); }
}

document.getElementById("searchForm").addEventListener("submit", (e) => {
  e.preventDefault();
  const q = document.getElementById("q").value.trim();
  if (q) { history.replaceState(null, "", "?q=" + encodeURIComponent(q)); search(q); }
});

const initial = new URLSearchParams(location.search).get("q");
if (initial) { document.getElementById("q").value = initial; search(initial); }
else results.innerHTML = UI.blankslate("search", "ابحث في المنصة كلها",
  "مستودعات، مستخدمون، ومشاكل — اكتب كلمة في الأعلى واضغط بحث.");
