/* dashboard.js — Chart.js (trend + duty donut), Leaflet map, dark-mode
   re-theme, skeleton -> ready, error card + retry. Data server se JSON
   attributes me aata hai (koi extra fetch nahi). */
(function () {
  var charts = [];
  var mapObj = null;
  var mapMarkers = null;

  function cssVar(name, fallback) {
    var v = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
    return v || fallback;
  }
  function palette() {
    return {
      present: cssVar("--chart-present", "#1f8a75"),
      absent: cssVar("--chart-absent", "#869590"),
      grid: cssVar("--chart-grid", "#e5ece9"),
      tick: cssVar("--chart-tick", "#5b6b65"),
      brand: cssVar("--brand-500", "#1f8a75"),
      info: cssVar("--info", "#2f6fde"),
      accent: cssVar("--accent", "#f2a65a"),
      neutral: cssVar("--ink-400", "#869590"),
      surface: cssVar("--surface", "#ffffff"),
    };
  }

  function showBoxError(box, message, retry) {
    box.classList.remove("ready");
    var old = box.querySelector(".chart-error");
    if (old) old.remove();
    var err = document.createElement("div");
    err.className = "chart-error";
    err.innerHTML =
      '<div class="error-card"><svg class="icon" aria-hidden="true"><use href="#i-triangle-alert"></use></svg>' +
      "<span>" + message + "</span>" +
      '<button class="btn btn-secondary btn-sm" type="button" data-retry>Retry</button></div>';
    box.appendChild(err);
    err.querySelector("[data-retry]").addEventListener("click", function () {
      err.remove();
      retry();
    });
  }

  /* ---------------- trend chart --------------------------------------- */
  function initTrend() {
    var el = document.getElementById("trend-chart");
    if (!el) return;
    var box = el.closest("[data-chart-box]");
    try {
      if (typeof Chart === "undefined") throw new Error("Chart.js missing");
      var series = JSON.parse(el.getAttribute("data-series"));
      var p = palette();
      if (charts[0]) charts[0].destroy();

      var datasets;
      if (series.kind === "hourly") {
        datasets = [{
          label: "Punch-ins",
          data: series.present,
          borderColor: p.present,
          backgroundColor: hexAlpha(p.present, 0.15),
          fill: true,
          tension: 0.35,
          pointRadius: 2,
          pointHoverRadius: 5,
          borderWidth: 2,
        }];
      } else {
        datasets = [
          {
            label: "Present",
            data: series.present,
            borderColor: p.present,
            backgroundColor: hexAlpha(p.present, 0.15),
            fill: true,
            tension: 0.35,
            pointRadius: 0,
            pointHoverRadius: 5,
            borderWidth: 2,
          },
          {
            label: "Absent",
            data: series.absent,
            borderColor: p.absent,
            backgroundColor: hexAlpha(p.absent, 0.08),
            fill: true,
            tension: 0.35,
            pointRadius: 0,
            pointHoverRadius: 5,
            borderWidth: 2,
            borderDash: [5, 4],
          },
        ];
      }
      charts[0] = new Chart(el.getContext("2d"), {
        type: "line",
        data: { labels: series.labels, datasets: datasets },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          interaction: { mode: "index", intersect: false },
          plugins: {
            legend: { display: false },
            tooltip: {
              backgroundColor: p.surface,
              titleColor: cssVar("--ink-900", "#16211d"),
              bodyColor: cssVar("--ink-700", "#35433e"),
              borderColor: p.grid,
              borderWidth: 1,
              padding: 10,
              displayColors: true,
            },
          },
          scales: {
            x: {
              grid: { color: p.grid, drawBorder: false },
              ticks: { color: p.tick, font: { size: 11 }, maxRotation: 0, autoSkipPadding: 12 },
            },
            y: {
              beginAtZero: true,
              grid: { color: p.grid, drawBorder: false },
              ticks: { color: p.tick, font: { size: 11 }, precision: 0, stepSize: 1 },
            },
          },
        },
      });
      box.classList.add("ready");
    } catch (e) {
      showBoxError(box, "Chart could not load.", initTrend);
    }
  }

  /* ---------------- duty coverage donut -------------------------------- */
  function initShift() {
    var el = document.getElementById("shift-chart");
    if (!el) return;
    var box = el.closest("[data-chart-box]");
    try {
      if (typeof Chart === "undefined") throw new Error("Chart.js missing");
      var data = JSON.parse(el.getAttribute("data-shifts"));
      var p = palette();
      var colors = [p.brand, p.info, p.accent, p.neutral];
      if (charts[1]) charts[1].destroy();
      charts[1] = new Chart(el.getContext("2d"), {
        type: "doughnut",
        data: {
          labels: data.labels,
          datasets: [{
            data: data.values,
            backgroundColor: colors,
            borderColor: p.surface,
            borderWidth: 3,
            hoverOffset: 6,
          }],
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          cutout: "66%",
          plugins: {
            legend: { display: false },
            tooltip: {
              backgroundColor: p.surface,
              titleColor: cssVar("--ink-900", "#16211d"),
              bodyColor: cssVar("--ink-700", "#35433e"),
              borderColor: p.grid,
              borderWidth: 1,
            },
          },
        },
      });
      // custom legend (label + count)
      var legend = document.getElementById("shift-legend");
      if (legend) {
        legend.innerHTML = data.labels
          .map(function (label, i) {
            return '<span><i style="background:' + colors[i] + '"></i>' + label + " · " + data.values[i] + "</span>";
          })
          .join("");
      }
      box.classList.add("ready");
    } catch (e) {
      showBoxError(box, "Chart could not load.", initShift);
    }
  }

  /* ---------------- live duty map -------------------------------------- */
  function initMap() {
    var el = document.getElementById("dash-map");
    if (!el) return;
    try {
      if (typeof L === "undefined") throw new Error("Leaflet missing");
      var pins = JSON.parse(el.getAttribute("data-pins") || "[]");
      if (mapObj) { mapObj.remove(); mapObj = null; }
      mapObj = L.map(el, { scrollWheelZoom: false }).setView([26.9124, 75.7873], 12);
      L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
        maxZoom: 19,
        attribution: "&copy; OpenStreetMap contributors",
      }).addTo(mapObj);
      mapMarkers = L.layerGroup().addTo(mapObj);
      renderMapPins(pins);
      refreshDashboardMap();
      if (!el.dataset.refreshStarted) {
        el.dataset.refreshStarted = "true";
        window.setInterval(refreshDashboardMap, 30000);
      }
      setTimeout(function () { mapObj && mapObj.invalidateSize(); }, 100);
    } catch (e) {
      var frame = el.parentElement;
      frame.innerHTML =
        '<div class="chart-error"><div class="error-card">' +
        '<svg class="icon" aria-hidden="true"><use href="#i-triangle-alert"></use></svg>' +
        "<span>Map could not load.</span>" +
        '<button class="btn btn-secondary btn-sm" type="button" data-retry>Retry</button></div></div>';
      var btn = frame.querySelector("[data-retry]");
      if (btn) btn.addEventListener("click", function () {
        frame.replaceChildren();
        var restored = document.createElement("div");
        restored.id = "dash-map";
        restored.setAttribute("data-pins", el.getAttribute("data-pins") || "[]");
        frame.appendChild(restored);
        initMap();
      });
    }
  }

  function renderMapPins(pins) {
    if (!mapObj || !mapMarkers) return;
    mapMarkers.clearLayers();
    var bounds = [];
    pins.forEach(function (p) {
      if (p.lat == null || p.lng == null) return;
      var color = p.stale ? "#869590" : "#176b5b";
      var icon = L.divIcon({
        className: "",
        html: '<div style="width:16px;height:16px;border-radius:50%;background:' + color +
          ';border:3px solid #fff;box-shadow:0 1px 6px rgba(0,0,0,.35)"></div>',
        iconSize: [16, 16],
        iconAnchor: [8, 8],
      });
      L.marker([p.lat, p.lng], { icon: icon }).addTo(mapMarkers)
        .bindPopup("<strong>" + escapeHtml(p.name) + "</strong><br>Last seen " + escapeHtml(p.last_seen));
      bounds.push([p.lat, p.lng]);
    });
    if (bounds.length) mapObj.fitBounds(bounds, { padding: [24, 24], maxZoom: 14 });
  }

  function refreshDashboardMap() {
    var el = document.getElementById("dash-map");
    if (!el) return;
    fetch("/admin/attendance/live-data", { credentials: "same-origin" })
      .then(function (response) {
        if (!response.ok) throw new Error("Live locations unavailable");
        return response.json();
      })
      .then(function (data) {
        var nurses = data.on_duty || [];
        var pins = nurses.map(function (nurse) {
          return {
            name: nurse.nurse_name || nurse.phone || "Nurse",
            lat: nurse.location ? nurse.location.lat : null,
            lng: nurse.location ? nurse.location.lng : null,
            stale: !!nurse.stale,
            last_seen: nurse.updated_at ? new Date(nurse.updated_at).toLocaleString() : "No location yet",
            ward: nurse.ward || "",
          };
        });
        renderMapPins(pins);
        var count = document.getElementById("dash-map-count");
        if (count) count.textContent = nurses.length + " nurse" + (nurses.length === 1 ? "" : "s") + " checked in";
        var list = document.getElementById("dash-map-nurses");
        if (list) {
          list.replaceChildren();
          var shown = 0;
          nurses.forEach(function (nurse) {
            if (!nurse.location) return;
            shown++;
            var item = document.createElement("li");
            if (nurse.stale) item.className = "stale";
            var dot = document.createElement("span");
            dot.className = "dot " + (nurse.stale ? "dot-stale" : "dot-fresh");
            dot.setAttribute("aria-hidden", "true");
            var details = document.createElement("span");
            details.className = "grow";
            var title = document.createElement("strong");
            title.textContent = nurse.nurse_name || nurse.phone || "Nurse";
            details.appendChild(title);
            if (nurse.ward) {
              var ward = document.createElement("span");
              ward.className = "muted xsmall";
              ward.textContent = " · " + nurse.ward;
              details.appendChild(ward);
            }
            details.appendChild(document.createElement("br"));
            var seen = document.createElement("span");
            seen.className = "xsmall muted";
            seen.textContent = "Last seen " + (nurse.updated_at ? new Date(nurse.updated_at).toLocaleString() : "No location yet");
            details.appendChild(seen);
            item.appendChild(dot);
            item.appendChild(details);
            if (nurse.stale) {
              var stale = document.createElement("span");
              stale.className = "muted xsmall";
              stale.textContent = "Stale";
              item.appendChild(stale);
            }
            list.appendChild(item);
          });
          if (!shown) {
            var empty = document.createElement("li");
            empty.className = "muted";
            empty.textContent = nurses.length ? "Waiting for nurse location updates." : "No nurses checked in right now.";
            list.appendChild(empty);
          }
        }
      })
      .catch(function () {});
  }

  function escapeHtml(s) {
    return String(s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }

  function hexAlpha(hex, a) {
    // "#rrggbb" -> rgba string (charts fill ke liye)
    var h = hex.replace("#", "");
    if (h.length === 3) h = h.split("").map(function (c) { return c + c; }).join("");
    var n = parseInt(h, 16);
    if (isNaN(n)) return "rgba(31,138,117," + a + ")";
    return "rgba(" + ((n >> 16) & 255) + "," + ((n >> 8) & 255) + "," + (n & 255) + "," + a + ")";
  }

  function initAll() {
    initTrend();
    initShift();
    initMap();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initAll);
  } else {
    initAll();
  }

  // dark/light switch par charts + map re-theme
  window.addEventListener("wecare:theme", function () {
    initTrend();
    initShift();
  });
})();
