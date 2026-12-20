/* Import report — auto-refresh while the batch is still running.
   Marker carries the progress endpoint so no inline script is needed (CSP). */
(function () {
  var marker = document.querySelector("[data-import-poll]");
  if (!marker) return;
  var url = marker.getAttribute("data-import-poll");
  var tries = 0;
  var timer = setInterval(function () {
    tries += 1;
    fetch(url, { credentials: "same-origin", headers: { Accept: "application/json" } })
      .then(function (r) { return r.json(); })
      .then(function (d) {
        if (d.status === "DONE" || d.status === "FAILED" || d.status === "ROLLED_BACK") {
          clearInterval(timer);
          location.reload();
        }
      })
      .catch(function () {});
    if (tries > 300) clearInterval(timer);   /* 10 min max */
  }, 2000);
})();
