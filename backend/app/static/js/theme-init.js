/* theme-init.js — <head> mein SYNCHRONOUS (no defer): paint se pehle
   data-theme set kare taaki flash na ho. localStorage try/catch (private
   mode). Pehle user ka choice, warna OS prefers-color-scheme. */
(function () {
  try {
    var saved = localStorage.getItem("wecare-theme");
    if (saved === "light" || saved === "dark") {
      document.documentElement.setAttribute("data-theme", saved);
      return;
    }
  } catch (e) { /* storage blocked — OS preference se age badho */ }
  if (window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches) {
    document.documentElement.setAttribute("data-theme", "dark");
  } else {
    document.documentElement.setAttribute("data-theme", "light");
  }
})();
