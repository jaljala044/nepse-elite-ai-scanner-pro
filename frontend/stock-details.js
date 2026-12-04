/* Stock details tab controller */
(() => {
  const el = id => document.getElementById(id);
  // Keep this ID aligned with frontend/index.html.
  const section = el("stock-details");
  if (!section) return;

  // Capture the original profile opener before installing the public wrapper.
  // Calling the wrapped function from openStockDetails would recurse forever.
  const openProfile = window.__nepseOpenSymbol;

  const tabs = section.querySelectorAll(".sd-tab");
  const contents = section.querySelectorAll(".sd-tab-content");

  tabs.forEach(tab => {
    tab.addEventListener("click", () => {
      const target = tab.dataset.tab;
      tabs.forEach(t => t.classList.remove("active"));
      contents.forEach(c => c.classList.remove("active"));
      tab.classList.add("active");
      const targetContent = el("sd-tab-" + target);
      if (targetContent) targetContent.classList.add("active");
    });
  });

  function copyContent(sourceId, targetId) {
    const source = el(sourceId);
    const target = el(targetId);
    if (source && target) target.innerHTML = source.innerHTML;
  }

  // Public entry point: optionally invoke the original profile loader once,
  // then mirror its current rendered panels into the stock-details workspace.
  window.openStockDetails = function(symbol, invokeProfile = true) {
    symbol = (symbol || "").trim().toUpperCase();
    if (!symbol) return;
    if (invokeProfile && typeof openProfile === "function") openProfile(symbol);

    section.hidden = false;
    el("sd-symbol").textContent = symbol;
    el("sd-name").textContent = "Company profile · provisional data shown only where available";

    copyContent("company-profile", "sd-profile-content");
    copyContent("live-quote-strip", "sd-quote-content");
    copyContent("scan-detail", "sd-scanner-content");
    copyContent("financial-results", "sd-financials-content");
    copyContent("broker-results", "sd-broker-content");
    copyContent("live-fs-results", "sd-floorsheet-content");
    copyContent("cp-quote", "sd-stats-content");
    copyContent("cp-horizons", "sd-horizons-content");

    section.scrollIntoView({
      behavior: window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth",
      block: "start"
    });
  };

  // All existing callers keep using __nepseOpenSymbol. The original live
  // profile loader runs once; the detail view is then synchronized without
  // calling the wrapper recursively.
  window.__nepseOpenSymbol = function(symbol) {
    if (typeof openProfile === "function") openProfile(symbol);
    window.openStockDetails(symbol, false);
  };
})();
