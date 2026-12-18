/* WeCare Admin — shell interactions (vanilla, no framework).
   - flash/.toast auto-dismiss
   - data-confirm forms (native confirm)
   - csrfHeaders() helper (double-submit cookie) for JSON fetches
   - sidebar collapse (persisted), mobile drawer, profile menu
   - theme toggle (persisted, try/catch)
   - <dialog> close buttons via [data-close]
   - Ctrl+K / "/" palette open hook (palette.js registers the handler)
   Sab handlers EVENT DELEGATION se — inline onclick CSP se block hota hai. */
(function () {
  var root = document.documentElement;

  /* ---- toasts (flash cookie se render hue .toast) — 5s auto-hide -------- */
  document.querySelectorAll(".toast").forEach(function (el) {
    setTimeout(function () {
      el.classList.add("hide");
      setTimeout(function () { el.remove(); }, 250);
    }, 5000);
  });
  document.addEventListener("click", function (e) {
    var x = e.target.closest("[data-toast-dismiss]");
    if (x) x.closest(".toast").remove();
  });

  /* ---- data-confirm forms ---------------------------------------------- */
  document.addEventListener("submit", function (e) {
    var form = e.target.closest("form[data-confirm]");
    if (form && !window.confirm(form.getAttribute("data-confirm"))) e.preventDefault();
  });

  /* ---- [data-close] -> closest <dialog>.close() ------------------------- */
  document.addEventListener("click", function (e) {
    var btn = e.target.closest("[data-close]");
    if (btn) {
      var dlg = btn.closest("dialog");
      if (dlg) dlg.close();
    }
  });

  /* ---- JSON actions: fetch(url, {headers: csrfHeaders()}) --------------- */
  window.csrfHeaders = function (extra) {
    var m = document.cookie.match(/(?:^|;\s*)wecare_csrf=([^;]+)/);
    var headers = { "X-CSRF-Token": m ? decodeURIComponent(m[1]) : "" };
    if (extra) Object.assign(headers, extra);
    return headers;
  };

  /* ---- sidebar collapse (rail) — desktop only, persisted ---------------- */
  var RAIL_KEY = "wecare-rail";
  try {
    if (localStorage.getItem(RAIL_KEY) === "1") document.body.classList.add("sidebar-rail");
  } catch (e) { /* ignore */ }
  document.addEventListener("click", function (e) {
    var t = e.target.closest("[data-rail-toggle]");
    if (!t) return;
    var on = document.body.classList.toggle("sidebar-rail");
    try { localStorage.setItem(RAIL_KEY, on ? "1" : "0"); } catch (err) { /* ignore */ }
  });

  /* ---- mobile drawer ---------------------------------------------------- */
  document.addEventListener("click", function (e) {
    if (e.target.closest("[data-nav-toggle]")) {
      document.body.classList.toggle("nav-open");
    } else if (e.target.closest("[data-nav-close]")) {
      document.body.classList.remove("nav-open");
    }
  });
  document.addEventListener("keydown", function (e) {
    if (e.key === "Escape") document.body.classList.remove("nav-open");
  });

  /* ---- profile menu (sidebar bottom) ------------------------------------ */
  document.addEventListener("click", function (e) {
    var trigger = e.target.closest("[data-profile-menu]");
    var menu = document.getElementById("profile-menu");
    if (!menu) return;
    if (trigger) {
      e.stopPropagation();
      menu.classList.toggle("open");
      trigger.setAttribute("aria-expanded", menu.classList.contains("open") ? "true" : "false");
    } else if (!e.target.closest("#profile-menu")) {
      menu.classList.remove("open");
    }
  });

  /* ---- theme toggle (topbar + profile menu dono) ------------------------ */
  function currentTheme() {
    return root.getAttribute("data-theme") === "dark" ? "dark" : "light";
  }
  function applyTheme(next) {
    root.setAttribute("data-theme", next);
    try { localStorage.setItem("wecare-theme", next); } catch (e) { /* ignore */ }
    document.querySelectorAll("[data-theme-toggle]").forEach(function (b) {
      b.setAttribute("aria-label", next === "dark" ? "Switch to light theme" : "Switch to dark theme");
      b.setAttribute("title", next === "dark" ? "Light theme" : "Dark theme");
    });
    // charts/dashboard ko batao (dashboard.js isse sunta hai)
    window.dispatchEvent(new CustomEvent("wecare:theme", { detail: { theme: next } }));
  }
  document.addEventListener("click", function (e) {
    if (e.target.closest("[data-theme-toggle]")) {
      applyTheme(currentTheme() === "dark" ? "light" : "dark");
    }
  });
  applyTheme(currentTheme()); // aria-labels sync (page load par)
})();
