/* AtherCodeGit — صفحة طلبات الدمج: قائمة، طلب جديد بمقارنة فروع، تفاصيل بالفرق والمراجعات والدمج. */
(function () {
  if (!UI.requireAuth()) return;
  UI.mount("repos.html");
  const P = RepoPage;
  const body = () => document.getElementById("pageBody");
  const params = P.params;
  const num = params.get("n");
  const STATE_AR = { open: "مفتوح", merged: "مدموج", closed: "مغلق" };

  P.ready("pulls", () => {
    if (num) renderDetail(+num);
    else if (params.get("new") === "1") renderNew();
    else renderList();
  });

  /* ================= القائمة ================= */
  async function renderList() {
    body().innerHTML = UI.skeleton(4);
    try {
      const prs = await API.get(`/repos/${P.fullName}/pulls`);
      const list = prs.pull_requests || [];
      body().innerHTML = `
        <div class="row-item" style="margin-bottom:14px;">
          <h2 style="margin:0;">طلبات الدمج</h2>
          <button class="btn primary" id="newPR" style="margin-inline-start:auto;">${ICON("pull", 14)} طلب دمج جديد</button>
        </div>
        <div class="card"><div class="list">
          ${list.map(p => `
            <div class="row-item">
              ${ICON(p.state === "merged" ? "pull-merged" : "pull", 18)}
              <div class="grow">
                <a class="title" href="pulls.html?repo=${encodeURIComponent(P.fullName)}&n=${p.number}">#${p.number} · ${UI.esc(p.title)}</a>
                <div class="sub mono">${UI.esc(p.source_branch)} ← ${UI.esc(p.target_branch)}
                  · ${p.approvals} موافقة · ${UI.esc(p.author || "مجهول")}</div>
                ${(p.labels || []).length ? `<div class="label-row">${p.labels.map(l =>
                  `<span class="label-chip static">${UI.esc(l)}</span>`).join("")}</div>` : ""}
              </div>
              ${UI.stateBadge(p.state)}
            </div>`).join("") || UI.blankslate("pull", "لا طلبات دمج بعد",
              "ادفع فرعاً من فرع ميزة ثم افتح أول طلب دمج لدمجه في الفرع الرئيسي.")}
        </div></div>`;
      document.getElementById("newPR").addEventListener("click", () =>
        location.href = "pulls.html?repo=" + encodeURIComponent(P.fullName) + "&new=1");
    } catch (e) { body().innerHTML = UI.empty("warn", e.message); }
  }

  /* ================= طلب جديد مع معاينة المقارنة ================= */
  async function renderNew() {
    body().innerHTML = UI.skeleton(4);
    try {
      const [branches, labelsRes] = await Promise.all([
        API.get(`/repos/${P.fullName}/branches`),
        API.get(`/repos/${P.fullName}/labels`).catch(() => ({ labels: [] })),
      ]);
      const brs = branches.branches || [];
      const labels = labelsRes.labels || [];
      const src = params.get("source") || brs.find(b => !b.is_default)?.name || P.ref;
      const tgt = params.get("target") || P.repo.default_branch || "main";
      body().innerHTML = `
        <a class="btn ghost sm" style="margin-bottom:14px;" href="${P.link("pulls")}">${ICON("arrow", 13)} رجوع للقائمة</a>
        <div class="card pad-lg">
          <h3>${ICON("pull", 17)} طلب دمج جديد</h3>
          <div class="inline-form" style="margin-bottom:14px;">
            <label class="field"><span>من فرع</span>
              <select id="srcSel">${brs.map(b => `<option value="${UI.esc(b.name)}" ${b.name === src ? "selected" : ""}>${UI.esc(b.name)}</option>`).join("")}</select></label>
            <span style="padding-bottom:12px;">${ICON("arrow", 16)}</span>
            <label class="field"><span>إلى فرع</span>
              <select id="tgtSel">${brs.map(b => `<option value="${UI.esc(b.name)}" ${b.name === tgt ? "selected" : ""}>${UI.esc(b.name)}</option>`).join("")}</select></label>
            <button class="btn" id="cmpBtn" style="margin-bottom:2px;">${ICON("refresh", 14)} مقارنة</button>
          </div>
          <div id="cmpBox"></div>
          <form id="prForm" style="margin-top:14px;">
            <label class="field"><span>العنوان</span><input name="title" required placeholder="ماذا يضيف هذا الطلب؟"></label>
            <label class="field"><span>الوصف — يدعم Markdown</span><textarea name="body" rows="5"></textarea></label>
            ${labels.length ? `
            <div class="field"><span>التصنيفات (اختياري)</span>
              <div class="label-picker" id="labelPicker">
                ${labels.map(l => `<button type="button" class="label-chip"
                  data-name="${UI.esc(l.name)}" style="--lc:${UI.esc(l.color || "var(--accent)")}">
                  <i></i>${UI.esc(l.name)}</button>`).join("")}
              </div></div>` : ""}
            <div class="actions" style="justify-content:flex-start;">
              <button class="btn primary">${ICON("pull", 14)} فتح الطلب</button>
              <a class="btn ghost" href="${P.link("pulls")}">إلغاء</a>
            </div>
          </form>
        </div>`;
      const doCompare = async () => {
        const s = document.getElementById("srcSel").value, t = document.getElementById("tgtSel").value;
        const box = document.getElementById("cmpBox");
        if (s === t) { box.innerHTML = `<div class="banner warn">${ICON("warn", 16)} المصدر والهدف متطابقان</div>`; return; }
        box.innerHTML = UI.skeleton(3);
        try {
          const cmp = await API.get(`/repos/${P.fullName}/compare?source=${encodeURIComponent(s)}&target=${encodeURIComponent(t)}`);
          const diff = cmp.diff || cmp;
          box.innerHTML = `
            <div class="card" style="background:var(--bg-soft);">
              <div class="row-item">
                <span class="diff-meta add">+${diff.total_additions ?? 0}</span>
                <span class="diff-meta del">−${diff.total_deletions ?? 0}</span>
                <span class="muted">${UI.n((diff.files || []).length, "ملف واحد", "ملفان", "ملف")} · ${UI.n((cmp.commits || []).length, "التزام واحد", "التزامان", "التزامات")}</span>
                ${cmp.mergeable ? UI.badge(cmp.mergeable.state === "clean" ? "ok" : "down", cmp.mergeable.state === "clean" ? "قابل للدمج بلا تعارض" : "تعارضات") : ""}
              </div>
              ${UI.renderDiffFiles(diff.files || [], { limit: 6 })}
            </div>`;
        } catch (e) { box.innerHTML = `<div class="banner err">${ICON("warn", 16)} ${UI.esc(e.message)}</div>`; }
      };
      document.getElementById("cmpBtn").addEventListener("click", doCompare);
      doCompare();
      /* مُنتقي التصنيفات: تبديل الاختيار بالنقر */
      const picker = document.getElementById("labelPicker");
      if (picker) picker.querySelectorAll(".label-chip").forEach(ch =>
        ch.addEventListener("click", () => ch.classList.toggle("sel")));
      body().querySelector("#prForm").addEventListener("submit", async (e) => {
        e.preventDefault();
        const f = e.target;
        const s = document.getElementById("srcSel").value, t = document.getElementById("tgtSel").value;
        if (s === t) { UI.err("المصدر والهدف متطابقان"); return; }
        const chosen = picker ? [...picker.querySelectorAll(".label-chip.sel")]
          .map(b => b.dataset.name) : [];
        try {
          const pr = await API.post(`/repos/${P.fullName}/pulls`, {
            source_branch: s, target_branch: t, title: f.title.value.trim(), body: f.body.value,
            ...(chosen.length ? { labels: chosen } : {}),
          });
          UI.ok(`فُتح الطلب #${pr.pull_request?.number ?? pr.number}`);
          location.href = `pulls.html?repo=${encodeURIComponent(P.fullName)}&n=${pr.pull_request?.number ?? pr.number}`;
        } catch (err) { UI.err(err); }
      });
    } catch (e) { body().innerHTML = UI.empty("warn", e.message); }
  }

  /* ================= تفاصيل طلب دمج ================= */
  async function renderDetail(n) {
    body().innerHTML = UI.skeleton(5);
    try {
      const [d, cdata] = await Promise.all([
        API.get(`/repos/${P.fullName}/pulls/${n}`),
        API.get(`/repos/${P.fullName}/pulls/${n}/comments`).catch(() => ({ comments: [] })),
      ]);
      const p = d.pull_request;
      const mergeable = p.mergeable && p.mergeable.state === "clean";
      const ffOk = mergeable && p.mergeable.fast_forward;
      const isAuthor = API.Store.user && p.author === API.Store.user.username;
      const canResolve = P.canWrite || isAuthor;
      /* خريطة خيوط التعليقات السطرية: "path|side|line" → [الجذر، الردود...] */
      const all = cdata.comments || [];
      const threadMap = new Map();
      for (const root of all.filter(c => !c.in_reply_to)) {
        threadMap.set(`${root.file_path}|${root.side}|${root.line}`,
          [root, ...all.filter(c => c.in_reply_to === root.id)]);
      }
      body().innerHTML = `
        <div class="row-item" style="margin-bottom:10px;">
          <h1 style="margin:0; font-size:1.35rem;">${UI.esc(p.title)}</h1>
          <span class="muted mono">#${p.number}</span>
          ${UI.stateBadge(p.state)}
          ${p.state === "open" && p.mergeable ? UI.badge(mergeable ? "ok" : "down", mergeable ? `قابل للدمج${ffOk ? " — حتى سريع FF" : " — دمج ثلاثي"}` : "تعارضات") : ""}
          <a class="btn ghost sm" style="margin-inline-start:auto;" href="${P.link("pulls")}">${ICON("arrow", 13)} كل الطلبات</a>
        </div>
        <div class="muted" style="margin-bottom:14px;">
          <b>${UI.esc(p.author || "مجهول")}</b> يطلب دمج <code class="inline mono">${UI.esc(p.source_branch)}</code>
          ${ICON("arrow", 12)} <code class="inline mono">${UI.esc(p.target_branch)}</code>
          · فُتح ${UI.ago(p.created_at)}
          ${p.merge_commit_sha ? ` · دُمج بـ <code class="inline mono">${UI.esc(p.merge_commit_sha.slice(0, 10))}</code> (${p.merge_method_used === "fast_forward" ? "دمج سريع" : "دمج ثلاثي"})` : ""}
        </div>

        ${p.state === "open" && P.canWrite ? `
          <div class="card" style="margin-bottom:16px; border-color:var(--border);">
            <div class="row-item" style="flex-wrap:wrap;">
              <div class="grow">
                <b>إجراءات المراجعة</b>
                <div class="sub">${mergeable ? (ffOk ? "الفرع الهدف أصل مباشر — متاح الدمج السريع والثلاثي" : "الفرق نظيف — الدمج الثلاثي متاح (سريع غير ممكن)") : "هناك تعارضات — حلّها بالدفع على الفرع المصدر"}</div>
              </div>
              <label class="field" style="min-width:180px;"><span>طريقة الدمج</span>
                <select id="mergeMethod">
                  <option value="merge" ${ffOk ? "" : "selected"}>دمج ثلاثي (التزام دمج)</option>
                  <option value="fast_forward" ${ffOk ? "selected" : "disabled"}>دمج سريع Fast-forward</option>
                </select></label>
              <button class="btn success" id="mergeBtn" ${mergeable ? "" : "disabled"}>${ICON("pull-merged", 15)} دمج الطلب</button>
              <button class="btn danger" id="closePRBtn">${ICON("x-circle", 14)} إغلاق</button>
            </div>
          </div>` : ""}
        ${p.state === "closed" && (isAuthor || P.canWrite) ? `
          <div class="card" style="margin-bottom:16px;">
            <div class="row-item">
              <div class="grow"><b>الطلب مغلق</b><div class="sub">يمكن إعادة فتحه ما دام غير مدموج</div></div>
              <button class="btn" id="reopenPRBtn">${ICON("refresh", 14)} إعادة فتح</button>
            </div>
          </div>` : ""}

        <p style="margin:0 0 14px;"><b>${(d.commits || []).length}</b> التزام
          · <span class="diff-meta add">+${d.diff?.total_additions ?? 0}</span>
          <span class="diff-meta del">−${d.diff?.total_deletions ?? 0}</span>
          · ${UI.n((d.diff?.files || []).length, "ملف واحد", "ملفان", "ملف")}
          ${p.review_comments ? ` · <span class="badge accent">${ICON("mail", 12)} ${UI.n(p.review_comments, "تعليق سطري واحد", "تعليقان سطريان", "تعليقات سطرية")}</span>` : ""}</p>
        ${p.body ? `<div class="card" style="margin-bottom:16px;">${UI.md(p.body)}</div>` : ""}

        <h3 style="margin:14px 0 0;">المراجعات</h3>
        <div class="card" style="margin-top:8px;">
          <div class="list">
            ${(d.reviews || []).map(r => `
              <div class="row-item">
                ${UI.avatar(r.reviewer || "مجهول", "sm")}
                <b>${UI.esc(r.reviewer || "مجهول")}</b>
                ${UI.badge(r.state === "approved" ? "ok" : r.state === "changes_requested" ? "closed" : "accent",
                           { approved: "موافقة", changes_requested: "طلب تغييرات", commented: "تعليق" }[r.state] || r.state)}
                <span class="muted">${UI.esc(r.body || "")}</span>
              </div>`).join("") || `<div class="muted">لا مراجعات بعد</div>`}
          </div>
          ${p.state === "open" ? `
          <hr class="sep">
          <form id="revForm" class="inline-form">
            <label class="field"><span>نوع المراجعة</span>
              <select name="state"><option value="approved">موافقة</option><option value="changes_requested">طلب تغييرات</option><option value="commented">تعليق</option></select></label>
            <label class="field" style="flex:2;"><span>ملاحظة (اختياري)</span><input name="body" placeholder="رأيك في الطلب…"></label>
            <button class="btn primary" style="margin-bottom:2px;">إرسال المراجعة</button>
          </form>` : ""}
        </div>

        <h3 style="margin:18px 0 0;">التغييرات <span class="muted" style="font-size:.8rem;">— انقر أي سطر لإضافة تعليق مراجعة</span></h3>
        ${UI.renderDiffFiles(d.diff?.files || [], { interactive: true, comments: threadMap, canResolve })}`;

      const mb = body().querySelector("#mergeBtn");
      if (mb) mb.addEventListener("click", async () => {
        const method = body().querySelector("#mergeMethod").value;
        const label = method === "fast_forward" ? "دمج سريع (سيرفع المؤشر فقط دون التزام دمج)" : "دمج ثلاثي حقيقي وإنشاء التزام دمج";
        if (!(await UI.confirm("دمج الطلب", `سيُدمج ${p.source_branch} في ${p.target_branch} — ${label}.`, { danger: false, confirmText: "دمج الآن" }))) return;
        mb.disabled = true;
        try {
          const r = await API.post(`/repos/${P.fullName}/pulls/${n}/merge`, { method });
          UI.ok(`دُمج (${r.method === "fast_forward" ? "سريع" : "ثلاثي"}) — ${r.merge_sha.slice(0, 10)}`);
          renderDetail(n);
        } catch (err) { UI.err(err); mb.disabled = false; }
      });
      const rb = body().querySelector("#reopenPRBtn");
      if (rb) rb.addEventListener("click", async () => {
        try { await API.patch(`/repos/${P.fullName}/pulls/${n}/update`, { state: "open" }); UI.ok("أُعيد فتح الطلب"); renderDetail(n); }
        catch (err) { UI.err(err); }
      });
      const cb = body().querySelector("#closePRBtn");
      if (cb) cb.addEventListener("click", async () => {
        if (!(await UI.confirm("إغلاق الطلب", "سيُغلق الطلب دون دمج.", { confirmText: "إغلاق" }))) return;
        try { await API.patch(`/repos/${P.fullName}/pulls/${n}/update`, { state: "closed" }); UI.ok("أُغلق الطلب"); renderDetail(n); }
        catch (err) { UI.err(err); }
      });
      const rf = body().querySelector("#revForm");
      if (rf) rf.addEventListener("submit", async (e) => {
        e.preventDefault();
        try {
          await API.post(`/repos/${P.fullName}/pulls/${n}/review`, { state: rf.state.value, body: rf.body.value });
          UI.ok("سُجلت المراجعة"); renderDetail(n);
        } catch (err) { UI.err(err); }
      });
      bindLineComments(n);
    } catch (e) { body().innerHTML = UI.empty("warn", e.message); }
  }

  /* ================= تعليقات المراجعة السطرية ================= */
  function bindLineComments(n) {
    /* نقر سطر → صندوق تعليق سطري */
    body().querySelectorAll(".diff-row.clickable").forEach(tr => {
      tr.addEventListener("click", (ev) => {
        if (ev.target.closest(".line-thread") || ev.target.closest("form")) return;
        showInlineCommentBox(tr, n);
      });
    });
    /* ردود الخيوط */
    body().querySelectorAll("[data-reply-to]").forEach(f => {
      f.addEventListener("submit", async (e) => {
        e.preventDefault();
        const text = f.body.value.trim();
        if (!text) return;
        try {
          await API.post(`/repos/${P.fullName}/pulls/${n}/comments`,
            { in_reply_to: +f.dataset.replyTo, body: text });
          UI.ok("نُشر الرد"); renderDetail(n);
        } catch (err) { UI.err(err); }
      });
    });
    /* حل المحادثة */
    body().querySelectorAll("[data-resolve]").forEach(b => b.addEventListener("click", async () => {
      b.disabled = true;
      try {
        await API.patch(`/repos/${P.fullName}/pulls/${n}/comments/${b.dataset.resolve}`, { resolved: true });
        UI.ok("حُلّت المحادثة"); renderDetail(n);
      } catch (err) { UI.err(err); b.disabled = false; }
    }));
    /* حذف تعليق */
    body().querySelectorAll("[data-del-comment]").forEach(b => b.addEventListener("click", async () => {
      if (!(await UI.confirm("حذف التعليق", "سيُحذف هذا التعليق من الخيط.", { confirmText: "حذف" }))) return;
      try {
        await API.del(`/repos/${P.fullName}/pulls/${n}/comments/${b.dataset.delComment}`);
        renderDetail(n);
      } catch (err) { UI.err(err); }
    }));
  }

  function showInlineCommentBox(tr, n) {
    body().querySelectorAll(".inline-comment-box").forEach(b => b.remove());
    const box = document.createElement("tr");
    box.className = "inline-comment-box";
    box.innerHTML = `<td colspan="3">
      <form class="inline-form">
        <textarea name="body" rows="3" required
          placeholder="تعليق على السطر ${tr.dataset.line} (${tr.dataset.side === "old" ? "الطرف القديم" : "الطرف الجديد"}) — يدعم Markdown"></textarea>
        <div class="actions" style="justify-content:flex-start;">
          <button class="btn xs primary">${ICON("mail", 12)} نشر التعليق</button>
          <button type="button" class="btn xs ghost" data-cancel>إلغاء</button>
        </div>
      </form></td>`;
    tr.after(box);
    box.querySelector("[data-cancel]").addEventListener("click", () => box.remove());
    box.querySelector("form").addEventListener("submit", async (e) => {
      e.preventDefault();
      const text = e.target.body.value.trim();
      if (!text) return;
      try {
        await API.post(`/repos/${P.fullName}/pulls/${n}/comments`, {
          file_path: tr.dataset.file, line: +tr.dataset.line,
          side: tr.dataset.side, body: text,
        });
        UI.ok("نُشر التعليق السطري");
        renderDetail(n);
      } catch (err) { UI.err(err); }
    });
    box.querySelector("textarea").focus();
  }
})();
