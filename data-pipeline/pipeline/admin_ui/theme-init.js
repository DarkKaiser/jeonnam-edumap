(function () {
  "use strict";
  try {
    var saved = localStorage.getItem("edumap_admin_theme");
    if (saved === "light" || saved === "dark") {
      document.documentElement.setAttribute("data-theme", saved);
    }
  } catch (_e) {}
})();
