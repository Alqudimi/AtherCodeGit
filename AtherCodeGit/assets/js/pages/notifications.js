/* AtherCodeGit — صفحة الإشعارات: قائمة حقيقية + تعليم كمقروء + تعليم الكل.
   العدّاد في الشريط العلوي حي (انظر ui.js). */
(function () {
  if (!UI.requireAuth()) return;
  UI.mount("notifications.html");
  const body = () => document.getElementById("pageBody");
  const head = () => document.getElementById("pageHead");
  let showUnreadOnly = false;

  const VERB_ICON = {
    mentioned: "issue", assigned: "user", issue_opened: "issue-open",
    issue_closed: "issue-closed", comment_added: "issue", pr_opened: "pull",
    pr_merged: "pull-merged", pr_closed: "x-circle", review_approved: "check-circle",
    review_changes: "warn", review_comment: "edit", repo_starred: "star",
    repo_forked: "fork", collaborator_added: "users", member_added: "org",
  };
  const VERB_TEXT = {
    mentioned: "أشار إليك", assigned: "عيّنك مسؤولاً", issue_opened: "فتح مشكلة",
    issue_closed: "أغلق مشكلة", comment_added: "علّق", pr_opened: "فتح طلب دمج",
    pr_merged: "دمج طلب دمج", pr_closed: "أغلق طلب دمج", review_approved: "وافق على طلب دمج",
    review_changes: "طلب تعديلات", review_comment: "راجع طلب دمج",
    repo_starred: "أعطى مستودعك نجمة", repo_forked: "فرّخ مستودعك",
    collaborator_added: "أضافك متعاوناً", member_added: "أضافك إلى منظمة",
  };

  function itemRow(n) {
    const icon = VERB_ICON[n.verb] || "bell";
    return `
      <div class="row-item notif-row ${n.is_read ? "read" : "unread"}">
        ${ICON(icon, 18)}
        <div class="grow">
          <a class="title" href="${UI.esc(n.url || "dashboard.html")}">
            <b>${UI.esc(n.actor || "النظام")}</b> ${UI.esc(VERB_TEXT[n.verb] || n.verb)}
            ${n.subject_number ? `<span class="mono">#${n.subject_number}</span>` : ""}
            ${n.title ? `— ${UI.esc(n.title)}` : ""}
          </a>
          ${n.snippet ? `<div class="sub">${UI.esc(n.snippet.slice(0, 140))}</div>` : ""}
          <div class="sub">${n.repo ? UI.esc(n.repo) : ""} · ${UI.ago(n.created_at)}</div>
        </div>
        ${n.is_read ? "" : `<button class="btn sm ghost" data-read="${n.id}">${ICON("check", 13)} قرؤها</button>`}
      </div>`;
  }

  async function render() {
    body().innerHTML = UI.skeleton(4);
    try {
      const r = await API.get(`/notifications${showUnreadOnly ? "?unread=1" : ""}`);
      const list = r.notifications || [];
      head().innerHTML = `
        <div class="row-item" style="margin-bottom:14px;">
          <h1 style="margin:0; display:flex; align-items:center; gap:10px;">
            ${ICON("bell", 22)} الإشعارات
            ${r.unread_count > 0 ? UI.badge("accent", `${r.unread_count} غير مقروء`) : ""}
          </h1>
          <div style="margin-inline-start:auto; display:flex; gap:8px;">
            <button class="btn sm ${showUnreadOnly ? "" : "primary"}" id="fltAll">الكل</button>
            <button class="btn sm ${showUnreadOnly ? "primary" : ""}" id="fltUnread">غير المقروءة</button>
            <button class="btn sm ghost" id="markAll" ${r.unread_count ? "" : "disabled"}>${ICON("check", 13)} تعليم الكل</button>
          </div>
        </div>`;
      body().innerHTML = `
        <div class="card"><div class="list">
          ${list.map(itemRow).join("") || UI.blankslate("bell", "لا إشعارات",
            showUnreadOnly ? "قرأت كل شيء — أحسنت!" : "ستظهر هنا إشارات المنشَرين إليك والمشاكل وطلبات الدمج")}
        </div></div>`;

      document.getElementById("fltAll").addEventListener("click", () => { showUnreadOnly = false; render(); });
      document.getElementById("fltUnread").addEventListener("click", () => { showUnreadOnly = true; render(); });
      document.getElementById("markAll").addEventListener("click", async () => {
        try {
          const rr = await API.post("/notifications/read", { all: true });
          UI.ok(`عُلّمت ${rr.marked} كمقروءة`);
          UI.refreshNotifBadge();
          render();
        } catch (e) { UI.err(e); }
      });
      body().querySelectorAll("[data-read]").forEach(b => b.addEventListener("click", async () => {
        try {
          await API.post("/notifications/read", { ids: [+b.dataset.read] });
          UI.refreshNotifBadge();
          render();
        } catch (e) { UI.err(e); }
      }));
    } catch (e) { body().innerHTML = UI.empty("warn", e.message); }
  }

  render();
})();
