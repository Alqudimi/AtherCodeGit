/* AtherCodeGit — صفحة المستودع الرئيسية: استعراض الكود، README، اللغات، قراءة الملفات.
   الرأس والتبويبات مشتركة عبر repo-page.js — هذه الصفحة تعرض تبويب «الكود» فقط. */
(function () {
  if (!UI.requireAuth()) return;
  UI.mount("repos.html");
  const P = RepoPage;
  const body = () => document.getElementById("pageBody");

  /* حالة الاستعراض: فرع + مسار + وضع (شجرة أو ملف) */
  let viewingFile = false;

  P.ready("code", () => {
    const view = P.params.get("view");
    if (P.path && (view === "file" || P.params.get("file") === "1")) {
      viewingFile = true;
      renderFile(P.path);
    } else {
      renderTree();
    }
  });

  function url(path, ref, isFile) {
    const q = new URLSearchParams({ repo: P.fullName, ref });
    if (path) { q.set("path", path); if (isFile) q.set("view", "file"); }
    return "repo.html?" + q.toString();
  }

  /* ================= شجرة المجلد ================= */
  async function renderTree() {
    viewingFile = false;
    body().innerHTML = UI.skeleton(5);
    try {
      const [tree, commits, langs] = await Promise.all([
        API.get(`/repos/${P.fullName}/tree?ref=${encodeURIComponent(P.ref)}&path=${encodeURIComponent(P.path)}`),
        API.get(`/repos/${P.fullName}/commits?per_page=1`),
        API.get(`/repos/${P.fullName}/languages`).catch(() => ({ languages: [] })),
      ]);
      const last = commits.commits[0];

      /* فتات الخبز */
      const crumbs = P.path ? `
        <div class="breadcrumbs">
          <a href="${url("", P.ref, false)}">${ICON("folder", 14)} ${UI.esc(P.repo.name)}</a>
          ${P.path.split("/").map((part, i, arr) => {
            const sub = arr.slice(0, i + 1).join("/");
            const isLast = i === arr.length - 1;
            return `<span class="sep2">/</span>${isLast ? `<b>${UI.esc(part)}</b>` : `<a href="${url(sub, P.ref, false)}">${UI.esc(part)}</a>`}`;
          }).join("")}
        </div>` : "";

      /* شريط آخر التزام */
      const latest = last ? `
        <div class="latest-commit">
          ${UI.avatar(last.author?.name || "مجهول", "sm")}
          <b>${UI.esc(last.author?.name || "مجهول")}</b>
          <a href="commits.html?repo=${encodeURIComponent(P.fullName)}&ref=${encodeURIComponent(P.ref)}&sha=${UI.esc(last.sha)}">${UI.esc(last.message.split("\n")[0])}</a>
          <span class="mono">${UI.esc(last.sha.slice(0, 10))}</span>
          <span style="margin-inline-start:auto; color:var(--text-dim);">${UI.ago(typeof last.committed_at === "number" ? last.committed_at * 1000 : last.committed_at)}</span>
          <a class="btn sm ghost" href="commits.html?repo=${encodeURIComponent(P.fullName)}&ref=${encodeURIComponent(P.ref)}">${ICON("history", 13)} كل الالتزامات</a>
        </div>` : `
        <div class="banner">${ICON("cloud", 18)} مستودع فارغ — استنسخه وادفع أول التزام:
          <code class="inline">git clone ${UI.esc((P.repo.clone_url_http || API.cloneUrl(P.fullName)).replace("<token>", "TOKEN"))}</code>
        </div>`;

      /* شريط اللغات */
      let langHtml = "";
      const pairs = Object.entries(langs.languages || {}).sort((a, b) => b[1] - a[1]);
      if (pairs.length) {
        const total = pairs.reduce((a, [, v]) => a + v, 0) || 1;
        langHtml = `
          <div class="card" style="margin-top:16px; padding:14px 18px;">
            <div class="lang-bar">${pairs.map(([l, v]) =>
              `<i style="width:${Math.max(2, v / total * 100)}%; background:${UI.langColor(l)}" title="${UI.esc(l)}"></i>`).join("")}</div>
            <div class="lang-legend">${pairs.slice(0, 8).map(([l, v]) =>
              `<span><span class="lang-dot" style="background:${UI.langColor(l)}"></span>${UI.esc(l)} ${Math.round(v / total * 100)}%</span>`).join("")}</div>
          </div>`;
      }

      /* README */
      const readmeItem = !P.path && tree.items.find(i => /^(readme\.md|readme)$/i.test(i.name));
      let readmeHtml = "";
      if (readmeItem) {
        const rd = await API.get(`/repos/${P.fullName}/content?ref=${encodeURIComponent(P.ref)}&path=${encodeURIComponent(readmeItem.path)}`);
        if (rd.encoding === "utf-8") {
          readmeHtml = `
            <div class="card" style="margin-top:16px;">
              <div class="card-head">${ICON("book", 16)} <b>${UI.esc(readmeItem.name)}</b>
                <a class="btn sm ghost" style="margin-inline-start:auto;" href="${url(readmeItem.path, P.ref, true)}">${ICON("code", 13)} المصدر</a></div>
              ${UI.md(rd.content)}
            </div>`;
        }
      }

      body().innerHTML = `
        ${crumbs}
        ${latest}
        <div class="file-grid">
          ${tree.items.map(i => `
            <div class="file-card ${i.type}" data-path="${UI.esc(i.path)}" data-type="${i.type}">
              ${ICON(i.type === "tree" ? "folder" : "file", 18)}
              <span>${UI.esc(i.name)}</span>
              ${i.size != null ? `<span class="size">${UI.bytes(i.size)}</span>` : ""}
            </div>`).join("") || UI.empty("folder", "مجلد فارغ")}
        </div>
        ${langHtml}
        ${readmeHtml}`;

      body().querySelectorAll(".file-card").forEach(el => el.addEventListener("click", () => {
        const p = el.dataset.path;
        if (el.dataset.type === "tree") location.href = url(p, P.ref, false);
        else location.href = url(p, P.ref, true);
      }));
    } catch (e) {
      body().innerHTML = UI.empty("warn", e.message);
    }
  }

  /* ================= عرض ملف ================= */
  function langOf(path) {
    const ext = path.split(".").pop().toLowerCase();
    return ({ py: "python", js: "javascript", ts: "typescript", json: "json", sh: "bash",
              bash: "bash", html: "html", css: "css", sql: "sql", yml: "yaml", yaml: "yaml" })[ext] || "";
  }

  async function renderFile(path) {
    body().innerHTML = UI.skeleton(4);
    try {
      const f = await API.get(`/repos/${P.fullName}/content?ref=${encodeURIComponent(P.ref)}&path=${encodeURIComponent(path)}`);
      const isImage = /\.(png|jpe?g|gif|svg|webp|ico)$/i.test(path);
      const rawUrl = `${CFG.API}/repos/${P.fullName}/content?ref=${encodeURIComponent(P.ref)}&path=${encodeURIComponent(path)}&raw=1`;
      const crumbs = `
        <div class="breadcrumbs">
          <a href="${url("", P.ref, false)}">${ICON("folder", 14)} ${UI.esc(P.repo.name)}</a>
          ${path.split("/").map((part, i, arr) => {
            const sub = arr.slice(0, i + 1).join("/");
            const isLast = i === arr.length - 1;
            return `<span class="sep2">/</span>${isLast ? `<b>${UI.esc(part)}</b>` : `<a href="${url(sub, P.ref, false)}">${UI.esc(part)}</a>`}`;
          }).join("")}
        </div>`;
      let viewer = "";
      if (f.encoding === "utf-8" && !isImage) {
        viewer = UI.codeView(f.content, langOf(path));
      } else if (isImage) {
        viewer = `<div class="card" style="text-align:center;"><img src="${rawUrl}" alt="${UI.esc(path)}" style="max-width:100%; max-height:480px;" loading="lazy"></div>`;
      } else {
        viewer = `<div class="banner">${ICON("download", 16)} ملف ثنائي (${UI.bytes(f.size)}) — <a href="${rawUrl}" target="_blank">تنزيل الخام</a></div>`;
      }
      body().innerHTML = `
        ${crumbs}
        <div class="file-head">
          ${ICON("file", 15)} <b class="mono">${UI.esc(path.split("/").pop())}</b>
          <span class="muted">${UI.bytes(f.size)} · ${UI.esc(f.mode || "100644")} · <span class="mono">${UI.esc((f.sha || "").slice(0, 10))}</span></span>
          <span style="margin-inline-start:auto; display:flex; gap:6px;">
            ${f.encoding === "utf-8" && !isImage ? `<button class="btn ghost sm" id="blameBtn">${ICON("history", 13)} Blame</button>` : ""}
            ${UI.copyBtn(f.encoding === "utf-8" ? f.content : rawUrl, "تم نسخ محتوى الملف")}
            <a class="icon-btn" href="${rawUrl}" target="_blank" title="فتح الخام">${ICON("external", 14)}</a>
          </span>
        </div>
        ${viewer}
        <div style="margin-top:16px;"><a class="btn ghost sm" href="${url(path.split("/").slice(0, -1).join("/"), P.ref, false)}">${ICON("arrow", 13)} رجوع للمجلد</a></div>`;
      const blameBtn = body().querySelector("#blameBtn");
      if (blameBtn) blameBtn.addEventListener("click", () => renderBlame(path, f));
      /* تمييز سطر قادم من نتائج البحث: ?line=N */
      const lineNo = parseInt(P.params.get("line") || "", 10);
      if (lineNo > 0) {
        const target = body().querySelector(`.code-view td.ln[data-ln="${lineNo}"]`)?.parentElement;
        if (target) {
          target.classList.add("line-hl");
          setTimeout(() => target.scrollIntoView({ block: "center" }), 120);
        }
      }
    } catch (e) {
      body().innerHTML = UI.empty("warn", e.message);
    }
  }

  /* ================= عرض Blame (من هو آخر من غيّر كل سطر) ================= */
  async function renderBlame(path, fileData) {
    body().innerHTML = UI.skeleton(4);
    try {
      const [b] = await Promise.all([
        API.get(`/repos/${P.fullName}/blame?ref=${encodeURIComponent(P.ref)}&path=${encodeURIComponent(path)}`),
      ]);
      const cMap = new Map(b.commits.map(c => [c.sha, c]));
      const textLines = String(fileData.content || "").split("\n");
      const rows = b.lines.map((L, i) => {
        const c = cMap.get(L.c) || { sha: L.c, author: "مجهول", message: "", date: null };
        const newGroup = i === 0 || b.lines[i - 1].c !== L.c;
        const meta = newGroup ? `
          <div class="blame-meta">
            <a class="mono blame-sha" href="commits.html?repo=${encodeURIComponent(P.fullName)}&sha=${UI.esc(c.sha)}" title="فتح التزام">${UI.esc(c.sha.slice(0, 8))}</a>
            <b>${UI.esc(c.author)}</b>
            ${c.date ? `<span class="muted">${UI.ago(c.date)}</span>` : ""}
            <span class="blame-msg" title="${UI.esc(c.message)}">${UI.esc(c.message)}</span>
          </div>` : `<div class="blame-meta cont"><span class="muted">⋯</span></div>`;
        return `
          <div class="blame-row" data-line="${L.no}">
            <div class="blame-metacell">${meta}</div>
            <div class="blame-line"><span class="ln">${L.no}</span><code>${UI.hl(textLines[i] ?? "", langOf(path)) || " "}</code></div>
          </div>`;
      }).join("");
      body().innerHTML = `
        <div class="row-item" style="margin-bottom:12px;">
          <h2 style="margin:0; font-size:1.05rem;">${ICON("history", 16)} Blame — ${UI.esc(path)}</h2>
          <span class="muted">الفرع: <code class="inline mono">${UI.esc(P.ref)}</code> · ${UI.n(b.lines.length, "سطر واحد", "سطران", "سطر")}</span>
          <span style="margin-inline-start:auto; display:flex; gap:6px;">
            <button class="btn ghost sm" id="backToFile">${ICON("file", 13)} عرض الملف</button>
          </span>
        </div>
        ${b.truncated ? `<div class="banner warn">${ICON("warn", 16)} تم تحليل أول ${UI.n(b.commits.length, "التزام", "التزامين", "التزامات")} فقط — أسطر أقدم قد تُنسب لرأس السلسلة.</div>` : ""}
        <div class="card" style="padding:0; overflow:hidden;"><div class="blame-view">${rows}</div></div>`;
      body().querySelector("#backToFile").addEventListener("click", () => renderFile(path));
    } catch (e) {
      body().innerHTML = UI.empty("warn", e.message);
    }
  }
})();
