/* AtherCodeGit — إدارة تجمع التخزين (مشرف المنصة) */
if (UI.requireAuth()) { UI.mount("storage.html"); init(); }

document.getElementById("addBackendBtn").innerHTML = ICON("plus", 15) + " ربط قاعدة جديدة";
document.getElementById("addBackendBtn").addEventListener("click", openAddModal);

async function init() {
  document.getElementById("poolTbl").innerHTML = `<tr><td>${UI.skeleton(2)}</td></tr>`;
  try {
    const pool = await API.get("/storage/pool");
    renderTotals(pool);
    renderTable(pool);
  } catch (e) {
    document.getElementById("poolTbl").innerHTML =
      `<tr><td>${UI.empty("lock", e.status === 403 ? "إدارة التجمع متاحة لمشرفي المنصة فقط" : e.message)}</td></tr>`;
    document.getElementById("addBackendBtn").disabled = true;
  }
}

function renderTotals(pool) {
  const tl = pool.total_limit_bytes;
  const tu = pool.total_used_bytes;
  const free = pool.total_free_bytes;
  const pct = (tl != null && tl > 0) ? Math.min(100, tu / tl * 100) : 0;
  document.getElementById("totals").innerHTML = `
    <div class="card stat"><span class="num">${tl === null ? "∞" : UI.bytes(tl)}</span><span class="lbl">المساحة الكلية المتاحة</span></div>
    <div class="card stat"><span class="num">${UI.bytes(tu)}</span><span class="lbl">المستخدم</span>
      <div class="meter" style="margin-top:6px;"><i class="${pct > 85 ? "warn" : ""}" style="width:${pct}%"></i></div></div>
    <div class="card stat"><span class="num">${free === null ? "∞" : UI.bytes(free)}</span><span class="lbl">المتبقي · ${pool.backends.length} قاعدة · ${pool.full_backends} ممتلئة</span></div>`;
}

function renderTable(pool) {
  document.getElementById("poolTbl").innerHTML = `
    <tr><th>الاسم</th><th>النوع</th><th>الأولوية</th><th>الحد</th><th>المستخدم</th><th>المتبقي</th><th>الكائنات</th><th>الحالة</th><th></th></tr>
    ${pool.backends.map(b => {
      const pct = b.limit_bytes ? Math.min(100, b.used_bytes / b.limit_bytes * 100) : 0;
      return `<tr>
        <td><b>${UI.esc(b.name)}</b></td>
        <td>${UI.badge("accent", b.engine)}</td>
        <td class="mono">${b.priority}</td>
        <td class="mono">${b.limit_bytes === null ? "بلا حد" : UI.bytes(b.limit_bytes)}</td>
        <td class="mono">${UI.bytes(b.used_bytes)}<div class="meter" style="margin-top:4px;"><i class="${pct > 85 ? "warn" : ""}" style="width:${pct}%"></i></div></td>
        <td class="mono">${b.free_bytes === null ? "∞" : UI.bytes(b.free_bytes)}</td>
        <td class="mono">${b.objects_count}</td>
        <td>${UI.badge(b.health, b.health === "ok" ? "سليمة" : b.health === "full" ? "ممتلئة" : b.health === "down" ? "معطلة" : b.health)}</td>
        <td>
          <button class="btn sm" data-probe="${b.id}">فحص</button>
          <button class="btn sm ghost" data-edit="${b.id}" data-limit="${b.limit_bytes ?? ""}" data-name="${UI.esc(b.name)}">تعديل</button>
        </td></tr>`;
    }).join("") || `<tr><td colspan="9">${UI.empty("db", "لا قواعد موصولة — اربط الأولى")}</td></tr>`}`;
  document.querySelectorAll("[data-probe]").forEach(b => b.addEventListener("click", async () => {
    try {
      const r = await API.post(`/storage/backends/${b.dataset.probe}/probe`);
      UI.ok(r.ok ? `${r.backend}: الحجم الفعلي ${r.db_size_bytes === null ? "غير مدعوم للمحرك" : UI.bytes(r.db_size_bytes)}` : r.error);
    } catch (e) { UI.err(e); }
  }));
  document.querySelectorAll("[data-edit]").forEach(b => b.addEventListener("click", () => {
    const m = UI.modal(`
      <h3>تعديل القاعدة: ${UI.esc(b.dataset.name)}</h3>
      <form id="editBackendForm">
        <label class="field"><span>الحد بالبايت (فارغ = بلا حد)</span>
          <input name="max_bytes" type="number" min="0" value="${UI.esc(b.dataset.limit)}">
          <div class="hint">مثال: 10GB = 10737418240 — القاعدة تُعتبر ممتلئة عند الوصول للحد</div></label>
        <div class="actions"><button type="button" class="btn ghost" data-close>إلغاء</button>
          <button class="btn primary">حفظ</button></div>
      </form>`);
    m.el.querySelector("#editBackendForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      const v = e.target.max_bytes.value;
      try {
        await API.patch(`/storage/backends/${b.dataset.edit}`, { max_bytes: v === "" ? null : +v });
        UI.ok("حُدّث الحد"); m.close(); init();
      } catch (err) { UI.err(err); }
    });
  }));
}

function openAddModal() {
  const m = UI.modal(`
    <h3>ربط قاعدة تخزين جديدة</h3>
    <form id="addBackendForm">
      <div class="form-row">
        <label class="field"><span>الاسم</span><input name="name" required placeholder="postgresql-main"></label>
        <label class="field"><span>النوع</span>
          <select name="engine">
            <option value="postgresql">PostgreSQL</option>
            <option value="mysql">MySQL / MariaDB</option>
            <option value="mssql">SQL Server</option>
            <option value="sqlite">SQLite</option>
            <option value="oracle">Oracle</option>
          </select></label>
      </div>
      <label class="field"><span>DSN الاتصال (يُخزَّن مشفراً)</span>
        <input name="dsn" required class="mono" placeholder="postgresql://user:pass@host:5432/db"></label>
      <div class="form-row">
        <label class="field"><span>الحد بالبايت (اختياري)</span>
          <input name="max_bytes" type="number" min="0" placeholder="10737418240 = 10GB"></label>
        <label class="field"><span>الأولوية</span><input name="priority" type="number" value="100"></label>
      </div>
      <div class="actions"><button type="button" class="btn ghost" data-close>إلغاء</button>
        <button class="btn primary">اختبار الربط وإنشاء الجدول</button></div>
    </form>`);
  m.el.querySelector("#addBackendForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const f = e.target;
    try {
      const r = await API.post("/storage/backends", {
        name: f.name.value.trim(), engine: f.engine.value, dsn: f.dsn.value.trim(),
        max_bytes: f.max_bytes.value === "" ? null : +f.max_bytes.value,
        priority: +f.priority.value || 100,
      });
      UI.ok("تم الاتصال وتهيئة جدول الكائنات!"); m.close(); init();
    } catch (err) { UI.err(err); }
  });
}
