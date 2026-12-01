/* AtherCodeGit — صفحة الويبهوك: إضافة، اختبار ping، حذف، سجل التسليمات
   مع الحمولة والترويسات الموقعة وإعادة الإرسال اليدوي الحقيقي. */
(function () {
  if (!UI.requireAuth()) return;
  UI.mount("repos.html");
  const P = RepoPage;
  const body = () => document.getElementById("pageBody");

  P.ready("webhooks", render);

  async function render() {
    body().innerHTML = UI.skeleton(4);
    try {
      const hooks = await API.get(`/repos/${P.fullName}/webhooks`).catch(() => ({ webhooks: [] }));
      const list = hooks.webhooks || [];
      const canWrite = P.canWrite;
      body().innerHTML = `
        <div class="banner">${ICON("shield", 16)} كل التسليمات موقّعة بـ HMAC-SHA256 في الترويسة <code class="inline">X-GitForge-Signature</code> — تحقّق منها في مستقبِلك.</div>
        ${canWrite ? `
        <div class="card" style="margin-bottom:16px;">
          <h3>${ICON("hook", 16)} ويبهوك جديد</h3>
          <form id="hookForm" class="form-row">
            <label class="field"><span>عنوان الاستقبال (URL)</span><input name="url" type="url" required placeholder="https://example.com/hook"></label>
            <label class="field"><span>الأحداث (فارغ = الكل)</span><input name="events" placeholder="push, issues, pull_request"></label>
            <label class="field" style="align-self:end; flex:0;"><button class="btn primary" style="width:100%;">${ICON("plus", 13)} إضافة</button></label>
          </form>
        </div>` : ""}
        <div class="card"><div class="list" id="hookList">
          ${list.map(h => `
            <div class="hook-block" data-hook="${h.id}">
              <div class="row-item">
                ${ICON("hook", 17)}
                <div class="grow">
                  <span class="title mono" style="direction:ltr; word-break:break-all;">${UI.esc(h.url)}</span>
                  <div class="sub">الأحداث: ${h.events.length ? UI.esc(h.events.join("، ")) : "الكل"} · أُنشئ ${UI.ago(h.created_at)} · ${h.is_active ? "نشط" : "موقوف"}</div>
                </div>
                <button class="btn sm" data-log="${h.id}">${ICON("history", 13)} السجل</button>
                ${canWrite ? `
                  <button class="btn sm" data-test="${h.id}">${ICON("bolt", 13)} اختبار</button>
                  <button class="btn sm danger" data-del="${h.id}">${ICON("trash", 13)}</button>` : ""}
              </div>
              <div class="deliveries-panel" data-panel="${h.id}" style="display:none;"></div>
            </div>`).join("") || UI.blankslate("hook", "لا ويبهوكات بعد", "أضف عنوان استقبال لتصلك أحداث المستودع لحظياً")}
        </div></div>`;

      if (canWrite) {
        const hf = body().querySelector("#hookForm");
        if (hf) hf.addEventListener("submit", async (e) => {
          e.preventDefault();
          try {
            const r = await API.post(`/repos/${P.fullName}/webhooks`, {
              url: hf.url.value.trim(), events: hf.events.value.split(",").map(s => s.trim()).filter(Boolean),
            });
            UI.modal(`
              <h3>${ICON("key", 16)} سُجّل الويبهوك</h3>
              <div class="banner warn">${ICON("warn", 16)} احفظ السر الآن — يظهر مرة واحدة فقط!</div>
              <div class="inline-form">
                <input class="mono" readonly value="${UI.esc(r.secret)}">
                ${UI.copyBtn(r.secret)}
              </div>
              <div class="actions"><button class="btn primary" data-close>حفظتُه</button></div>`);
            render();
          } catch (err) { UI.err(err); }
        });
        body().querySelectorAll("[data-test]").forEach(b => b.addEventListener("click", async () => {
          try {
            const r = await API.post(`/repos/${P.fullName}/webhooks/${b.dataset.test}/test`);
            UI.ok(r.delivered ? "وصل الحدث بنجاح" : "لم يصل — الحالة " + r.status);
            render();
          } catch (e) { UI.err(e); }
        }));
        body().querySelectorAll("[data-del]").forEach(b => b.addEventListener("click", async () => {
          if (!(await UI.confirm("حذف الويبهوك", "سيتوقف إرسال الأحداث لهذا العنوان.", { confirmText: "حذف" }))) return;
          try { await API.del(`/repos/${P.fullName}/webhooks/${b.dataset.del}`); UI.ok("حُذف"); render(); }
          catch (e) { UI.err(e); }
        }));
      }

      body().querySelectorAll("[data-log]").forEach(b =>
        b.addEventListener("click", () => toggleDeliveries(+b.dataset.log)));
    } catch (e) { body().innerHTML = UI.empty("warn", e.message); }
  }

  /* ================= سجل التسليمات ================= */
  const hookFilters = { event: "", ok: "", q: "" };

  function toggleDeliveries(hookId) {
    const panel = body().querySelector(`[data-panel="${hookId}"]`);
    if (!panel) return;
    if (panel.style.display !== "none") { panel.style.display = "none"; return; }
    panel.style.display = "";
    panel.innerHTML = UI.skeleton(2, "h-sm");
    loadDeliveries(hookId, panel, 0);
  }

  async function loadDeliveries(hookId, panel, offset) {
    try {
      const qp = new URLSearchParams({ per_page: 10, offset: String(offset) });
      if (hookFilters.event) qp.set("event", hookFilters.event);
      if (hookFilters.ok) qp.set("ok", hookFilters.ok);
      if (hookFilters.q) qp.set("q", hookFilters.q);
      const d = await API.get(`/repos/${P.fullName}/webhooks/${hookId}/deliveries?${qp.toString()}`);
      const rows = d.deliveries || [];
      const st = d.stats || {};
      panel.innerHTML = `
        <div class="deliveries-inner">
          <div class="row-item" style="flex-wrap:wrap;">
            <b>سجل التسليمات</b>
            ${st.total != null ? `<span class="badge">${st.total} كلي</span>
              <span class="badge ok">${st.ok} نجح</span>
              <span class="badge closed">${st.failed} فشل</span>
              <span class="muted">متوسط ${st.avg_duration_ms ?? 0}ms</span>` : ""}
            <span style="margin-inline-start:auto; display:flex; gap:6px;">
              <button class="btn sm ghost" data-export="json" title="تصدير السجل JSON">${ICON("download", 13)} JSON</button>
              <button class="btn sm ghost" data-export="csv" title="تصدير السجل CSV">${ICON("download", 13)} CSV</button>
            </span>
          </div>
          <form class="inline-form" id="hookFilterForm" style="margin:8px 0;">
            <select name="event" style="max-width:170px;">
              <option value="">كل الأحداث</option>
              ${["push", "repo", "issues", "issue_comment", "pull_request", "pull_request_review_comment",
                 "pipeline", "release", "fork", "star", "ping"].map(ev =>
                `<option value="${ev}" ${hookFilters.event === ev ? "selected" : ""}>${ev}</option>`).join("")}
            </select>
            <select name="ok" style="max-width:120px;">
              <option value="">الكل</option>
              <option value="1" ${hookFilters.ok === "1" ? "selected" : ""}>الناجحة</option>
              <option value="0" ${hookFilters.ok === "0" ? "selected" : ""}>الفاشلة</option>
            </select>
            <input name="q" placeholder="بحث في الحمولة…" value="${UI.esc(hookFilters.q)}" style="flex:1;">
            <button class="btn sm">${ICON("filter", 13)} تصفية</button>
          </form>
          ${rows.map(x => deliveryRow(x)).join("") || `<div class="muted" style="padding:10px;">لا تسليمات مطابقة — أرسل «اختبار» لتوليد واحدة</div>`}
          <div class="row-item" style="padding:8px 0;">
            <span class="muted">${st.filtered ?? d.count} نتيجة مطابقة</span>
            <span style="margin-inline-start:auto; display:flex; gap:6px;">
              ${offset > 0 ? `<button class="btn sm ghost" data-prev="1">‹ الأحدث</button>` : ""}
              ${d.has_more ? `<button class="btn sm ghost" data-next="1">الأقدم ›</button>` : ""}
            </span>
          </div>
        </div>`;
      panel.querySelector("#hookFilterForm").addEventListener("submit", (e) => {
        e.preventDefault();
        hookFilters.event = e.target.event.value;
        hookFilters.ok = e.target.ok.value;
        hookFilters.q = e.target.q.value.trim();
        loadDeliveries(hookId, panel, 0);
      });
      panel.querySelectorAll("[data-export]").forEach(b => b.addEventListener("click", () => {
        UI.download(`/repos/${P.fullName}/webhooks/${hookId}/deliveries/export?format=${b.dataset.export}`,
          `deliveries-${hookId}.${b.dataset.export === "json" ? "json" : "csv"}`);
      }));
      panel.querySelectorAll("[data-view]").forEach(b => b.addEventListener("click", async () => {
        try {
          const det = (await API.get(`/repos/${P.fullName}/webhooks/${hookId}/deliveries/${b.dataset.view}`)).delivery;
          UI.modal(`
            <h3>${ICON("hook", 15)} تسليم #${det.id} — ${UI.esc(det.event)}</h3>
            <div class="sub" style="margin-bottom:10px;">${det.ok ? UI.badge("ok", "نجح") : UI.badge("closed", "فشل")}
              · محاولة ${det.attempt} · ${det.response_status ?? "بلا استجابة"} · ${det.duration_ms}ms · ${UI.date(det.created_at)}</div>
            <b>كل الترويسات المرسلة</b>
            <pre class="codeblock">${UI.esc(JSON.stringify(det.request_headers || {}, null, 2))}</pre>
            <b>الحمولة</b>
            <pre class="codeblock">${UI.esc(JSON.stringify(det.payload, null, 2))}</pre>
            ${det.response_body ? `<b>رد المستقبِل</b><pre class="codeblock">${UI.esc(det.response_body)}</pre>` : ""}
            <div class="actions"><button class="btn primary" data-close>إغلاق</button></div>`, { wide: true });
        } catch (e) { UI.err(e); }
      }));
      panel.querySelectorAll("[data-retry]").forEach(b => b.addEventListener("click", async () => {
        b.disabled = true;
        try {
          const r = await API.post(`/repos/${P.fullName}/webhooks/${hookId}/deliveries/${b.dataset.retry}/redeliver`);
          UI.ok(r.redelivered ? `أُعيد الإرسال — الحالة ${r.delivery?.response_status ?? "؟"}` : "لم يكتمل الإرسال");
          loadDeliveries(hookId, panel, 0);
        } catch (e) { UI.err(e); b.disabled = false; }
      }));
      panel.querySelector("[data-next]")?.addEventListener("click", () => loadDeliveries(hookId, panel, offset + 10));
      panel.querySelector("[data-prev]")?.addEventListener("click", () => loadDeliveries(hookId, panel, Math.max(0, offset - 10)));
    } catch (e) { panel.innerHTML = `<div class="banner err">${UI.esc(e.message)}</div>`; }
  }

  function deliveryRow(x) {
    return `
      <div class="row-item" style="background:var(--bg-soft); border-radius:8px; padding:8px 12px;">
        ${x.ok ? UI.badge("ok", "نجح") : UI.badge("closed", "فشل")}
        <span class="mono">${UI.esc(x.event)}</span>
        <span class="muted mono">${x.response_status ?? "—"}</span>
        <span class="muted">${x.duration_ms}ms</span>
        <span class="muted">محاولة ${x.attempt}</span>
        <span class="muted">${UI.ago(x.created_at)}</span>
        <span style="margin-inline-start:auto; display:flex; gap:6px;">
          <button class="btn sm ghost" data-view="${x.id}">${ICON("eye", 13)} الحمولة</button>
          <button class="btn sm ghost" data-retry="${x.id}" title="إعادة إرسال نفس الحمولة">${ICON("refresh", 13)} إعادة</button>
        </span>
      </div>`;
  }
})();
