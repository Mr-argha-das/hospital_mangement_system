/* Live duty map — Leaflet + OSM tiles (koi API key nahi).
   Har 30s /admin/attendance/live-data se refresh; stale markers grey. */
(function () {
  var map = L.map("duty-map").setView([26.9124, 75.7873], 12); // default Jaipur
  L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 19,
    attribution: "&copy; OpenStreetMap contributors",
  }).addTo(map);

  var layer = L.layerGroup().addTo(map);
  var bounds = null;

  var freshIcon = L.divIcon({
    className: "",
    html: '<div style="width:14px;height:14px;border-radius:50%;background:#176B5B;border:2px solid #fff;box-shadow:0 0 4px rgba(0,0,0,.5)"></div>',
    iconSize: [14, 14],
    iconAnchor: [7, 7],
  });
  var staleIcon = L.divIcon({
    className: "",
    html: '<div style="width:14px;height:14px;border-radius:50%;background:#9AA5A1;border:2px solid #fff;box-shadow:0 0 4px rgba(0,0,0,.5)"></div>',
    iconSize: [14, 14],
    iconAnchor: [7, 7],
  });

  function esc(s) {
    var d = document.createElement("div");
    d.textContent = s == null ? "" : String(s);
    return d.innerHTML;
  }

  function refresh() {
    fetch("/admin/attendance/live-data", { credentials: "same-origin" })
      .then(function (r) {
        if (!r.ok) throw new Error("HTTP " + r.status);
        return r.json();
      })
      .then(function (data) {
        layer.clearLayers();
        bounds = null;
        var placed = 0;
        (data.on_duty || []).forEach(function (d) {
          if (!d.location) return; // location nahi = map par marker nahi
          var latlng = [d.location.lat, d.location.lng];
          var marker = L.marker(latlng, { icon: d.stale ? staleIcon : freshIcon });
          var when = d.updated_at
            ? new Date(d.updated_at).toLocaleString()
            : "kabhi nahi";
          marker.bindPopup(
            "<b>" + esc(d.nurse_name || d.phone) + "</b><br>" +
            "Ward: " + esc(d.ward || "—") + "<br>" +
            (d.stale ? "STALE — " : "Updated: ") + esc(when)
          );
          marker.addTo(layer);
          bounds = bounds ? bounds.extend(latlng) : L.latLngBounds(latlng, latlng);
          placed++;
        });
        document.getElementById("count-note").textContent =
          placed + " on-duty location(s) — " + (data.count || 0) + " checked in";
        if (bounds) map.fitBounds(bounds.pad(0.3));
        document.getElementById("refresh-note").textContent =
          "Auto-refresh: 30s (last " + new Date().toLocaleTimeString() + ")";
      })
      .catch(function (e) {
        document.getElementById("refresh-note").textContent =
          "Refresh failed: " + e.message;
      });
  }

  refresh();
  setInterval(refresh, 30000); // spec: 30s auto-refresh
})();
