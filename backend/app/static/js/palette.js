/* palette.js — Ctrl+K (ya "/") command palette.
   Static nav items (allowed menu se) + live search /admin/api/search
   (nurses/patients/doctors, name ya phone). Keyboard: ↑↓ select, Enter go,
   Esc close. Focus trap-ish: input me hi focus rehta hai. */
(function () {
  var overlay = document.getElementById("palette");
  if (!overlay) return;
  var input = document.getElementById("palette-input");
  var results = document.getElementById("palette-results");
  var sel = 0;
  var timer = null;
  var navItems = [];

  // server ne menu JSON diya hai (base.html data attribute se)
  try {
    navItems = JSON.parse(document.body.getAttribute("data-palette-nav") || "[]");
  } catch (e) { navItems = []; }

  function open() {
    overlay.classList.add("open");
    input.value = "";
    render(navItems, "");
    input.focus();
  }
  function close() {
    overlay.classList.remove("open");
  }
  function isOpen() {
    return overlay.classList.contains("open");
  }

  function render(items, term) {
    sel = 0;
    if (!items.length) {
      results.innerHTML =
        '<div class="palette-empty">' +
        (term ? "No matches for “" + escapeHtml(term) + "”" : "Type to search nurses, patients, doctors…") +
        "</div>";
      return;
    }
    var html = "";
    if (term) html += '<div class="palette-group">Results</div>';
    else html += '<div class="palette-group">Jump to</div>';
    items.forEach(function (it, i) {
      html +=
        '<a class="palette-item' + (i === 0 ? " sel" : "") + '" href="' + it.url + '" data-i="' + i + '">' +
        '<svg class="icon" aria-hidden="true"><use href="#i-' + (it.icon || "corner-down-left") + '"></use></svg>' +
        "<span>" + escapeHtml(it.label) + "</span>" +
        (it.sub ? '<span class="meta">' + escapeHtml(it.sub) + "</span>" : "") +
        "</a>";
    });
    results.innerHTML = html;
  }

  function escapeHtml(s) {
    return String(s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }

  function move(delta) {
    var items = results.querySelectorAll(".palette-item");
    if (!items.length) return;
    items[sel] && items[sel].classList.remove("sel");
    sel = (sel + delta + items.length) % items.length;
    items[sel].classList.add("sel");
    items[sel].scrollIntoView({ block: "nearest" });
  }

  function search(term) {
    fetch("/admin/api/search?q=" + encodeURIComponent(term), { credentials: "same-origin" })
      .then(function (r) { return r.ok ? r.json() : { results: [] }; })
      .then(function (data) {
        var mapped = (data.results || []).map(function (r) {
          return { label: r.label, sub: r.sub, url: r.url, icon: r.kind === "nurse" ? "users" : r.kind === "doctor" ? "stethoscope" : "bed" };
        });
        render(mapped, term);
      })
      .catch(function () {
        results.innerHTML = '<div class="palette-empty">Search failed — check connection.</div>';
      });
  }

  input.addEventListener("input", function () {
    var term = input.value.trim();
    clearTimeout(timer);
    if (term.length < 2) {
      render(navItems, "");
      return;
    }
    timer = setTimeout(function () { search(term); }, 220); // debounce
  });

  overlay.addEventListener("click", function (e) {
    if (e.target.closest("[data-palette-close]") || e.target.classList.contains("palette-scrim")) close();
  });

  document.addEventListener("keydown", function (e) {
    var inField = /^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement.tagName);
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
      e.preventDefault();
      isOpen() ? close() : open();
      return;
    }
    if (e.key === "/" && !inField && !isOpen()) {
      e.preventDefault();
      open();
      return;
    }
    if (!isOpen()) return;
    if (e.key === "Escape") { e.preventDefault(); close(); }
    else if (e.key === "ArrowDown") { e.preventDefault(); move(1); }
    else if (e.key === "ArrowUp") { e.preventDefault(); move(-1); }
    else if (e.key === "Enter") {
      var item = results.querySelectorAll(".palette-item")[sel];
      if (item) { e.preventDefault(); window.location.href = item.getAttribute("href"); }
    }
  });

  document.addEventListener("click", function (e) {
    if (e.target.closest("[data-palette-open]")) { e.preventDefault(); open(); }
  });
})();
