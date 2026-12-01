/* AtherCodeGit — صفحة CI: خطوط التكامل، تشغيل يدوي، تفاصيل خط مع سجلات المهام. */
(function () {
  if (!UI.requireAuth()) return;
  UI.mount("repos.html");
  const P = RepoPage;
  const body = () => document.getElementById("pageBody");
  const params = P.params;
  const pipeId = params.get("p");

  P.ready("ci", () => { pipeId ? renderDetail(+pipeId) : renderList(); });

  const STATUS_AR = { success: "ناجح", failed: "فاشل", running: "يعمل", pending: "بالانتظار", cancelled: "ملغى" };

  async function renderList() {
    body().innerHTML = UI.skeleton(4);
    try {
      const pipes = await API.get(`/repos/${P.fullName}/pipelines`).catch(() => ({ pipelines: [] }));
      const list = pipes.pipelines || [];
      body().innerHTML = `
        <div class="row-item" style="margin-bottom:14px;">
          <h2 style="margin:0;">خطوط التكامل المستمر</h2>
          ${P.canWrite ? `<button class="btn primary" id="triggerBtn" style="margin-inline-start:auto;">${ICON("play", 14)} تشغيل يدوي</button>` : ""}
        </div>
        <div class="banner">${ICON("info", 16)} تُنشأ الخطوط تلقائياً عند الدفع إذا وُجد ملف <code class="inline">.gitforge-ci.yml</code> في جذر المستودع.</div>
        <div class="card" style="margin-bottom:16px;">
          <div class="card-head"><b>مثال على ملف التهيئة</b></div>
          <pre class="codeblock">stages: [test]
jobs:
  unit:
    stage: test
    commands:
      - python app.py
      - pytest -q</pre>
        </div>
        <div class="card"><div class="list">
          ${list.map(pl => `
            <div class="row-item">
              ${ICON("play", 16)}
              <div class="grow">
                <a class="title" href="ci.html?repo=${encodeURIComponent(P.fullName)}&p=${pl.id}">خط #${pl.id}</a>
                <div class="sub mono">${UI.esc((pl.sha || "").slice(0, 10))} · ${UI.esc(pl.ref || "")} · ${UI.esc(pl.trigger)} · ${UI.ago(pl.created_at)}${pl.duration_s != null ? " · " + pl.duration_s + " ث" : ""}</div>
              </div>
              ${UI.stateBadge(pl.status)}
            </div>`).join("") || UI.blankslate("play", "لا خطوط بعد", "أضف .gitforge-ci.yml وادفع لتشتغل أول خط تلقائياً")}
        </div></div>`;
      const tb = document.getElementById("triggerBtn");
      if (tb) tb.addEventListener("click", async () => {
        try {
          const r = await API.post(`/repos/${P.fullName}/pipelines/trigger`, {});
          if (r.id) { UI.ok(`أُطلق الخط #${r.id}`); setTimeout(() => location.href = `ci.html?repo=${encodeURIComponent(P.fullName)}&p=${r.id}`, 600); }
          else UI.err(r.detail || "بدون ملف CI");
        } catch (e) { UI.err(e); }
      });
    } catch (e) { body().innerHTML = UI.empty("warn", e.message); }
  }

  async function renderDetail(id) {
    body().innerHTML = UI.skeleton(4);
    try {
      const pl = await API.get(`/repos/${P.fullName}/pipelines/${id}`);
      body().innerHTML = `
        <a class="btn ghost sm" style="margin-bottom:14px;" href="ci.html?repo=${encodeURIComponent(P.fullName)}">${ICON("arrow", 13)} كل الخطوط</a>
        <div class="card" style="margin-bottom:16px;">
          <div class="row-item">
            <h2 style="margin:0;">خط #${pl.id}</h2>
            ${UI.stateBadge(pl.status)}
            <span style="margin-inline-start:auto;" class="muted mono">${UI.esc((pl.sha || "").slice(0, 12))}</span>
          </div>
          <div class="muted" style="margin-top:6px;">
            ${UI.esc(pl.ref || "")} · مُطلق بـ ${UI.esc(pl.trigger)} · ${UI.date(pl.created_at)}
            ${pl.duration_s != null ? ` · مدة ${pl.duration_s} ثانية` : ""}
          </div>
          <a class="mono" style="font-size:.85rem;" href="commits.html?repo=${encodeURIComponent(P.fullName)}&sha=${UI.esc(pl.sha)}">عرض الالتزام ↗</a>
        </div>
        ${(pl.jobs || []).map(j => `
          <div class="card" style="margin-bottom:12px;">
            <div class="card-head">
              ${ICON(j.status === "success" ? "check-circle" : j.status === "failed" ? "x-circle" : "clock", 16)}
              <b>${UI.esc(j.name)}</b> ${UI.stateBadge(j.status)}
              <span class="muted" style="margin-inline-start:auto;">${j.duration_ms != null ? j.duration_ms + " مللي ثانية" : ""}</span>
            </div>
            ${j.log ? `<pre class="codeblock" style="max-height:280px;">${UI.esc(j.log)}</pre>` : `<div class="muted">لا سجل بعد</div>`}
          </div>`).join("") || UI.empty("play", "لا مهام في هذا الخط")}`;
    } catch (e) { body().innerHTML = UI.empty("warn", e.message); }
  }
})();
