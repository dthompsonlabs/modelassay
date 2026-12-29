// Applies saved display settings before the first paint, so the page never flashes.
(function () {
  var saved = {};
  try {
    saved = JSON.parse(localStorage.getItem("modelassay-display") || "{}") || {};
  } catch (_) {
    // Storage can be blocked or hold old data. The defaults still work.
  }
  var root = document.documentElement;
  var system = matchMedia("(prefers-color-scheme: dark)");
  var dark = saved.theme === "dark" || (saved.theme !== "light" && system.matches);
  var contrast = saved.contrast === "high" || (saved.contrast !== "standard" && matchMedia("(prefers-contrast: more)").matches);
  root.dataset.theme = dark ? "dark" : "light";
  root.dataset.contrast = contrast ? "high" : "standard";
  root.dataset.text = ["115", "130", "150"].indexOf(saved.text) >= 0 ? saved.text : "100";
  root.dataset.font = saved.font === "legible" ? "legible" : "standard";
  root.dataset.colors = saved.colors === "safe" ? "safe" : "standard";
  root.dataset.motion = saved.motion === "off" ? "off" : "system";
})();
