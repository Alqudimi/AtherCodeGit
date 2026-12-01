/* AtherCodeGit — لوحة التحكم: إحصاءات حقيقية + سجل نشاط حقيقي من ActivityEvent. */
if (UI.requireAuth()) {
  UI.mount("dashboard.html");
  init();
}

document.getElementById("newRepoBtn").innerHTML = ICON("plus", 15) + " مستودع جديد";

const EVENT_META = {
  push: ["دفعة", "download"], create_repo: ["أنشأ مستودعاً", "plus"],
  delete_repo: ["حذف مستودعاً", "trash"], fork: ["فرّخ مستودعاً", "fork"],
  star: ["أضاف نجمة", "star"], issue_open: ["فتح مشكلة", "issue-open"],
  issue_close: ["أغلق مشكلة", "issue-closed"], pr_open: ["فتح طلب دمج", "pull"],
  pr_merge: ["دمج طلب دمج", "pull-merged"], pr_close: ["أغلق طلب دمج", "pull"],
  release: ["نشر إصداراً", "tag"], pipeline: ["خط CI", "play"], create_org: ["أنشأ منظمة", "org"],
};

async function init() {
  const user = API.Store.user;
  try { API.Store.user = await API.get("/user"); } catch { /* التوكن صالح، تحديث الملف فقط */ }
  document.getElementById("welcome").textContent =
    `أهلاً، ${UI.esc(API.Store.user?.display_name || user?.username || "")}`;

  document.getElementById("stats").innerHTML = `
    <div class="card stat-tile">${ICON("repo", 24)}<div><div class="num" id="stRepos">—</div><div class="lbl">مستودعاتي</div></div></div>
    <div class="card stat-tile">${ICON("star", 24)}<div><div class="num" id="stStars">—</div><div class="lbl">نجوم مكتسبة</div></div></div>
    <div class="card stat-tile">${ICON("issue", 24)}<div><div class="num" id="stIssues">—</div><div class="lbl">مشاكل مفتوحة</div></div></div>
    <div class="card stat-tile">${ICON("token", 24)}<div><div class="num" id="stTokens">—</div><div class="lbl">توكنات نشطة</div></div></div>`;

  const reposList = document.getElementById("myRepos");
  const actList = document.getElementById("activity");

  try {
    const repos = await API.get("/repos?type=mine");
    const mine = repos.results || [];
    document.getElementById("stRepos").textContent = mine.length;
    document.getElementById("stStars").textContent = mine.reduce((a, r) => a + (r.stars_count || 0), 0);
    document.getElementById("stIssues").textContent = mine.reduce((a, r) => a + (r.open_issues_count || 0), 0);
    reposList.innerHTML = mine.slice(0, 6).map(repoRow).join("") || UI.empty("repo", "لا مستودعات بعد — أنشئ أول مستودع");
  } catch (e) { reposList.innerHTML = UI.empty("warn", e.message); }

  try {
    const tokens = await API.get("/user/tokens");
    document.getElementById("stTokens").textContent = (tokens.results || tokens || []).length;
  } catch { document.getElementById("stTokens").textContent = "—"; }

  /* سجل النشاط الحقيقي من الخلفية */
  try {
    const acts = await API.get("/activity?scope=mine&limit=12");
    actList.innerHTML = (acts.events || []).map(eventRow).join("")
      || UI.blankslate("history", "لا نشاط بعد", "الأنشطة تظهر بعد أول دفعة أو إنشاء مستودع.");
  } catch (e) { actList.innerHTML = UI.empty("warn", e.message); }
}

function eventRow(ev) {
  const [label, icon] = EVENT_META[ev.event] || [ev.label || ev.event, "info"];
  const where = ev.repo
    ? `<a href="repo.html?repo=${encodeURIComponent(ev.repo)}">${UI.esc(ev.repo)}</a>`
    : ev.org ? `<a href="org.html?name=${encodeURIComponent(ev.org)}">${UI.esc(ev.org)}</a>` : "";
  const extra = ev.event === "push" && ev.payload?.commits_count
    ? ` — ${UI.n(ev.payload.commits_count, "التزام واحد", "التزامان", "التزامات")}` : "";
  return `
    <div class="row-item">
      ${ICON(icon, 16)}
      <div class="grow">
        <div><b>${UI.esc(ev.actor || "النظام")}</b> ${UI.esc(label)}${where ? " في " + where : ""}${extra}</div>
        <div class="sub">${UI.ago(ev.created_at)}</div>
      </div>
    </div>`;
}

function repoRow(r) {
  const vis = r.visibility === "public" ? ["public", "عام"] : r.visibility === "private" ? ["private", "خاص"] : ["internal", "داخلي"];
  return `
  <div class="row-item">
    ${ICON("repo", 18)}
    <div class="grow">
      <a class="title" href="repo.html?repo=${encodeURIComponent(r.full_name)}">${UI.esc(r.full_name)}</a>
      <div class="sub">${UI.esc(r.description || "بدون وصف")}</div>
    </div>
    ${UI.badge(vis[0], vis[1])}
    <span class="badge accent">${ICON("star", 12)} ${r.stars_count}</span>
  </div>`;
}
