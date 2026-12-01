/* AtherCodeGit — صفحة الالتزامات: قائمة بكل الفرق + تفاصيل التزام بالفرق الكامل. */
(function () {
  if (!UI.requireAuth()) return;
  UI.mount("repos.html");
  const P = RepoPage;
  const body = () => document.getElementById("pageBody");
  const params = P.params;
  const sha = params.get("sha");

  P.ready("commits", () => { sha ? renderDetail(sha) : renderList(); });

  function fmtTime(c) {
    const t = typeof c.committed_at === "number" ? c.committed_at * 1000 : new Date(c.committed_at).getTime();
    return UI.ago(t) + " · " + new Date(t).toLocaleString("ar", { dateStyle: "medium", timeStyle: "short" });
  }

  let listOffset = 0; // ترقيم حقيقي عبر has_more من الخلفية

  async function renderList() {
    listOffset = 0;
    body().innerHTML = UI.skeleton(6);
    try {
      const data = await API.get(`/repos/${P.fullName}/commits?ref=${encodeURIComponent(P.ref)}&per_page=30`);
      const commits = data.commits || [];
      body().innerHTML = `
        <div class="card" id="commitsCard">
          <div class="card-head">
            ${ICON("history", 17)} <b>التزامات الفرع ${UI.esc(P.ref)}</b>
            <span class="badge accent">${commits.length}</span>
            <span style="margin-inline-start:auto;">${P.branchSwitcher("listRef")}</span>
          </div>
          <div class="list" id="commitsList">
            ${commits.map((c, i) => commitRow(c, i, commits.length)).join("") || UI.empty("commit", "لا التزامات على هذا الفرع بعد — ابدأ بـ git push")}
          </div>
          ${data.has_more ? `<div style="text-align:center; padding:12px;"><button class="btn" id="moreCommits">${ICON("chevron-down", 14)} التزامات أقدم</button></div>` : ""}
        </div>`;
      P.bindBranchSwitcher("listRef", (ref) => {
        location.href = P.link("commits", { ref });
      });
      document.getElementById("moreCommits")?.addEventListener("click", loadOlder);
    } catch (e) { body().innerHTML = UI.empty("warn", e.message); }
  }

  function commitRow(c, i, len) {
    return `
      <div class="commit-row">
        <div class="commit-rail">
          <span class="dotc"></span>${i < len - 1 ? '<span class="line"></span>' : ""}
        </div>
        <div class="grow">
          <a class="title" href="commits.html?repo=${encodeURIComponent(P.fullName)}&ref=${encodeURIComponent(P.ref)}&sha=${UI.esc(c.sha)}">${UI.esc(c.message.split("\n")[0])}</a>
          <div class="sub">
            ${UI.avatar(c.author?.name || "مجهول", "sm")}
            <b style="color:var(--text);">${UI.esc(c.author?.name || "مجهول")}</b>
            <span class="mono">&lt;${UI.esc(c.author?.email || "")}&gt;</span>
            · ${fmtTime(c)}
          </div>
        </div>
        <code class="inline mono">${UI.esc(c.sha.slice(0, 10))}</code>
      </div>`;
  }

  /* تحميل الالتزامات الأقدم بنفس الفرع وإلحاقها بالقائمة */
  async function loadOlder() {
    const btn = document.getElementById("moreCommits");
    if (btn) { btn.disabled = true; btn.innerHTML = ICON("refresh", 14) + " جارٍ التحميل…"; }
    try {
      listOffset += 30;
      const data = await API.get(`/repos/${P.fullName}/commits?ref=${encodeURIComponent(P.ref)}&per_page=30&offset=${listOffset}`);
      const commits = data.commits || [];
      const list = document.getElementById("commitsList");
      // أزل خط النهاية من آخر صف ثم ألحق
      list.querySelectorAll(".commit-rail .line").forEach(l => l.remove());
      list.insertAdjacentHTML("beforeend",
        commits.map((c, i) => commitRow(c, i, commits.length)).join("") ||
        `<div class="muted" style="padding:10px;">لا التزامات أقدم</div>`);
      if (data.has_more) {
        btn.disabled = false;
        btn.innerHTML = ICON("chevron-down", 14) + " التزامات أقدم";
      } else {
        btn.closest("div").innerHTML = `<span class="muted">وصلت إلى نهاية السجل</span>`;
      }
    } catch (e) {
      UI.err(e);
      if (btn) { btn.disabled = false; btn.innerHTML = ICON("chevron-down", 14) + " التزامات أقدم"; }
    }
  }

  async function renderDetail(shaFull) {
    body().innerHTML = UI.skeleton(5);
    try {
      const c = await API.get(`/repos/${P.fullName}/commits/${shaFull}`);
      const d = c.diff || { files: [], total_additions: 0, total_deletions: 0 };
      body().innerHTML = `
        <a class="btn ghost sm" style="margin-bottom:14px;" href="commits.html?repo=${encodeURIComponent(P.fullName)}&ref=${encodeURIComponent(P.ref)}">
          ${ICON("arrow", 13)} كل الالتزامات</a>
        <div class="card pad-lg" style="margin-bottom:16px;">
          <h2 style="margin:0 0 10px; font-size:1.2rem;">${UI.esc(c.message.split("\n")[0])}</h2>
          ${c.message.includes("\n") ? `<pre class="muted" style="white-space:pre-wrap; font-family:var(--font); margin:0 0 10px;">${UI.esc(c.message.split("\n").slice(1).join("\n").trim())}</pre>` : ""}
          <div class="row-item">
            ${UI.avatar(c.author?.name || "مجهول", "sm")}
            <span><b>${UI.esc(c.author?.name || "مجهول")}</b> <span class="mono">&lt;${UI.esc(c.author?.email || "")}&gt;</span></span>
            <span class="muted">${fmtTime(c)}</span>
            <span style="margin-inline-start:auto; display:flex; gap:8px; align-items:center;">
              <span class="diff-meta add">+${d.total_additions ?? 0}</span>
              <span class="diff-meta del">−${d.total_deletions ?? 0}</span>
              <code class="inline mono">${UI.esc(c.sha.slice(0, 12))}</code>
              ${UI.copyBtn(c.sha, "تم نسخ الهاش الكامل")}
            </span>
          </div>
          ${(c.parents || []).length ? `<p class="muted" style="margin:10px 0 0;">الأب: ${(c.parents || []).map(pp =>
            `<a class="mono" href="commits.html?repo=${encodeURIComponent(P.fullName)}&sha=${UI.esc(pp)}">${UI.esc(pp.slice(0, 10))}</a>`).join(" ")}</p>` : ""}
        </div>
        <h3 style="margin:0 0 6px;">${UI.n(d.files.length, "ملف واحد تغيّر", "ملفان تغيّرا", "ملفات تغيّرت")}</h3>
        ${UI.renderDiffFiles(d.files)}`;
    } catch (e) { body().innerHTML = UI.empty("warn", e.message); }
  }
})();
