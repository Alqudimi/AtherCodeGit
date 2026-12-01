/* AtherCodeGit — صفحة المساهمين والنشاط: تحليل حقيقي لالتزامات Git
   (مساهمون بإجماليات +/−، مخطط نشاط أسبوعي 52 أسبوعاً بدون مكتبات خارجية). */
(function () {
  if (!UI.requireAuth()) return;
  UI.mount("repos.html");
  const P = RepoPage;
  const body = () => document.getElementById("pageBody");

  P.ready("stats", render);

  async function render() {
    body().innerHTML = UI.skeleton(5);
    try {
      const s = await API.get(`/repos/${P.fullName}/contributors`);
      const contributors = s.contributors || [];
      const weekly = s.weekly || [];
      const maxCommits = Math.max(1, ...weekly.map(w => w.commits));
      const maxContrib = Math.max(1, ...contributors.map(c => c.commits));

      const totals = `
        <div class="stat-grid" style="margin-bottom:16px;">
          <div class="card stat-card">
            <div class="stat-num">${s.total_commits}</div>
            <div class="stat-label">${ICON("commit", 14)} التزام إجمالي</div>
          </div>
          <div class="card stat-card">
            <div class="stat-num add">+${s.total_additions}</div>
            <div class="stat-label">سطر مضاف${s.truncated ? " (آخر 400 التزام)" : ""}</div>
          </div>
          <div class="card stat-card">
            <div class="stat-num del">−${s.total_deletions}</div>
            <div class="stat-label">سطر محذوف</div>
          </div>
          <div class="card stat-card">
            <div class="stat-num">${contributors.length}</div>
            <div class="stat-label">${ICON("users", 14)} مساهم</div>
          </div>
        </div>`;

      const chart = `
        <div class="card" style="margin-bottom:16px;">
          <div class="card-head"><b>${ICON("activity", 16)} النشاط الأسبوعي — آخر 52 أسبوعاً</b>
            <span class="muted" style="margin-inline-start:auto;">ارتفاع العمود = عدد الالتزامات</span></div>
          <div class="week-chart" role="img" aria-label="مخطط نشاط أسبوعي">
            ${weekly.map(w => {
              const h = Math.round((w.commits / maxCommits) * 100);
              const has = w.commits > 0;
              const tip = `${w.week_start}: ${w.commits} التزامات (+${w.additions} −${w.deletions})`;
              return `<div class="week-col" title="${UI.esc(tip)}">
                <div class="week-bar ${has ? "" : "empty"}" style="height:${Math.max(has ? 8 : 2, h)}%"></div>
              </div>`;
            }).join("")}
          </div>
          <div class="week-axis"><span>${UI.esc(weekly[0]?.week_start || "")}</span>
            <span class="muted">الأسبوع الحالي</span></div>
        </div>`;

      const rows = contributors.map((c, i) => `
        <div class="row-item">
          <span class="muted mono">#${i + 1}</span>
          ${UI.avatar(c.name, "")}
          <div class="grow">
            ${c.username
              ? `<a class="title" href="user.html?u=${encodeURIComponent(c.username)}">${UI.esc(c.name)}</a>`
              : `<b class="title">${UI.esc(c.name)}</b>`}
            <div class="sub mono" style="direction:ltr; text-align:left;">${UI.esc(c.email)}</div>
          </div>
          <div class="contrib-bars">
            <div class="contrib-bar"><i style="width:${Math.round(c.commits / maxContrib * 100)}%"></i></div>
            <span class="muted">${c.commits} التزامات</span>
          </div>
          <span class="diff-meta add">+${c.additions}</span>
          <span class="diff-meta del">−${c.deletions}</span>
          <span class="muted" title="آخر مساهمة">${UI.ago(typeof c.last_commit === "number" ? c.last_commit * 1000 : c.last_commit)}</span>
        </div>`).join("");

      body().innerHTML = `
        ${totals}
        ${chart}
        <div class="card">
          <div class="card-head"><b>${ICON("users", 16)} المساهمون</b>
            <span class="muted" style="margin-inline-start:auto;">حسب البريد المُوقّع به في Git</span></div>
          <div class="list">${rows || UI.empty("users", "لا مساهمين بعد — ادفع أول التزاماتك")}</div>
        </div>`;
    } catch (e) { body().innerHTML = UI.empty("warn", e.message); }
  }
})();
