/* AtherCodeGit — إعدادات عامة */
(function () {
  // أولوية: localStorage ثم ?api= ثم نفس الأصل إذا كنا مخدومين من الخلفية (/app/)
  // ثم الافتراضي المحلي http://127.0.0.1:8000.
  let base = window.localStorage.getItem("ather_api") ||
    new URLSearchParams(location.search).get("api");
  if (!base) {
    if (location.pathname.startsWith("/app/") || location.port === "8000") {
      base = location.origin; // مخدومون من GitForge نفسه — لا حاجة لإعداد
    } else {
      base = "http://127.0.0.1:8000";
    }
  }
  window.CFG = {
    API_BASE: base,
    APP_NAME: "AtherCodeGit",
    VERSION: "2.1.0",
  };
  window.CFG.API = window.CFG.API_BASE.replace(/\/$/, "") + "/api/v1";
})();
