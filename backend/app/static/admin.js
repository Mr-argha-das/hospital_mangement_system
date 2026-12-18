/* WeCare Admin — minimal vanilla JS: flash auto-hide, confirm modals,
   CSRF header helper for JSON actions (double-submit cookie). */
(function () {
  // flash messages 5s ke baad hide
  document.querySelectorAll(".flash").forEach(function (el) {
    setTimeout(function () {
      el.style.transition = "opacity .4s";
      el.style.opacity = "0";
      setTimeout(function () { el.remove(); }, 400);
    }, 5000);
  });

  // data-confirm forms: native confirm (modal dialogs ke liye <dialog> macros)
  document.querySelectorAll("form[data-confirm]").forEach(function (form) {
    form.addEventListener("submit", function (e) {
      if (!window.confirm(form.getAttribute("data-confirm"))) e.preventDefault();
    });
  });

  // JSON actions ke liye header helper: fetch(url, {headers: csrfHeaders(...), ...})
  window.csrfHeaders = function (extra) {
    var m = document.cookie.match(/(?:^|;\s*)wecare_csrf=([^;]+)/);
    var headers = { "X-CSRF-Token": m ? decodeURIComponent(m[1]) : "" };
    if (extra) Object.assign(headers, extra);
    return headers;
  };
})();
