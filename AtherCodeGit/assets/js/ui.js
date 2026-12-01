/* AtherCodeGit — مكونات واجهة مشتركة: توست، نوافذ، تنسيقات، حماية الصفحات،
   عارض Markdown وDiff وتلوين الأكواد، قوائم منسدلة، ترقيم صفحات، كروم المستودع. */
(function () {
  const UI = {};

  /* ---------- توست ---------- */
  function toastWrap() {
    let w = document.querySelector(".toast-wrap");
    if (!w) { w = document.createElement("div"); w.className = "toast-wrap"; document.body.appendChild(w); }
    return w;
  }
  UI.toast = (msg, kind = "") => {
    const el = document.createElement("div");
    el.className = "toast " + kind;
    el.textContent = msg;
    toastWrap().appendChild(el);
    setTimeout(() => { el.style.opacity = "0"; el.style.transition = "opacity .3s"; setTimeout(() => el.remove(), 320); }, 3400);
  };
  UI.err = (e) => UI.toast(typeof e === "string" ? e : e.message || "حدث خطأ غير متوقع", "err");
  UI.ok = (m) => UI.toast(m, "ok");

  /* ---------- نوافذ ---------- */
  UI.modal = (html, { wide, onClose } = {}) => {
    const back = document.createElement("div");
    back.className = "modal-back";
    back.innerHTML = `<div class="modal ${wide ? "wide" : ""}">${html}</div>`;
    const close = () => { back.remove(); onClose && onClose(); };
    back.addEventListener("mousedown", (e) => { if (e.target === back) close(); });
    document.body.appendChild(back);
    back.querySelectorAll("[data-close]").forEach(b => b.addEventListener("click", close));
    const inp = back.querySelector("input, textarea, select");
    if (inp) setTimeout(() => inp.focus(), 50);
    return { el: back.querySelector(".modal"), back, close };
  };

  /* نافذة تأكيد تعتمد Promise */
  UI.confirm = (title, text, { danger = true, confirmText = "تأكيد" } = {}) =>
    new Promise((resolve) => {
      const m = UI.modal(`
        <h3>${UI.esc(title)}</h3>
        <p class="muted" style="margin:0 0 6px;">${UI.esc(text)}</p>
        <div class="actions">
          <button class="btn ghost" data-close>إلغاء</button>
          <button class="btn ${danger ? "danger" : "primary"}" id="cfYes">${UI.esc(confirmText)}</button>
        </div>`, { onClose: () => resolve(false) });
      m.el.querySelector("#cfYes").addEventListener("click", () => { m.onClose = null; m.close(); resolve(true); });
    });

  /* ---------- تنسيقات ---------- */
  UI.esc = (s) => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  UI.bytes = (n) => {
    if (n === null || n === undefined) return "—";
    const u = ["B", "KB", "MB", "GB", "TB"]; let i = 0, v = Number(n);
    while (v >= 1024 && i < u.length - 1) { v /= 1024; i++; }
    return (i === 0 ? v : v.toFixed(1)) + " " + u[i];
  };
  UI.date = (iso) => {
    if (!iso) return "—";
    try { return new Date(iso).toLocaleString("ar", { dateStyle: "medium", timeStyle: "short" }); }
    catch { return iso; }
  };
  /* وقت نسبي عربي */
  UI.ago = (iso) => {
    if (!iso) return "—";
    let t = typeof iso === "number" ? iso * 1000 : new Date(iso).getTime();
    if (isNaN(t)) return "—";
    const s = Math.max(1, (Date.now() - t) / 1000);
    const steps = [[31536000, "سنة", "سنتان"], [2592000, "شهر", "شهران"], [604800, "أسبوع", "أسبوعان"],
                   [86400, "يوم", "يومان"], [3600, "ساعة", "ساعتان"], [60, "دقيقة", "دقيقتان"]];
    for (const [sec, one, two] of steps) {
      if (s >= sec) {
        const n = Math.floor(s / sec);
        if (n === 2) return "قبل " + two;
        if (n <= 10) return `قبل ${n} ${one}`;
        return `قبل ${n} ${one}`;
      }
    }
    return "قبل لحظات";
  };
  UI.n = (v, one, few, many) => {
    v = Number(v) || 0;
    if (v === 0) return `لا ${many}`;
    if (v === 1) return one;
    if (v === 2) return few;
    if (v <= 10) return `${v} ${few}`;
    return `${v} ${many}`;
  };
  UI.skeleton = (n = 3, h = "") => Array.from({ length: n }, () => `<div class="skeleton ${h}"></div>`).join("");
  UI.empty = (icon, msg) => `<div class="empty">${ICON(icon, 44)}<div>${UI.esc(msg)}</div></div>`;
  UI.blankslate = (icon, title, sub, action = "") =>
    `<div class="blankslate">${ICON(icon, 52)}<h3>${UI.esc(title)}</h3><p>${UI.esc(sub)}</p>${action}</div>`;
  UI.badge = (cls, text) => `<span class="badge ${cls}">${UI.esc(text)}</span>`;
  UI.stateBadge = (state) => {
    const map = {
      open: ["open", "مفتوح"], closed: ["closed", "مغلق"], merged: ["merged", "مدموج"],
      public: ["public", "عام"], private: ["private", "خاص"], internal: ["internal", "داخلي"],
      success: ["success", "ناجح"], failed: ["failed", "فاشل"], running: ["running", "يعمل"],
      pending: ["pending", "بالانتظار"], cancelled: ["closed", "ملغى"],
    }[state] || ["", state || "—"];
    return UI.badge(map[0], map[1]);
  };
  UI.avatar = (name, cls = "") => {
    const ch = String(name || "؟").trim()[0] || "؟";
    const hue = [...String(name || "")].reduce((a, c) => (a * 31 + c.charCodeAt(0)) % 360, 7);
    return `<span class="avatar ${cls}" style="background:linear-gradient(135deg, hsl(${hue} 60% 45%), hsl(${(hue + 60) % 360} 55% 38%))" title="${UI.esc(name)}">${UI.esc(ch.toUpperCase())}</span>`;
  };
  UI.copy = (text, msg = "تم النسخ") => {
    navigator.clipboard?.writeText(text).then(() => UI.ok(msg)).catch(() => UI.err("تعذر النسخ"));
  };
  UI.copyBtn = (text, msg) =>
    `<button class="icon-btn" title="نسخ" onclick="UI.copy(${JSON.stringify(text).replace(/"/g, "&quot;")}, ${JSON.stringify(msg || "تم النسخ")})">${ICON("copy", 14)}</button>`;

  /* تنزيل ملف من API بمصادقة التوكن ثم حفظه محلياً */
  UI.download = async (url, filename) => {
    try {
      const r = await fetch(url.startsWith("http") ? url : CFG.API + url,
        { headers: { Authorization: "Bearer " + API.Store.token } });
      if (!r.ok) throw new ApiError(`فشل التنزيل (${r.status})`, r.status);
      const blob = await r.blob();
      const a = document.createElement("a");
      a.href = URL.createObjectURL(blob);
      a.download = filename || "download";
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(a.href), 5000);
      UI.ok("بدأ التنزيل");
    } catch (e) { UI.err(e); }
  };

  /* ---------- قائمة منسدلة عامة ---------- */
  UI.dropdown = (triggerSel, buildItems) => {
    document.querySelectorAll(triggerSel).forEach(btn => {
      btn.addEventListener("click", (e) => {
        e.stopPropagation();
        const exist = btn.parentElement.querySelector(".menu");
        document.querySelectorAll(".menu.open").forEach(m => m.classList.remove("open"));
        if (exist) return;
        const menu = document.createElement("div");
        menu.className = "menu open";
        menu.innerHTML = buildItems(btn);
        btn.parentElement.appendChild(menu);
        menu.addEventListener("click", (ev) => ev.stopPropagation());
        const closeAll = () => { menu.remove(); document.removeEventListener("click", closeAll); };
        setTimeout(() => document.addEventListener("click", closeAll), 10);
      });
    });
  };

  /* ---------- ترقيم الصفحات ---------- */
  UI.pager = (page, pages, onGo) => {
    if (pages <= 1) return "";
    const btn = (p, label, cur = false, dis = false) =>
      `<button data-p="${p}" ${cur ? 'class="cur"' : ""} ${dis ? "disabled" : ""}>${label}</button>`;
    const parts = [btn(page - 1, "‹", false, page <= 1)];
    const win = [];
    for (let p = 1; p <= pages; p++) {
      if (p === 1 || p === pages || Math.abs(p - page) <= 2) win.push(p);
    }
    let last = 0;
    for (const p of win) {
      if (p - last > 1) parts.push(`<span class="muted">…</span>`);
      parts.push(btn(p, p, p === page));
      last = p;
    }
    parts.push(btn(page + 1, "›", false, page >= pages));
    const el = document.createElement("div");
    el.innerHTML = `<div class="pager">${parts.join("")}</div>`;
    el.querySelectorAll("button[data-p]").forEach(b =>
      b.addEventListener("click", () => onGo(+b.dataset.p)));
    return el.innerHTML;
  };

  /* ---------- الثيم (داكن/فاتح) ---------- */
  UI.initTheme = () => {
    const t = localStorage.getItem("ather_theme") || "dark";
    document.documentElement.dataset.theme = t;
  };
  UI.toggleTheme = () => {
    const cur = document.documentElement.dataset.theme === "light" ? "dark" : "light";
    document.documentElement.dataset.theme = cur;
    localStorage.setItem("ather_theme", cur);
  };

  /* ---------- إشعارات: عدّاد حي ---------- */
  UI.refreshNotifBadge = async () => {
    const el = document.getElementById("notifCount");
    if (!el || !API.Store.token) return;
    try {
      const r = await API.get("/notifications/unread-count", { noRedirect: true });
      el.textContent = r.unread_count > 0 ? String(r.unread_count) : "";
      el.style.display = r.unread_count > 0 ? "" : "none";
    } catch { /* تجاهل — العداد ليس حيوياً */ }
  };

  /* ---------- قائمة علوية موحدة لكل الصفحات ---------- */
  UI.navbar = (active) => {
    const user = API.Store.user;
    const links = [
      ["dashboard.html", "لوحة التحكم", "chart"],
      ["repos.html", "المستودعات", "repo"],
      ["explore.html", "استكشاف", "search"],
      ["orgs.html", "المنظمات", "org"],
      ["storage.html", "التخزين", "db"],
    ];
    return `
    <nav class="navbar">
      <a class="brand" href="index.html">
        <svg class="logo" viewBox="0 0 40 40" fill="none">
          <rect x="2" y="2" width="36" height="36" rx="10" fill="url(#lg1)"/>
          <path d="M13 15l-5 5 5 5M27 15l5 5-5 5" stroke="#fff" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"/>
          <circle cx="20" cy="20" r="2.6" fill="#fff"/>
          <defs><linearGradient id="lg1" x1="0" y1="0" x2="40" y2="40">
            <stop stop-color="#4d6ef2"/><stop offset="1" stop-color="#2dd4bf"/>
          </linearGradient></defs>
        </svg>
        <span>Ather<b>Code</b>Git</span>
      </a>
      <div class="nav-links" id="navLinks">
        ${links.map(([href, label, ic]) =>
          `<a href="${href}" class="${active === href ? "active" : ""}">${ICON(ic, 15)} ${label}</a>`).join("")}
      </div>
      <a class="nav-search" href="explore.html">${ICON("search", 14)} بحث… <kbd>/</kbd></a>
      <div class="nav-actions">
        ${user ? `
          <a class="btn sm primary" href="new-repo.html">${ICON("plus", 14)} مستودع جديد</a>
          <button class="icon-btn notif-bell" id="notifBell" title="الإشعارات" aria-label="الإشعارات">
            ${ICON("bell", 17)}<span class="notif-count" id="notifCount" style="display:none;"></span>
          </button>
          <button class="icon-btn theme-toggle" id="themeToggle" title="تبديل الثيم" aria-label="تبديل الثيم">${ICON(document.documentElement.dataset.theme === "light" ? "moon" : "sun", 17)}</button>
          <div class="avatar" id="avatarBtn" title="${UI.esc(user.username)}">${UI.esc(user.username[0].toUpperCase())}</div>
          <div class="dropdown" id="userMenu">
            <a href="user.html?u=${encodeURIComponent(user.username)}">${ICON("user", 15)} ملفي العام</a>
            <a href="notifications.html">${ICON("bell", 15)} الإشعارات</a>
            <a href="profile.html">${ICON("settings", 15)} إعدادات الحساب</a>
            <a href="profile.html#tokens">${ICON("token", 15)} توكنات الوصول</a>
            <a href="profile.html#ssh">${ICON("key", 15)} مفاتيح SSH</a>
            <div class="divider"></div>
            <button id="logoutBtn" class="danger-item">${ICON("logout", 15)} تسجيل الخروج</button>
          </div>` : `
          <button class="icon-btn theme-toggle" id="themeToggle" title="تبديل الثيم" aria-label="تبديل الثيم">${ICON(document.documentElement.dataset.theme === "light" ? "moon" : "sun", 17)}</button>
          <a class="btn sm ghost" href="login.html">دخول</a>
          <a class="btn sm primary" href="register.html">إنشاء حساب</a>`}
        <button class="burger" id="burger">${ICON("menu")}</button>
      </div>
    </nav>`;
  };

  UI.footer = () => `<footer class="footer">AtherCodeGit v${CFG.VERSION} — واجهة نواة GitForge · جميع العمليات حقيقية عبر REST API</footer>`;

  /* ---------- تهيئة مشتركة بعد جاهزية الصفحة ---------- */
  UI.mount = (active) => {
    UI.initTheme();
    const nav = document.getElementById("navbar");
    if (nav) nav.innerHTML = UI.navbar(active);
    const foot = document.getElementById("footer");
    if (foot) foot.outerHTML = UI.footer();

    const burger = document.getElementById("burger");
    if (burger) burger.addEventListener("click", () => document.getElementById("navLinks").classList.toggle("show"));
    const tt = document.getElementById("themeToggle");
    if (tt) tt.addEventListener("click", () => {
      UI.toggleTheme();
      tt.innerHTML = ICON(document.documentElement.dataset.theme === "light" ? "moon" : "sun", 17);
    });
    const bell = document.getElementById("notifBell");
    if (bell) {
      bell.addEventListener("click", () => location.href = "notifications.html");
      UI.refreshNotifBadge();
      setInterval(UI.refreshNotifBadge, 30000);
    }
    const av = document.getElementById("avatarBtn");
    if (av) {
      av.addEventListener("click", (e) => { e.stopPropagation(); document.getElementById("userMenu").classList.toggle("open"); });
      document.addEventListener("click", () => document.getElementById("userMenu")?.classList.remove("open"));
    }
    const lb = document.getElementById("logoutBtn");
    if (lb) lb.addEventListener("click", () => { API.Store.token = ""; API.Store.user = ""; location.href = "index.html"; });
    document.addEventListener("keydown", (e) => {
      if (e.key === "/" && !/input|textarea|select/i.test(document.activeElement.tagName)) {
        e.preventDefault(); location.href = "explore.html";
      }
    });
  };

  /* ---------- حماية صفحات الأعضاء ---------- */
  UI.requireAuth = () => {
    if (!API.Store.token) { location.href = "login.html?next=" + encodeURIComponent(location.pathname.split("/").pop() + location.search); return false; }
    return true;
  };

  /* ---------- عارض Markdown مصغّر وآمن ---------- */
  UI.md = (src) => {
    src = UI.esc(src);
    const codes = [];
    src = src.replace(/```(\w*)\n?([\s\S]*?)```/g, (_, lang, c) => {
      codes.push(`<pre class="codeblock">${c.replace(/\n$/, "")}</pre>`);
      return `\u0000${codes.length - 1}\u0000`;
    });
    let html = src
      .replace(/`([^`\n]+)`/g, '<code class="inline">$1</code>')
      .replace(/(^|[\s(])@([A-Za-z0-9][A-Za-z0-9_.-]{1,38})/g,
               '$1<span class="mention">@$2</span>')
      .replace(/^#### (.+)$/gm, "<h5>$1</h5>")
      .replace(/^### (.+)$/gm, "<h4>$1</h4>")
      .replace(/^## (.+)$/gm, "<h3>$1</h3>")
      .replace(/^# (.+)$/gm, "<h2>$1</h2>")
      .replace(/^&gt; (.+)$/gm, "<blockquote>$1</blockquote>")
      .replace(/^(?:---|\*\*\*)\s*$/gm, "<hr>")
      .replace(/^\s*\|(.+)\|\s*\n\|[-| :]+\|\s*\n((?:\s*\|.*\|\s*\n?)*)/gm, (_, head, rows) => {
        const th = head.split("|").map(s => `<th>${s.trim()}</th>`).join("");
        const trs = rows.trim().split("\n").map(r =>
          `<tr>${r.split("|").filter((_, i, a) => i > 0 && i < a.length - 1).map(s => `<td>${s.trim()}</td>`).join("")}</tr>`).join("");
        return `<table><thead><tr>${th}</tr></thead><tbody>${trs}</tbody></table>`;
      })
      .replace(/\*\*([^*]+)\*\*/g, "<b>$1</b>")
      .replace(/\*([^*\n]+)\*/g, "<i>$1</i>")
      .replace(/^- \[x\] (.+)$/gmi, '<div><input type="checkbox" checked disabled> $1</div>')
      .replace(/^- \[ \] (.+)$/gmi, '<div><input type="checkbox" disabled> $1</div>')
      .replace(/^\s*[-*] (.+)$/gm, "<li>$1</li>")
      .replace(/^\s*\d+\. (.+)$/gm, "<li data-ol>1. $1</li>")
      .replace(/(<li(?: data-ol)?>[\s\S]*?<\/li>)(?!\s*<li)/g, "<ul>$1</ul>")
      .replace(/\[([^\]]+)\]\(([^)]+)\)/g, (m, t, href) =>
        /^https?:\/\/|^\//.test(href) ? `<a href="${href}" target="_blank" rel="noopener">${t}</a>` : t)
      .replace(/^(?!<[huplotdb])([^\n].*)$/gm, (m0) => m0.trim() ? `<p>${m0}</p>` : m0);
    html = html.replace(/\u0000(\d+)\u0000/g, (_, i) => codes[+i]);
    return `<div class="md-body">${html}</div>`;
  };

  /* ---------- تلوين كود بسيط (بدون مكتبات) ---------- */
  const KW = {
    python: /\b(def|class|import|from|as|return|if|elif|else|for|while|try|except|finally|with|lambda|yield|pass|break|continue|and|or|not|in|is|None|True|False|self|raise|async|await|global|assert|del)\b/g,
    javascript: /\b(const|let|var|function|return|if|else|for|while|try|catch|finally|class|extends|new|this|typeof|instanceof|await|async|yield|import|export|default|null|undefined|true|false|switch|case|break|continue|throw|do|delete|void|static|get|set)\b/g,
    sql: /\b(SELECT|FROM|WHERE|INSERT|INTO|VALUES|UPDATE|SET|DELETE|CREATE|TABLE|ALTER|DROP|JOIN|LEFT|RIGHT|INNER|OUTER|ON|GROUP|BY|ORDER|LIMIT|AND|OR|NOT|NULL|PRIMARY|KEY|FOREIGN|REFERENCES|INDEX|AS|DISTINCT|COUNT|SUM|AVG|WITH|UNION|HAVING)\b/g,
    bash: /\b(if|then|else|elif|fi|for|in|do|done|while|case|esac|function|return|export|local|echo|cd|sudo|apt|git|python|pip|npm)\b/g,
    html: null, css: null,
  };
  UI.hl = (code, lang = "") => {
    const esc = UI.esc(code);
    if (/^(python|py)$/i.test(lang)) return UI._hl(esc, KW.python);
    if (/^(js|javascript|typescript|ts|json)$/i.test(lang)) return UI._hl(esc, KW.javascript);
    if (/^sql$/i.test(lang)) return UI._hl(esc, KW.sql);
    if (/^(bash|sh|shell|zsh)$/i.test(lang)) return UI._hl(esc, KW.bash);
    return esc;
  };
  UI._hl = (esc, kw) => {
    /* غلاف السلاسل النصية أولاً، ثم تطبيق الكلمات/الأرقام/التعليقات على النص
       بين الوسوم فقط — كي لا تُعاد معالجة الوسوم المدرجة (ثغرة class="tok-str") */
    const parts = [];
    const re = /(&quot;(?:[^&]|&(?!quot;))*?&quot;|&#39;(?:[^&]|&(?!#39))*?&#39;)/g;
    let last = 0, m;
    while ((m = re.exec(esc)) !== null) {
      parts.push(["t", esc.slice(last, m.index)]);
      parts.push(["s", m[0]]);
      last = m.index + m[0].length;
    }
    parts.push(["t", esc.slice(last)]);
    const hlText = (t) => t
      .replace(kw, '<span class="tok-kw">$1</span>')
      .replace(/(^|\n)(\s*)(#[^\n]*)/g, '$1$2<span class="tok-com">$3</span>')
      .replace(/(^|\n)(\s*)(\/\/[^\n]*)/g, '$1$2<span class="tok-com">$3</span>')
      .replace(/\b(\d+(?:\.\d+)?)\b/g, '<span class="tok-num">$1</span>');
    return parts.map(([k, t]) =>
      k === "s" ? `<span class="tok-str">${t}</span>` : hlText(t)).join("");
  };

  /* عارض كود بأسطر مرقمة */
  UI.codeView = (code, lang = "") => {
    const lines = code.split("\n");
    const rows = lines.map((l, i) =>
      `<tr><td class="ln" data-ln="${i + 1}">${i + 1}</td><td>${UI.hl(l, lang) || " "}</td></tr>`).join("");
    return `<div class="code-view"><table>${rows}</table></div>`;
  };

  /* ---------- عارض موحد للفرق (patch نصي) ---------- */
  UI.renderPatch = (patch) => {
    const lines = UI.esc(patch).split("\n").map(l => {
      if (l.startsWith("@@")) return `<span class="diff-hunk">${l}</span>`;
      if (l.startsWith("+")) return `<span class="diff-add">${l}</span>`;
      if (l.startsWith("-")) return `<span class="diff-del">${l}</span>`;
      return l;
    });
    return `<pre class="codeblock">${lines.join("\n")}</pre>`;
  };

  /* تحليل patch موحد إلى صفوف مرقّمة: {type, old, new, text}
     types: hunk | meta | context | add | del — الأرقام أرقام أسطر حقيقية */
  UI.parsePatch = (patch) => {
    const rows = [];
    let oldNo = null, newNo = null;
    for (const line of String(patch || "").split("\n")) {
      if (line.startsWith("@@")) {
        const m = line.match(/@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@/);
        oldNo = m ? +m[1] : null; newNo = m ? +m[2] : null;
        rows.push({ type: "hunk", old: null, new: null, text: line });
        continue;
      }
      if (line.startsWith("---") || line.startsWith("+++")) {
        rows.push({ type: "meta", old: null, new: null, text: line }); continue;
      }
      if (oldNo === null) { rows.push({ type: "meta", old: null, new: null, text: line }); continue; }
      const body = line.slice(1);
      if (line.startsWith("+")) rows.push({ type: "add", old: null, new: newNo++, text: body });
      else if (line.startsWith("-")) rows.push({ type: "del", old: oldNo++, new: null, text: body });
      else { rows.push({ type: "context", old: oldNo++, new: newNo++, text: body }); }
    }
    return rows;
  };

  /* خيط تعليقات مراجعة تحت سطر (كروت صغيرة) */
  UI.lineThread = (cmts, { canResolve = false } = {}) => {
    if (!cmts || !cmts.length) return "";
    const resolved = cmts[0].resolved;
    const outdated = !resolved && cmts.some(c => c.outdated);
    return `
      <div class="line-thread ${resolved ? "resolved" : ""} ${outdated ? "outdated" : ""}">
        <div class="line-thread-head">
          ${resolved ? UI.badge("ok", "محلول") : UI.badge("accent", "محادثة")}
          ${outdated ? UI.badge("outdated", "قديمة — الفرع المصدر تقدم عن التعليق") : ""}
          <span class="muted">${UI.n(cmts.length, "تعليق واحد", "تعليقان", "تعليقات")}</span>
          ${canResolve && !resolved ? `<button class="btn xs ghost" data-resolve="${cmts[0].id}">${ICON("check-circle", 12)} حل المحادثة</button>` : ""}
        </div>
        ${cmts.map(c => `
          <div class="line-comment" data-cid="${c.id}">
            <div class="line-comment-head">
              ${UI.avatar(c.author || "مجهول", "xs")}
              <b>${UI.esc(c.author || "مجهول")}</b>
              ${c.in_reply_to ? `<span class="muted">${ICON("arrow", 10)} رد</span>` : ""}
              <span class="muted" style="margin-inline-start:auto;">${UI.ago(c.created_at)}</span>
              ${API.Store.user && c.author === API.Store.user.username
                ? `<button class="icon-btn" data-del-comment="${c.id}" title="حذف">${ICON("trash", 12)}</button>` : ""}
            </div>
            <div class="line-comment-body">${UI.md(c.body || "")}</div>
          </div>`).join("")}
        ${canResolve && !resolved ? `
          <form class="inline-form line-reply" data-reply-to="${cmts[0].id}">
            <input name="body" placeholder="رد على المحادثة…" required>
            <button class="btn xs primary">رد</button>
          </form>` : ""}
      </div>`;
  };

  /* عارض فرق ببطاقات ملفات — interactive يضيف أسطر مرقّمة قابلة للنقر
     comments: خريطة "path|side|line" → [تعليقات الخيط] */
  UI.renderDiffFiles = (files, { limit = 20, comments = null, interactive = false,
                                 canResolve = false, onLineClick = null } = {}) => {
    if (!files || !files.length) return UI.empty("file", "لا تغييرات في الملفات");
    const badges = { added: ["open", "جديد"], removed: ["closed", "محذوف"], renamed: ["accent", "مُعاد تسميته"] };
    return files.slice(0, limit).map(f => {
      const head = `
        <div class="diff-file-head">
          ${UI.badge((badges[f.status] || ["accent", "معدّل"])[0], (badges[f.status] || [null, "معدّل"])[1])}
          <span style="color:var(--text)" class="mono">${UI.esc(f.path)}</span>
          <span class="adds">+${f.additions ?? 0}</span>
          <span class="dels">−${f.deletions ?? 0}</span>
        </div>`;
      if (!f.patch) {
        return `<div class="diff-file">${head}
          <div class="muted" style="padding:10px 14px;">لا فرق نصي (ملف ثنائي أو تغيير صلاحيات)</div></div>`;
      }
      if (!interactive) {
        return `<div class="diff-file">${head}${UI.renderPatch(f.patch)}</div>`;
      }
      const rows = UI.parsePatch(f.patch).map(r => {
        if (r.type === "hunk") return `<tr class="diff-row"><td class="ln" colspan="2"></td><td class="hunk-cell">${UI.esc(r.text)}</td></tr>`;
        if (r.type === "meta") return `<tr class="diff-row meta"><td class="ln" colspan="2"></td><td>${UI.esc(r.text)}</td></tr>`;
        const side = r.type === "del" ? "old" : "new";
        const lineNo = side === "old" ? r.old : r.new;
        const key = `${f.path}|${side}|${lineNo}`;
        const thread = comments ? comments.get(key) : null;
        const clickable = lineNo != null;
        return `
          <tr class="diff-row ${r.type} ${clickable ? "clickable" : ""}"
              ${clickable ? `data-file="${UI.esc(f.path)}" data-side="${side}" data-line="${lineNo}" title="تعليق على هذا السطر"` : ""}>
            <td class="ln">${r.old ?? ""}</td>
            <td class="ln">${r.new ?? ""}</td>
            <td class="code">${UI.hl(r.text) || " "}</td>
          </tr>
          ${thread ? `<tr class="thread-row"><td colspan="3">${UI.lineThread(thread, { canResolve })}</td></tr>` : ""}`;
      }).join("");
      return `<div class="diff-file interactive">${head}
        <div class="code-view diff-table"><table>${rows}</table></div></div>`;
    }).join("") +
      (files.length > limit ? `<p class="muted">و${files.length - limit} ملفات أخرى…</p>` : "");
  };

  /* ألوان اللغات */
  const LANG_COLORS = {
    python: "#3572A5", javascript: "#f1e05a", typescript: "#3178c6", html: "#e34c26",
    css: "#563d7c", json: "#292929", markdown: "#083fa1", shell: "#89e051", bash: "#89e051",
    sql: "#e38c00", yaml: "#cb171e", toml: "#9c4221", go: "#00ADD8", rust: "#dea584",
    java: "#b07219", c: "#555555", "c++": "#f34b7d", "c#": "#178600", ruby: "#701516",
    php: "#4F5D95", swift: "#F05138", kotlin: "#A97BFF", vue: "#41b883", text: "#8b98a9",
  };
  UI.langColor = (lang) => LANG_COLORS[String(lang || "").toLowerCase()] || "#6c8cff";

  window.UI = UI;
})();
