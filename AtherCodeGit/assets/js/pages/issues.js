/* AtherCodeGit — صفحة المشاكل: قائمة بالفلاتر، مشكلة جديدة، تفاصيل المشكلة بالتعليقات. */
(function () {
  if (!UI.requireAuth()) return;
  UI.mount("repos.html");
  const P = RepoPage;
  const body = () => document.getElementById("pageBody");
  const params = P.params;
  const num = params.get("n");

  P.ready("issues", () => {
    if (num) renderDetail(+num);
    else if (params.get("new") === "1") renderNew();
    else renderList(params.get("state") || "");
  });

  /* ================= القائمة ================= */
  async function renderList(state) {
    body().innerHTML = UI.skeleton(5);
    try {
      const [data, labels] = await Promise.all([
        API.get(`/repos/${P.fullName}/issues${state ? `?state=${state}` : ""}`),
        API.get(`/repos/${P.fullName}/labels`).catch(() => ({ labels: [] })),
      ]);
      const issues = data.issues || [];
      const open = issues.filter(i => i.state === "open").length;
      const closed = issues.length - open;
      body().innerHTML = `
        <div class="row-item" style="margin-bottom:14px;">
          <div class="segmented">
            <button data-state="" class="${state === "" ? "active" : ""}">الكل <span class="badge accent">${issues.length}</span></button>
            <button data-state="open" class="${state === "open" ? "active" : ""}">${ICON("issue-open", 13)} مفتوحة</button>
            <button data-state="closed" class="${state === "closed" ? "active" : ""}">${ICON("issue-closed", 13)} مغلقة</button>
          </div>
          <button class="btn primary" id="newIssueBtn" style="margin-inline-start:auto;">${ICON("plus", 14)} مشكلة جديدة</button>
        </div>
        ${labels.labels && labels.labels.length ? `
          <div class="row-item" style="margin-bottom:12px; gap:8px;">
            <span class="muted" style="font-size:.84rem;">التصنيفات:</span>
            ${labels.labels.map(l => `<span class="chip"><span class="dot" style="background:${UI.esc(l.color || "#6c8cff")}"></span>${UI.esc(l.name)}</span>`).join("")}
          </div>` : ""}
        <div class="card"><div class="list">
          ${issues.map(i => `
            <div class="row-item">
              ${ICON(i.state === "open" ? "issue-open" : "issue-closed", 18)}
              <div class="grow">
                <a class="title" href="issues.html?repo=${encodeURIComponent(P.fullName)}&n=${i.number}">#${i.number} · ${UI.esc(i.title)}</a>
                <div class="sub">
                  فتحها ${UI.esc(i.author || "مجهول")} · ${UI.ago(i.created_at)}
                  ${i.labels && i.labels.length ? " · " + i.labels.map(l => `<span class="chip"><span class="dot"></span>${UI.esc(l)}</span>`).join(" ") : ""}
                </div>
              </div>
              ${i.comments_count ? `<span class="badge">${ICON("mail", 12)} ${i.comments_count}</span>` : ""}
              ${UI.stateBadge(i.state)}
            </div>`).join("") || UI.empty("issue", state ? "لا مشاكل بهذه الحالة" : "لا مشاكل بعد — افتح أول مشكلة")}
        </div></div>`;
      body().querySelectorAll("[data-state]").forEach(b =>
        b.addEventListener("click", () => { history.replaceState(null, "", `?repo=${P.fullName}&state=${b.dataset.state}`); renderList(b.dataset.state); }));
      document.getElementById("newIssueBtn").addEventListener("click", () => {
        location.href = "issues.html?repo=" + encodeURIComponent(P.fullName) + "&new=1";
      });
    } catch (e) { body().innerHTML = UI.empty("warn", e.message); }
  }

  /* ================= مشكلة جديدة ================= */
  function renderNew() {
    body().innerHTML = `
      <a class="btn ghost sm" style="margin-bottom:14px;" href="${P.link("issues")}">${ICON("arrow", 13)} رجوع للقائمة</a>
      <div class="card pad-lg narrow" style="max-width:760px;">
        <h3>${ICON("issue", 17)} مشكلة جديدة في ${UI.esc(P.fullName)}</h3>
        <form id="newIssueForm">
          <label class="field"><span>العنوان</span><input name="title" required placeholder="عنوان واضح ومختصر"></label>
          <label class="field"><span>الوصف — يدعم Markdown</span>
            <textarea name="body" rows="8" placeholder="اشرح المشكلة بالتفصيل…"></textarea></label>
          <label class="field"><span>التصنيفات (أسماء مفصولة بفواصل — تُنشأ تلقائياً)</span>
            <input name="labels" placeholder="bug, enhancement"></label>
          <div class="actions" style="justify-content:flex-start;">
            <button class="btn primary">${ICON("plus", 14)} فتح المشكلة</button>
            <a class="btn ghost" href="${P.link("issues")}">إلغاء</a>
          </div>
        </form>
      </div>`;
    body().querySelector("#newIssueForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      const f = e.target;
      try {
        const iss = await API.post(`/repos/${P.fullName}/issues`, {
          title: f.title.value.trim(), body: f.body.value,
          labels: f.labels.value.split(",").map(s => s.trim()).filter(Boolean),
        });
        UI.ok("فُتحت المشكلة");
        location.href = `issues.html?repo=${encodeURIComponent(P.fullName)}&n=${iss.issue?.number ?? iss.number}`;
      } catch (err) { UI.err(err); }
    });
  }

  /* ================= تفاصيل مشكلة ================= */
  async function renderDetail(n) {
    body().innerHTML = UI.skeleton(4);
    try {
      const [d, labelsData] = await Promise.all([
        API.get(`/repos/${P.fullName}/issues/${n}`),
        API.get(`/repos/${P.fullName}/labels`).catch(() => ({ labels: [] })),
      ]);
      const i = d.issue;
      const canToggle = P.canWrite || (API.Store.user && i.author === API.Store.user.username);
      const repoLabels = labelsData.labels || [];
      const mstoneData = canToggle
        ? await API.get(`/repos/${P.fullName}/milestones`).catch(() => ({ milestones: [] }))
        : { milestones: [] };

      /* بطاقة التنظيم الجانبية (تصنيفات/محطة/مسؤولون) */
      const orgCard = canToggle ? `
        <aside class="issue-aside">
          <div class="card">
            <h3 style="font-size:.95rem;">${ICON("settings", 14)} التنظيم</h3>
            <div class="aside-field">
              <span class="muted">التصنيفات</span>
              <div class="label-picker">
                ${repoLabels.map(l => {
                  const on = (i.labels || []).includes(l.name);
                  return `<button type="button" class="chip toggle ${on ? "on" : ""}" data-label="${UI.esc(l.name)}"
                            data-color="${UI.esc(l.color || "#6c8cff")}" style="${on ? `--chip-c:${UI.esc(l.color || "#6c8cff")}` : ""}">
                            <span class="dot" style="background:${UI.esc(l.color || "#6c8cff")}"></span>${UI.esc(l.name)}</button>`;
                }).join("") || `<span class="muted">لا تصنيفات معرّفة — أنشئها من الإعدادات</span>`}
              </div>
            </div>
            <div class="aside-field">
              <span class="muted">المحطة</span>
              <select id="msSelect">
                <option value="">— بلا محطة —</option>
                ${(mstoneData.milestones || []).map(m =>
                  `<option value="${UI.esc(m.title)}" ${i.milestone === m.title ? "selected" : ""}>${UI.esc(m.title)} (${m.open_count ?? 0}/${(m.open_count ?? 0) + (m.closed_count ?? 0)})</option>`).join("")}
              </select>
            </div>
            <div class="aside-field">
              <span class="muted">المسؤولون</span>
              <div class="row-item" style="flex-wrap:wrap; gap:6px; padding:0;">
                ${(i.assignees || []).map(a => `
                  <span class="chip on">${UI.avatar(a, "xs")} ${UI.esc(a)}
                    <button type="button" class="icon-btn" data-rm-assignee="${UI.esc(a)}" title="إزالة">${ICON("x", 11)}</button></span>`).join("")
                  || `<span class="muted">لا مسؤولين</span>`}
              </div>
              <form id="addAssigneeForm" class="inline-form">
                <input name="username" placeholder="اسم مستخدم…" required>
                <button class="btn xs">${ICON("plus", 12)}</button>
              </form>
            </div>
          </div>
        </aside>` : "";

      body().innerHTML = `
        <div class="row-item" style="margin-bottom:14px;">
          <h1 style="margin:0; font-size:1.35rem;">${UI.esc(i.title)}</h1>
          <span class="muted mono">#${i.number}</span>
          ${UI.stateBadge(i.state)}
          ${i.milestone ? `<span class="chip on">${ICON("pin", 12)} ${UI.esc(i.milestone)}</span>` : ""}
          <a class="btn ghost sm" style="margin-inline-start:auto;" href="${P.link("issues")}">${ICON("arrow", 13)} كل المشاكل</a>
        </div>
        <div class="muted" style="margin-bottom:14px;">
          ${ICON("issue", 14)} <b>${UI.esc(i.author || "مجهول")}</b> فتحها ${UI.ago(i.created_at)}
          ${i.labels && i.labels.length ? " · " + i.labels.map(l => {
            const meta = repoLabels.find(x => x.name === l);
            return `<span class="chip on"><span class="dot" style="background:${UI.esc(meta?.color || "#6c8cff")}"></span>${UI.esc(l)}</span>`;
          }).join(" ") : ""}
        </div>
        <div class="issue-grid">
          <div class="issue-main">
            <div class="timeline">
              <div class="timeline-item">
                <div class="tl-avatar">${UI.avatar(i.author || "مجهول")}</div>
                <div class="comment-card">
                  <div class="comment-head"><b>${UI.esc(i.author || "مجهول")}</b> علّق ${UI.ago(i.created_at)}</div>
                  <div class="comment-body">${i.body ? UI.md(i.body) : "<span class='muted'>بدون وصف</span>"}</div>
                </div>
              </div>
              ${(d.comments || []).map(c => `
                <div class="timeline-item">
                  <div class="tl-avatar">${UI.avatar(c.author || "مجهول")}</div>
                  <div class="comment-card">
                    <div class="comment-head"><b>${UI.esc(c.author || "مجهول")}</b> علّق ${UI.ago(c.created_at)}</div>
                    <div class="comment-body">${UI.md(c.body || "")}</div>
                  </div>
                </div>`).join("")}
              ${(d.comments || []).length === 0 ? `<div class="event-line">${ICON("mail", 14)} لا تعليقات بعد — كن أول المتفاعلين</div>` : ""}
            </div>
            <div class="card" style="margin-top:16px;">
              <h3>أضف تعليقاً</h3>
              <form id="cmtForm">
                <label class="field"><textarea name="body" rows="4" required placeholder="اكتب تعليقك… يدعم Markdown"></textarea></label>
                <div class="actions" style="justify-content:flex-start;">
                  <button class="btn primary">${ICON("mail", 14)} نشر التعليق</button>
                  ${canToggle ? `<button type="button" class="btn ${i.state === "open" ? "danger" : "success"}" id="toggleState">
                    ${i.state === "open" ? ICON("x-circle", 14) + " إغلاق المشكلة" : ICON("check-circle", 14) + " إعادة الفتح"}</button>` : ""}
                </div>
              </form>
            </div>
          </div>
          ${orgCard}
        </div>`;

      body().querySelector("#cmtForm").addEventListener("submit", async (e) => {
        e.preventDefault();
        try {
          await API.post(`/repos/${P.fullName}/issues/${n}/comments`, { body: e.target.body.value });
          UI.ok("نُشر التعليق"); renderDetail(n);
        } catch (err) { UI.err(err); }
      });
      const tg = body().querySelector("#toggleState");
      if (tg) tg.addEventListener("click", async () => {
        try {
          await API.patch(`/repos/${P.fullName}/issues/${n}`, { state: i.state === "open" ? "closed" : "open" });
          UI.ok(i.state === "open" ? "أُغلقت المشكلة" : "أُعيد فتح المشكلة");
          renderDetail(n);
        } catch (err) { UI.err(err); }
      });

      /* ---------- التنظيم ---------- */
      if (!canToggle) return;
      body().querySelectorAll("[data-label]").forEach(chip => {
        chip.addEventListener("click", async () => {
          const name = chip.dataset.label;
          const cur = new Set(i.labels || []);
          cur.has(name) ? cur.delete(name) : cur.add(name);
          try {
            await API.patch(`/repos/${P.fullName}/issues/${n}`, { labels: [...cur] });
            UI.ok(cur.has(name) ? "أُضيف التصنيف" : "أُزيل التصنيف");
            renderDetail(n);
          } catch (err) { UI.err(err); }
        });
      });
      body().querySelector("#msSelect")?.addEventListener("change", async (e) => {
        try {
          await API.patch(`/repos/${P.fullName}/issues/${n}`, { milestone: e.target.value });
          UI.ok("حُدّثت المحطة"); renderDetail(n);
        } catch (err) { UI.err(err); }
      });
      body().querySelectorAll("[data-rm-assignee]").forEach(b => b.addEventListener("click", async () => {
        try {
          await API.patch(`/repos/${P.fullName}/issues/${n}`,
            { assignees: (i.assignees || []).filter(a => a !== b.dataset.rmAssignee) });
          UI.ok("أُزيل المسؤول"); renderDetail(n);
        } catch (err) { UI.err(err); }
      }));
      body().querySelector("#addAssigneeForm")?.addEventListener("submit", async (e) => {
        e.preventDefault();
        const u = e.target.username.value.trim();
        if (!u) return;
        try {
          await API.patch(`/repos/${P.fullName}/issues/${n}`,
            { assignees: [...new Set([...(i.assignees || []), u])] });
          UI.ok("أُضيف المسؤول"); renderDetail(n);
        } catch (err) { UI.err(err); }
      });
    } catch (e) { body().innerHTML = UI.empty("warn", e.message); }
  }
})();
