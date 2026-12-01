/* AtherCodeGit — الكروم المشترك لصفحات المستودع (رأس + تبويبات + مبدّل فرع).
   كل صفحة فرعية تشمل هذا الملف ثم تنفّذ منطقها الخاص عبر RepoPage.ready(). */
(function () {
  const params = new URLSearchParams(location.search);
  const fullName = params.get("repo") || "";

  const RepoPage = {
    fullName,
    repo: null,
    ref: params.get("ref") || "",
    path: params.get("path") || "",
    params,

    /* هل يستطيع المستخدم الحالي الكتابة على المستودع؟ */
    get canWrite() { return !!(this.repo && this.repo.permissions && this.repo.permissions.write); },

    /* تبويبات صفحات المستودع — تنقل فعلي بين الصفحات (Multi-Page) */
    TABS: [
      ["repo.html", "code", "الكود", "code"],
      ["commits.html", "commits", "الالتزامات", "commit"],
      ["branches.html", "branches", "الفروع", "branch"],
      ["issues.html", "issues", "المشاكل", "issue"],
      ["pulls.html", "pulls", "طلبات الدمج", "pull"],
      ["releases.html", "releases", "الإصدارات", "tag"],
      ["stats.html", "stats", "المساهمون", "activity"],
      ["webhooks.html", "webhooks", "الويبهوك", "hook"],
      ["ci.html", "ci", "CI", "play"],
      ["repo-settings.html", "settings", "الإعدادات", "settings"],
    ],

    link(tabKey, extra = {}) {
      const t = this.TABS.find(x => x[1] === tabKey);
      if (!t) return "#";
      const q = new URLSearchParams({ repo: this.fullName, ...extra });
      if (tabKey === "code" && extra.ref === undefined && this.ref) q.set("ref", this.ref);
      return t[0] + "?" + q.toString();
    },

    /* يرسم الرأس وشريط التبويبات ويحمّل المستودع ثم يستدعي cb */
    async ready(activeTab, cb) {
      const head = document.getElementById("repoHead");
      if (!fullName) {
        if (head) head.innerHTML = UI.blankslate("repo", "لم يُحدد مستودع",
          "اختر مستودعاً من قائمة مستودعاتك للمتابعة.",
          `<a class="btn primary" href="repos.html">قائمة المستودعات</a>`);
        return;
      }
      if (head) head.innerHTML = UI.skeleton(2, "h-lg");
      try {
        this.repo = await API.get(`/repos/${fullName}`);
        if (!this.ref) this.ref = this.repo.default_branch || "main";
        this.renderHead();
        this.renderSubnav(activeTab);
        cb && cb();
      } catch (e) {
        if (head) head.innerHTML = UI.blankslate("warn", "تعذر فتح المستودع", e.message,
          `<a class="btn" href="repos.html">رجوع للمستودعات</a>`);
        const body = document.getElementById("pageBody");
        if (body) body.innerHTML = "";
      }
    },

    renderHead() {
      const head = document.getElementById("repoHead");
      if (!head) return;
      const r = this.repo;
      head.innerHTML = `
        <div class="repo-head">
          ${ICON("repo", 22)}
          <h1><a class="owner" href="user.html?u=${encodeURIComponent(r.owner)}">${UI.esc(r.owner)}</a><span class="owner"> / </span>${UI.esc(r.name)}</h1>
          ${UI.stateBadge(r.visibility)}
          ${r.fork_parent ? `<a class="badge accent" style="text-decoration:none;" href="repo.html?repo=${encodeURIComponent(r.fork_parent)}" title="تفريخ من ${UI.esc(r.fork_parent)}">${ICON("fork", 12)} مفترَخ</a>` : ""}
          <div class="end" style="margin-inline-start:auto; display:flex; gap:8px; flex-wrap:wrap;">
            <button class="btn sm" id="starBtn">${ICON("star", 14)} ${r.stars_count}</button>
            <button class="btn sm" id="forkBtn" title="تفريخ المستودع">${ICON("fork", 14)} ${r.forks_count}</button>
            <button class="btn sm" id="watchBtn">${ICON("eye", 14)} متابعة</button>
            <button class="btn sm ghost" id="copyClone">${ICON("copy", 14)} استنساخ</button>
            ${this.canWrite ? `<a class="btn sm ghost" href="repo-settings.html?repo=${encodeURIComponent(r.full_name)}">${ICON("settings", 14)}</a>` : ""}
          </div>
        </div>
        <div class="repo-sub">
          ${r.description ? `<span>${UI.esc(r.description)}</span>` : `<span class="muted">بدون وصف</span>`}
          ${r.topics && r.topics.length ? r.topics.map(t => `<span class="badge accent">${UI.esc(t)}</span>`).join("") : ""}
        </div>`;
      document.getElementById("copyClone").addEventListener("click", () => {
        UI.modal(`
          <h3>استنساخ ${UI.esc(r.full_name)}</h3>
          <label class="field"><span>عبر HTTPS (استخدم توكنك أو كلمة مرورك كاسم مستخدم)</span>
            <div class="inline-form">
              <input class="mono" readonly value="${UI.esc(r.clone_url_http || API.cloneUrl(r.full_name))}">
              ${UI.copyBtn(r.clone_url_http || API.cloneUrl(r.full_name))}
            </div></label>
          <label class="field"><span>أو أمر جاهز</span>
            <div class="inline-form">
              <input class="mono" readonly value="git clone ${UI.esc((r.clone_url_http || API.cloneUrl(r.full_name)).replace("<token>", "TOKEN"))}">
              ${UI.copyBtn(`git clone ${(r.clone_url_http || API.cloneUrl(r.full_name)).replace("<token>", "TOKEN")}`)}
            </div></label>
          <label class="field"><span>أو نزّل أرشيفاً للفرع ${UI.esc(P.ref || r.default_branch || "main")}</span>
            <div class="actions" style="justify-content:flex-start;">
              <button class="btn sm" id="dlZip">${ICON("download", 14)} تنزيل ZIP</button>
              <button class="btn sm" id="dlTgz">${ICON("download", 14)} تنزيل tar.gz</button>
            </div></label>
          <div class="actions"><button class="btn primary" data-close>تم</button></div>`);
        document.getElementById("dlZip")?.addEventListener("click", () =>
          UI.download(`/repos/${r.full_name}/archive?ref=${encodeURIComponent(P.ref || r.default_branch || "main")}&format=zip`,
            `${r.name}-${P.ref || r.default_branch || "main"}.zip`));
        document.getElementById("dlTgz")?.addEventListener("click", () =>
          UI.download(`/repos/${r.full_name}/archive?ref=${encodeURIComponent(P.ref || r.default_branch || "main")}&format=tar.gz`,
            `${r.name}-${P.ref || r.default_branch || "main"}.tar.gz`));
      });
      document.getElementById("starBtn").addEventListener("click", async () => {
        try {
          const res = await API.post(`/repos/${fullName}/star`);
          document.getElementById("starBtn").innerHTML = `${ICON("star", 14)} ${res.stars_count}`;
          UI.ok(res.starred ? "أضفت نجمة" : "أزلت النجمة");
        } catch (e) { UI.err(e); }
      });
      document.getElementById("watchBtn").addEventListener("click", async () => {
        try { const res = await API.post(`/repos/${fullName}/watch`); UI.ok(res.watching ? "أنت متابع الآن" : "تم إلغاء المتابعة"); }
        catch (e) { UI.err(e); }
      });
      document.getElementById("forkBtn").addEventListener("click", () => this.forkModal());
    },

    /* تفريخ المستودع + شبكة التفريخات (كلاهما حقيقي عبر API) */
    forkModal() {
      const r = this.repo;
      const me = API.Store.user;
      API.get(`/repos/${fullName}/forks`).then(d => {
        UI.modal(`
          <h3>${ICON("fork", 17)} تفريخ ${UI.esc(r.full_name)}</h3>
          <p class="muted" style="margin:0 0 10px;">سيتُنشأ مستودع مستقل بحسابك يضم الفروع الحالية. الكائنات تُنسخ من التجمع عند الطلب.</p>
          <div class="actions" style="justify-content:flex-start;">
            <button class="btn primary" id="doFork">${ICON("fork", 14)} فرّخه باسم ${UI.esc(me?.username || "حسابك")}</button>
            <button class="btn ghost" data-close>إلغاء</button>
          </div>
          <div id="forkMsg" style="margin-top:10px;"></div>
          <h4 style="margin:16px 0 6px;">التفريخات الحالية (${d.total})</h4>
          <div class="list">
            ${(d.forks || []).map(f => `
              <a class="row-item" href="repo.html?repo=${encodeURIComponent(f.full_name)}" style="text-decoration:none; color:inherit;">
                ${ICON("repo", 16)}
                <b class="grow">${UI.esc(f.full_name)}</b>
                ${UI.stateBadge(f.visibility)}
                <span class="muted">${f.stars_count} نجمة</span>
              </a>`).join("") || `<div class="muted">لا تفريخات بعد</div>`}
          </div>`);
        document.getElementById("doFork").addEventListener("click", async () => {
          const msg = document.getElementById("forkMsg");
          msg.innerHTML = `<div class="banner">${ICON("refresh", 14)} جارٍ التفريخ…</div>`;
          try {
            const nf = await API.post(`/repos/${fullName}/fork`);
            msg.innerHTML = `<div class="banner ok">تم الإنشاء — جارٍ الانتقال…</div>`;
            UI.ok("تم التفريخ بنجاح");
            setTimeout(() => location.href = "repo.html?repo=" + encodeURIComponent(nf.full_name), 700);
          } catch (e) { msg.innerHTML = `<div class="banner err">${UI.esc(e.message)}</div>`; }
        });
      }).catch(e => UI.err(e));
    },

    renderSubnav(activeTab) {
      const nav = document.getElementById("repoSubnav");
      if (!nav) return;
      const links = this.TABS
        .filter(([href]) => href !== "repo-settings.html" || this.canWrite)
        .map(([href, key, label, ic]) =>
          `<a href="${this.link(key)}" class="${key === activeTab ? "active" : ""}">${ICON(ic, 15)} ${label}</a>`)
        .join("");
      nav.innerHTML = `<div class="inner">${links}
        <span class="spacer"></span>
        <span style="display:flex; align-items:center; gap:8px; padding:8px 0;">
          <button class="btn sm" id="repoSearchBtn" title="بحث داخل المستودع">${ICON("search", 14)} بحث</button>
          ${this.branchSwitcher("subnavRef")}
        </span></div>`;
      this.bindBranchSwitcher("subnavRef", (ref) => {
        location.href = this.link(activeTab, { ref });
      });
      document.getElementById("repoSearchBtn")?.addEventListener("click", () => this.searchModal());
    },

    /* بحث داخل المستودع (مسارات + محتوى) — نتيجة حقيقية من الخلفية */
    searchModal() {
      UI.modal(`
        <h3>${ICON("search", 16)} بحث داخل ${UI.esc(this.fullName)}</h3>
        <form id="rsForm" class="inline-form">
          <label class="field" style="flex:2;"><span>استعلام (مسار أو محتوى)</span>
            <input name="q" required placeholder="مثال: def notify أو settings.py"></label>
          <button class="btn primary" style="margin-bottom:2px;">بحث</button>
        </form>
        <div id="rsOut" class="list" style="margin-top:10px;"></div>`, { wide: true });
      const out = document.getElementById("rsOut");
      document.getElementById("rsForm").addEventListener("submit", async (e) => {
        e.preventDefault();
        const q = e.target.q.value.trim();
        if (!q) return;
        out.innerHTML = UI.skeleton(2, "h-sm");
        try {
          const r = await API.get(`/repos/${this.fullName}/search?q=${encodeURIComponent(q)}&ref=${encodeURIComponent(this.ref)}`);
          const rows = [
            ...(r.path_matches || []).map(p => `
              <a class="row-item" style="text-decoration:none; color:inherit;" href="repo.html?repo=${encodeURIComponent(this.fullName)}&ref=${encodeURIComponent(this.ref)}&path=${encodeURIComponent(p)}&view=file">
                ${ICON("file", 15)} <span class="mono grow" style="direction:ltr;">${UI.esc(p)}</span>${UI.badge("accent", "مسار")}</a>`),
            ...(r.code_matches || []).map(m => `
              <a class="row-item" style="text-decoration:none; color:inherit;" href="repo.html?repo=${encodeURIComponent(this.fullName)}&ref=${encodeURIComponent(this.ref)}&path=${encodeURIComponent(m.path)}&view=file&line=${m.line}">
                ${ICON("code", 15)}
                <span class="grow"><span class="mono" style="direction:ltr; display:inline-block;">${UI.esc(m.path)}:${m.line}</span>
                <div class="sub mono" style="direction:ltr; text-align:left;">${UI.esc(m.text)}</div></span></a>`),
          ];
          out.innerHTML = rows.join("") ||
            `<div class="muted">لا نتائج — جرب استعلاماً آخر (${r.file_count} ملف فُحص)</div>` +
            (r.truncated ? `<div class="banner warn">تُقطع النتائج — حدّد استعلاماً أدق</div>` : "");
        } catch (err) { out.innerHTML = `<div class="banner err">${UI.esc(err.message)}</div>`; }
      });
      setTimeout(() => document.getElementById("rsForm")?.q.focus(), 60);
    },

    /* مبدّل فروع عام — يستدعيه كل صفحة برغبتها */
    branchSwitcher(id, currentRef) {
      const cur = currentRef || this.ref;
      return `
        <div class="menu-wrap">
          <button class="btn sm" id="${id}">${ICON("branch", 14)} ${UI.esc(cur)} ${ICON("chevron-down", 12)}</button>
        </div>`;
    },

    bindBranchSwitcher(id, onPick) {
      const btn = document.getElementById(id);
      if (!btn) return;
      btn.addEventListener("click", async (e) => {
        e.stopPropagation();
        let menu = btn.parentElement.querySelector(".menu");
        if (menu) { menu.remove(); return; }
        document.querySelectorAll(".menu.open").forEach(m => m.remove());
        menu = document.createElement("div");
        menu.className = "menu open";
        menu.innerHTML = `<div class="menu-head">الفروع</div>${UI.skeleton(2, "h-sm")}`;
        btn.parentElement.appendChild(menu);
        menu.addEventListener("click", (ev) => ev.stopPropagation());
        try {
          const data = await API.get(`/repos/${this.fullName}/branches`);
          menu.innerHTML = `<div class="menu-head">تبديل الفرع</div>` + data.branches.map(b =>
            `<button class="${b.name === this.ref ? "sel" : ""}" data-branch="${UI.esc(b.name)}">
               ${ICON("branch", 13)} ${UI.esc(b.name)} ${b.is_default ? UI.badge("accent", "افتراضي") : ""}</button>`).join("");
          menu.querySelectorAll("[data-branch]").forEach(b =>
            b.addEventListener("click", () => { menu.remove(); onPick(b.dataset.branch); }));
        } catch (err) {
          menu.innerHTML = `<div class="muted" style="padding:8px 12px;">${UI.esc(err.message)}</div>`;
        }
        setTimeout(() => document.addEventListener("click", () => menu && menu.remove()), 10);
      });
    },

    refresh() { location.reload(); },
  };

  window.RepoPage = RepoPage;
})();
