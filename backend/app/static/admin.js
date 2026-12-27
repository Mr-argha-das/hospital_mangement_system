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

  /* ---- data-confirm forms ----------------------------------------------
     Destructive actions ask through a styled dialog that reuses the shared
     .modal markup (components.js handles Esc, scrim click and focus trap).
     Falls back to the native confirm() if the DOM cannot be built. */
  var confirmEl = null;
  var pendingForm = null;

  function buildConfirm() {
    var el = document.createElement("div");
    el.className = "modal confirm";
    el.id = "confirm-dialog";
    el.setAttribute("role", "alertdialog");
    el.setAttribute("aria-modal", "true");
    el.setAttribute("aria-labelledby", "confirm-dialog-title");
    el.setAttribute("aria-describedby", "confirm-dialog-desc");
    el.innerHTML =
      '<div class="modal-scrim" data-close></div>' +
      '<div class="modal-panel" data-size="sm">' +
      '<div class="modal-head"><span class="modal-title" id="confirm-dialog-title">Please confirm</span>' +
      '<button class="icon-btn" type="button" data-close aria-label="Close">' +
      '<svg class="icon" aria-hidden="true"><use href="#i-x"></use></svg></button></div>' +
      '<div class="modal-body"><div class="confirm-copy">' +
      '<span class="confirm-icon" aria-hidden="true">' +
      '<svg class="icon"><use href="#i-triangle-alert"></use></svg></span>' +
      '<p id="confirm-dialog-desc"></p></div></div>' +
      '<div class="modal-actions">' +
      '<button class="btn btn-secondary" type="button" data-close>Cancel</button>' +
      '<button class="btn btn-danger" type="button" data-confirm-ok>Confirm</button>' +
      "</div></div>";
    document.body.appendChild(el);
    return el;
  }

  function closeConfirm() {
    if (confirmEl) confirmEl.classList.remove("open");
    pendingForm = null;
  }

  document.addEventListener("submit", function (e) {
    var form = e.target.closest("form[data-confirm]");
    if (!form) return;
    if (form.getAttribute("data-confirm-ok") === "1") {
      form.removeAttribute("data-confirm-ok");
      return;
    }
    var message = form.getAttribute("data-confirm");
    if (!message) return;
    e.preventDefault();
    try {
      if (!confirmEl) confirmEl = buildConfirm();
      confirmEl.querySelector("#confirm-dialog-desc").textContent = message;
      var title = form.getAttribute("data-confirm-title");
      confirmEl.querySelector("#confirm-dialog-title").textContent =
        title || "Please confirm";
      pendingForm = form;
      confirmEl.classList.add("open");
      var cancel = confirmEl.querySelector(".modal-actions .btn-secondary");
      if (cancel) cancel.focus();
    } catch (err) {
      /* very old browser: keep the guard, just use the native prompt */
      if (window.confirm(message)) form.submit();
    }
  });

  document.addEventListener("keydown", function (e) {
    if (e.key === "Escape" && confirmEl && confirmEl.classList.contains("open")) {
      closeConfirm();
    }
  });

  document.addEventListener("click", function (e) {
    if (e.target.closest("[data-confirm-ok]") && pendingForm) {
      var form = pendingForm;
      closeConfirm();
      form.setAttribute("data-confirm-ok", "1");
      if (form.requestSubmit) form.requestSubmit();
      else form.submit();
      return;
    }
    if (e.target.closest(".modal.confirm [data-close], .modal.confirm .modal-scrim")) {
      closeConfirm();
    }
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
  var railToggle = document.querySelector("[data-rail-toggle]");

  function syncRailToggle() {
    if (!railToggle) return;
    var collapsed = document.body.classList.contains("sidebar-rail");
    railToggle.setAttribute("aria-pressed", collapsed ? "true" : "false");
    railToggle.setAttribute("aria-label", collapsed ? "Expand sidebar" : "Collapse sidebar");
    railToggle.setAttribute("title", collapsed ? "Expand sidebar" : "Collapse sidebar");
  }

  try {
    if (localStorage.getItem(RAIL_KEY) === "1") document.body.classList.add("sidebar-rail");
  } catch (e) { /* ignore */ }
  syncRailToggle();
  document.addEventListener("click", function (e) {
    var t = e.target.closest("[data-rail-toggle]");
    if (!t) return;
    var on = document.body.classList.toggle("sidebar-rail");
    try { localStorage.setItem(RAIL_KEY, on ? "1" : "0"); } catch (err) { /* ignore */ }
    syncRailToggle();
  });

  /* ---- create panels (patients, doctors, staff, nurses, billing) -------- */
  document.addEventListener("click", function (e) {
    var opener = e.target.closest("[data-panel-toggle]");
    var closer = e.target.closest("[data-panel-close]");
    var control = opener || closer;
    if (!control) return;

    var panelId = control.getAttribute(opener ? "data-panel-toggle" : "data-panel-close");
    var panel = panelId && document.getElementById(panelId);
    if (!panel || panel.tagName.toLowerCase() !== "details") return;

    if (opener) {
      panel.open = !panel.open;
      opener.setAttribute("aria-expanded", panel.open ? "true" : "false");
      if (panel.open) {
        panel.scrollIntoView({ behavior: "smooth", block: "nearest" });
        var firstField = panel.querySelector("input:not([type=hidden]), select, textarea");
        if (firstField) firstField.focus({ preventScroll: true });
      }
    } else {
      panel.open = false;
      document.querySelectorAll("[data-panel-toggle]").forEach(function (button) {
        if (button.getAttribute("data-panel-toggle") === panelId) {
          button.setAttribute("aria-expanded", "false");
        }
      });
      var openerButton = Array.prototype.find.call(
        document.querySelectorAll("[data-panel-toggle]"),
        function (button) { return button.getAttribute("data-panel-toggle") === panelId; }
      );
      if (openerButton) openerButton.focus();
    }
  });
  document.querySelectorAll("[data-panel-toggle]").forEach(function (button) {
    var panel = document.getElementById(button.getAttribute("data-panel-toggle"));
    button.setAttribute("aria-expanded", panel && panel.open ? "true" : "false");
  });
  document.querySelectorAll("details.panel[id]").forEach(function (panel) {
    panel.addEventListener("toggle", function () {
      document.querySelectorAll("[data-panel-toggle]").forEach(function (button) {
        if (button.getAttribute("data-panel-toggle") === panel.id) {
          button.setAttribute("aria-expanded", panel.open ? "true" : "false");
        }
      });
    });
  });

  /* ---- mobile drawer ---------------------------------------------------- */
  var navToggle = document.querySelector("[data-nav-toggle]");
  function setNavOpen(open) {
    document.body.classList.toggle("nav-open", open);
    if (navToggle) {
      navToggle.setAttribute("aria-expanded", open ? "true" : "false");
      navToggle.setAttribute("aria-label", open ? "Close navigation menu" : "Open navigation menu");
      navToggle.setAttribute("title", open ? "Close navigation" : "Open navigation");
    }
  }
  document.addEventListener("click", function (e) {
    if (e.target.closest("[data-nav-toggle]")) {
      setNavOpen(!document.body.classList.contains("nav-open"));
    } else if (e.target.closest("[data-nav-close]") || e.target.closest("[data-nav-link]")) {
      setNavOpen(false);
    }
  });
  document.addEventListener("keydown", function (e) {
    if (e.key === "Escape") setNavOpen(false);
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

  /* ---- equipment assignment charge preview ----------------------------- */
  var rateInput = document.getElementById("equipment-rate");
  var basisInput = document.getElementById("billing-basis");
  var startInput = document.getElementById("equipment-start");
  var endInput = document.getElementById("equipment-end");
  var totalOutput = document.getElementById("equipment-total-preview");
  function updateEquipmentTotal() {
    if (!rateInput || !basisInput || !startInput || !endInput || !totalOutput) return;
    var rate = Number(rateInput.value);
    if (!Number.isFinite(rate) || rate < 0 || !startInput.value || !endInput.value) {
      totalOutput.textContent = "Enter a rate and date range.";
      return;
    }
    var start = new Date(startInput.value + "T00:00:00Z");
    var end = new Date(endInput.value + "T00:00:00Z");
    if (Number.isNaN(start.getTime()) || Number.isNaN(end.getTime()) || end < start) {
      totalOutput.textContent = "End date must be on or after start date.";
      return;
    }
    var total;
    if (basisInput.value === "DAY") {
      total = rate * (Math.round((end - start) / 86400000) + 1);
    } else {
      total = 0;
      var cursor = new Date(start.getTime());
      while (cursor <= end) {
        var year = cursor.getUTCFullYear();
        var month = cursor.getUTCMonth();
        var daysInMonth = new Date(Date.UTC(year, month + 1, 0)).getUTCDate();
        var monthEnd = new Date(Date.UTC(year, month, daysInMonth));
        var activeEnd = monthEnd < end ? monthEnd : end;
        var activeDays = Math.round((activeEnd - cursor) / 86400000) + 1;
        total += rate * activeDays / daysInMonth;
        cursor = new Date(Date.UTC(year, month + 1, 1));
      }
    }
    totalOutput.textContent = new Intl.NumberFormat("en-IN", {
      style: "currency", currency: "INR", minimumFractionDigits: 2,
    }).format(total);
  }
  [rateInput, basisInput, startInput, endInput].forEach(function (el) {
    if (el) el.addEventListener("input", updateEquipmentTotal);
    if (el) el.addEventListener("change", updateEquipmentTotal);
  });
  updateEquipmentTotal();
})();

/* ---- rich nurse consent terms editor ---------------------------------- */
(function () {
  function richEditorFrom(target) {
    return target && target.closest("[data-rich-editor]");
  }

  document.addEventListener("mousedown", function (event) {
    if (event.target.closest("[data-rich-editor] .rich-toolbar button")) {
      // Keep the text selection in the editable surface while clicking toolbar.
      event.preventDefault();
    }
  });

  document.addEventListener("click", function (event) {
    var button = event.target.closest("[data-rich-command], [data-rich-block], [data-rich-font-size], [data-rich-align]");
    if (!button) return;
    var editor = richEditorFrom(button);
    if (!editor) return;
    var body = editor.querySelector("[data-rich-body]");
    if (!body) return;
    body.focus();

    var command = button.getAttribute("data-rich-command");
    var block = button.getAttribute("data-rich-block");
    var size = button.getAttribute("data-rich-font-size");
    var align = button.getAttribute("data-rich-align");
    if (command) {
      document.execCommand(command, false, null);
    } else if (block) {
      document.execCommand("formatBlock", false, block);
    } else if (size) {
      document.execCommand("fontSize", false, size);
    } else if (align) {
      var selection = window.getSelection();
      var node = selection && selection.anchorNode;
      var element = node && (node.nodeType === 1 ? node : node.parentElement);
      var paragraph = element && element.closest("p, div, h1, h2, h3, h4, h5, blockquote, li");
      if (!paragraph || !body.contains(paragraph)) paragraph = body;
      paragraph.classList.remove("align-left", "align-center", "align-right", "align-justify");
      paragraph.classList.add("align-" + align);
    }
  });

  document.addEventListener("submit", function (event) {
    var form = event.target;
    form.querySelectorAll("[data-rich-editor]").forEach(function (editor) {
      var body = editor.querySelector("[data-rich-body]");
      var source = editor.querySelector("[data-rich-source]");
      if (body && source) source.value = body.innerHTML;
    });
  }, true);
})();
