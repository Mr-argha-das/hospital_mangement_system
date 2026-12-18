/* components.js — modal/drawer open-close + focus, file upload previews,
   data_table enhancements (sort, bulk select, density, column visibility).
   Progressive enhancement: markup bina JS ke bhi readable hai. */
(function () {
  /* ---------- modal / drawer ------------------------------------------- */
  var lastFocus = null;

  function openOverlay(el) {
    lastFocus = document.activeElement;
    el.classList.add("open");
    var f = el.querySelector("input, select, textarea, button:not([data-close])");
    if (f) f.focus();
  }
  function closeOverlay(el) {
    el.classList.remove("open");
    if (lastFocus && lastFocus.focus) lastFocus.focus();
  }
  document.addEventListener("click", function (e) {
    var opener = e.target.closest("[data-modal-open], [data-drawer-open]");
    if (opener) {
      var id = opener.getAttribute("data-modal-open") || opener.getAttribute("data-drawer-open");
      var ov = document.getElementById(id);
      if (ov) { e.preventDefault(); openOverlay(ov); return; }
    }
    var closer = e.target.closest(".modal.open [data-close], .drawer.open [data-close]");
    if (closer) {
      e.preventDefault();
      closeOverlay(closer.closest(".modal, .drawer"));
    }
  });
  document.addEventListener("keydown", function (e) {
    if (e.key === "Escape") {
      var open = document.querySelector(".modal.open, .drawer.open");
      if (open) { closeOverlay(open); return; }
    }
    // simple focus trap for open overlays
    if (e.key === "Tab") {
      var ov = document.querySelector(".modal.open, .drawer.open");
      if (!ov) return;
      var f = ov.querySelectorAll('a[href], button:not([disabled]), input:not([type=hidden]), select, textarea');
      if (!f.length) return;
      var first = f[0], last = f[f.length - 1];
      if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
      else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
    }
  });

  /* ---------- file upload: drag-drop + preview -------------------------- */
  document.addEventListener("click", function (e) {
    var drop = e.target.closest("[data-file-drop]");
    if (drop && !e.target.closest("[data-file-clear]")) {
      var input = drop.querySelector('input[type="file"]');
      if (input && e.target !== input) input.click();
    }
    var clear = e.target.closest("[data-file-clear]");
    if (clear) {
      var field = clear.closest(".field");
      var inp = field && field.querySelector('input[type="file"]');
      if (inp) inp.value = "";
      var prev = field && field.querySelector("[data-file-preview]");
      if (prev) prev.classList.remove("show");
    }
  });
  document.addEventListener("change", function (e) {
    var input = e.target;
    if (!input.matches || !input.matches('input[type="file"]')) return;
    var field = input.closest(".field");
    if (!field) return;
    var prev = field.querySelector("[data-file-preview]");
    if (!prev) return;
    var file = input.files && input.files[0];
    if (!file) { prev.classList.remove("show"); return; }
    prev.querySelector("[data-file-name]").textContent = file.name;
    var img = prev.querySelector("[data-file-img]");
    if (img && file.type.indexOf("image/") === 0) {
      img.src = URL.createObjectURL(file);
      img.style.display = "";
    } else if (img) {
      img.removeAttribute("src");
      img.style.display = "none";
    }
    prev.classList.add("show");
  });
  document.addEventListener("dragover", function (e) {
    var drop = e.target.closest && e.target.closest("[data-file-drop]");
    if (drop) { e.preventDefault(); drop.classList.add("dragover"); }
  });
  document.addEventListener("dragleave", function (e) {
    var drop = e.target.closest && e.target.closest("[data-file-drop]");
    if (drop) drop.classList.remove("dragover");
  });
  document.addEventListener("drop", function (e) {
    var drop = e.target.closest && e.target.closest("[data-file-drop]");
    if (!drop) return;
    e.preventDefault();
    drop.classList.remove("dragover");
    var input = drop.querySelector('input[type="file"]');
    if (input && e.dataTransfer && e.dataTransfer.files.length) {
      input.files = e.dataTransfer.files;
      input.dispatchEvent(new Event("change", { bubbles: true }));
    }
  });

  /* ---------- data_table: sort / bulk / density / columns --------------- */
  function cellText(td) {
    var t = (td.textContent || "").trim();
    var num = parseFloat(t.replace(/[^\d.-]/g, ""));
    return isNaN(num) ? { s: t.toLowerCase(), n: null } : { s: t.toLowerCase(), n: num };
  }
  document.addEventListener("click", function (e) {
    var th = e.target.closest("th.sortable");
    if (th) {
      var table = th.closest("table");
      var idx = Array.prototype.indexOf.call(th.parentNode.children, th);
      var dir = th.getAttribute("aria-sort") === "ascending" ? -1 : 1;
      table.querySelectorAll("th[aria-sort]").forEach(function (h) {
        h.removeAttribute("aria-sort");
        var ind = h.querySelector(".sort-ind");
        if (ind) ind.textContent = "↕";
      });
      th.setAttribute("aria-sort", dir === 1 ? "ascending" : "descending");
      var ind = th.querySelector(".sort-ind");
      if (ind) ind.textContent = dir === 1 ? "↑" : "↓";
      var tbody = table.tBodies[0];
      var rows = Array.prototype.slice.call(tbody.rows).filter(function (r) {
        return !r.querySelector("td.empty");
      });
      rows.sort(function (a, b) {
        var x = cellText(a.cells[idx]), y = cellText(b.cells[idx]);
        if (x.n !== null && y.n !== null) return (x.n - y.n) * dir;
        return x.s.localeCompare(y.s) * dir;
      });
      rows.forEach(function (r) { tbody.appendChild(r); });
      return;
    }

    // bulk select
    var bulkAll = e.target.closest("[data-bulk-all]");
    if (bulkAll) {
      var wrap = bulkAll.closest("[data-table]");
      wrap.querySelectorAll("[data-bulk-row]").forEach(function (cb) {
        cb.checked = bulkAll.checked;
      });
      updateBulk(wrap);
      return;
    }
    var rowCb = e.target.closest("[data-bulk-row]");
    if (rowCb) { updateBulk(rowCb.closest("[data-table]")); return; }
    var clearBtn = e.target.closest("[data-bulk-clear]");
    if (clearBtn) {
      var w = clearBtn.closest("[data-table]");
      w.querySelectorAll("[data-bulk-row], [data-bulk-all]").forEach(function (cb) { cb.checked = false; });
      updateBulk(w);
      return;
    }

    // density
    var dens = e.target.closest("[data-density-toggle]");
    if (dens) {
      var tbl = dens.closest("[data-table]").querySelector(".data-table");
      tbl.classList.toggle("dense");
      try {
        localStorage.setItem("wecare-density", tbl.classList.contains("dense") ? "dense" : "normal");
      } catch (err) { /* ignore */ }
      return;
    }

    // column visibility
    var colT = e.target.closest("[data-col-toggle]");
    if (colT) {
      var i = +colT.getAttribute("data-col-toggle");
      var table2 = colT.closest("table");
      table2.querySelectorAll("tr").forEach(function (tr) {
        var cell = tr.cells[i + (tr.querySelector("[data-bulk-row]") ? 1 : 0)];
        if (cell) cell.style.display = colT.checked ? "" : "none";
      });
    }
  });
  document.addEventListener("keydown", function (e) {
    if (e.key === "Enter" || e.key === " ") {
      var th = e.target.closest && e.target.closest("th.sortable");
      if (th) { e.preventDefault(); th.click(); }
    }
  });

  function updateBulk(wrap) {
    if (!wrap) return;
    var bar = wrap.querySelector("[data-bulk-bar]");
    if (!bar) return;
    var n = wrap.querySelectorAll("[data-bulk-row]:checked").length;
    bar.classList.toggle("show", n > 0);
    var count = bar.querySelector("[data-bulk-count]");
    if (count) count.textContent = n;
  }

  // density restore
  try {
    if (localStorage.getItem("wecare-density") === "dense") {
      document.querySelectorAll(".data-table").forEach(function (t) { t.classList.add("dense"); });
    }
  } catch (e) { /* ignore */ }
})();
