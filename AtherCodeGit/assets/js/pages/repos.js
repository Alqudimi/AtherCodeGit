/* AtherCodeGit — قائمة المستودعات مع تصفية فورية */
if (UI.requireAuth()) { UI.mount("repos.html"); init(); }

let allRepos = [];

document.getElementById("newRepoBtn").innerHTML = ICON("plus", 15) + " مستودع جديد";
document.getElementById("newRepoBtn").addEventListener("click", () => location.href = "new-repo.html");
document.getElementById("filter").addEventListener("input", render);
document.getElementById("visFilter").addEventListener("change", render);

async function init() {
  document.getElementById("repoList").innerHTML = UI.skeleton(4);
  try {
    const data = await API.get("/repos?type=mine");
    allRepos = data.results || [];
    render();
  } catch (e) {
    document.getElementById("repoList").innerHTML = UI.empty("warn", e.message);
  }
}

function render() {
  const q = document.getElementById("filter").value.trim().toLowerCase();
  const vis = document.getElementById("visFilter").value;
  const rows = allRepos.filter(r =>
    (!vis || r.visibility === vis) &&
    (!q || r.full_name.toLowerCase().includes(q) || (r.description || "").toLowerCase().includes(q)));
  document.getElementById("repoList").innerHTML = rows.length ? rows.map(rowHtml).join("")
    : UI.blankslate("repo", "لا مستودعات مطابقة", "جرّب تعديل التصفية أو أنشئ مستودعاً جديداً.",
      `<a class="btn primary" href="new-repo.html">${ICON("plus", 14)} مستودع جديد</a>`);
}

function rowHtml(r) {
  const vis = r.visibility === "public" ? ["public", "عام"] : r.visibility === "private" ? ["private", "خاص"] : ["internal", "داخلي"];
  const owner = r.full_name.split("/")[0];
  return `
  <div class="row-item" data-full="${UI.esc(r.full_name)}">
    ${ICON("repo", 18)}
    <div class="grow">
      <a class="title" href="repo.html?repo=${encodeURIComponent(r.full_name)}">${UI.esc(r.full_name)}</a>
      <div class="sub">${UI.esc(r.description || "بدون وصف")}${r.fork_parent ? ` · تفريخ من ${UI.esc(r.fork_parent.full_name || r.fork_parent)}` : ""} · حُدّث ${UI.ago(r.updated_at)}</div>
    </div>
    ${UI.badge(vis[0], vis[1])}
    <span class="badge">${ICON("star", 12)} ${r.stars_count}</span>
    <span class="badge">${ICON("fork", 12)} ${r.forks_count}</span>
    <span class="badge">${ICON("issue", 12)} ${r.open_issues_count}</span>
    <span style="display:flex; gap:6px;">
      <a class="btn sm ghost" href="repo.html?repo=${encodeURIComponent(r.full_name)}" title="الكود">${ICON("code", 13)}</a>
      <a class="btn sm ghost" href="issues.html?repo=${encodeURIComponent(r.full_name)}" title="المشاكل">${ICON("issue", 13)}</a>
      <a class="btn sm ghost" href="pulls.html?repo=${encodeURIComponent(r.full_name)}" title="طلبات الدمج">${ICON("pull", 13)}</a>
      <a class="btn sm ghost" href="user.html?u=${encodeURIComponent(owner)}" title="الملك">${ICON("user", 13)}</a>
    </span>
  </div>`;
}
