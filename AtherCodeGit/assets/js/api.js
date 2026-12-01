/* AtherCodeGit — عميل API: توكن Bearer، أخطاء موحدة، مساعدات REST */
(function () {
  const TOKEN_KEY = "ather_token";
  const USER_KEY = "ather_user";

  const Store = {
    get token() { return localStorage.getItem(TOKEN_KEY) || ""; },
    set token(v) { v ? localStorage.setItem(TOKEN_KEY, v) : localStorage.removeItem(TOKEN_KEY); },
    get user() { try { return JSON.parse(localStorage.getItem(USER_KEY) || "null"); } catch { return null; } },
    set user(v) { v ? localStorage.setItem(USER_KEY, JSON.stringify(v)) : localStorage.removeItem(USER_KEY); },
  };

  async function request(method, path, body, opts = {}) {
    const headers = { "Accept": "application/json", ...(opts.headers || {}) };
    if (Store.token) headers["Authorization"] = "Bearer " + Store.token;
    if (body !== undefined && !(body instanceof FormData)) headers["Content-Type"] = "application/json";
    const resp = await fetch(CFG.API + path, {
      method,
      headers,
      body: body !== undefined ? (body instanceof FormData ? body : JSON.stringify(body)) : undefined,
    });
    let data = null;
    const text = await resp.text();
    if (text) { try { data = JSON.parse(text); } catch { data = text; } }
    if (resp.status === 401 && !opts.noRedirect) {
      Store.token = ""; Store.user = "";
      if (!location.pathname.endsWith("login.html")) {
        UI.toast("انتهت الجلسة — سجّل الدخول من جديد", "err");
        setTimeout(() => location.href = "login.html", 800);
      }
      throw new ApiError("غير مصرح", 401, data);
    }
    if (!resp.ok) {
      const msg = (data && (data.detail || data.error)) ||
        (typeof data === "string" && data.slice(0, 160)) || `خطأ ${resp.status}`;
      throw new ApiError(msg, resp.status, data);
    }
    return data;
  }

  class ApiError extends Error {
    constructor(message, status, data) { super(message); this.status = status; this.data = data; }
  }

  window.API = {
    Store,
    ApiError,
    get: (p, o) => request("GET", p, undefined, o),
    post: (p, b, o) => request("POST", p, b, o),
    patch: (p, b, o) => request("PATCH", p, b, o),
    put: (p, b, o) => request("PUT", p, b, o),
    del: (p, o) => request("DELETE", p, undefined, o),
    /* رابط git للاستنساخ بالتوكن — للعرض فقط */
    cloneUrl(fullName) {
      const base = CFG.API_BASE.replace(/\/$/, "");
      return Store.token
        ? `http://<token>@${base.replace(/^https?:\/\//, "")}/git/${fullName}.git`
        : `${base}/git/${fullName}.git`;
    },
    /* قراءة ملف raw من المستودع */
    async rawFile(fullName, ref, path) {
      const r = await fetch(`${CFG.API}/repos/${fullName}/content?ref=${encodeURIComponent(ref)}&path=${encodeURIComponent(path)}&raw=1`,
        { headers: { Authorization: "Bearer " + Store.token } });
      if (!r.ok) throw new ApiError("تعذر قراءة الملف", r.status);
      return await r.arrayBuffer();
    },
  };
})();
