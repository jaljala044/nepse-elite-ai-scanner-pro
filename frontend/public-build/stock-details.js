/* Stock details tab controller */
(() => {
  const el = id => document.getElementById(id);
  const section = el("stock-details-section");
  if (!section) return;

  // Tab switching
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

  // Expose function to open stock details for a symbol
  window.openStockDetails = function(symbol) {
    symbol = (symbol || "").trim().toUpperCase();
    if (!symbol) return;
    section.hidden = false;
    el("sd-symbol").textContent = symbol;
    el("sd-name").textContent = "Loading company profile…";

    // Trigger profile render from live.js
    if (window.__nepseOpenSymbol) window.__nepseOpenSymbol(symbol);

    // Populate overview tab from existing components
    const profile = el("company-profile");
    const profileContent = el("sd-profile-content");
    if (profile && profileContent) {
      profileContent.innerHTML = profile.innerHTML;
    }

    // Quote strip
    const quoteStrip = el("live-quote-strip");
    const quoteContent = el("sd-quote-content");
    if (quoteStrip && quoteContent) {
      quoteContent.innerHTML = quoteStrip.innerHTML;
    }

    // Scanner results
    const scanDetail = el("scan-detail");
    const scannerContent = el("sd-scanner-content");
    if (scanDetail && scannerContent) {
      scannerContent.innerHTML = scanDetail.innerHTML;
    }

    // Financials
    const finResults = el("financial-results");
    const finContent = el("sd-financials-content");
    if (finResults && finContent) {
      finContent.innerHTML = finResults.innerHTML;
    }

    // Broker
    const brokerResults = el("broker-results");
    const brokerContent = el("sd-broker-content");
    if (brokerResults && brokerContent) {
      brokerContent.innerHTML = brokerResults.innerHTML;
    }

    // Floorsheet
    const fsResults = el("live-fs-results");
    const fsContent = el("sd-floorsheet-content");
    if (fsResults && fsContent) {
      fsContent.innerHTML = fsResults.innerHTML;
    }

    // Stats from live quote
    el("sd-stats-content").innerHTML = el("cp-quote")?.innerHTML || "Loading…";

    // Horizons from profile
    el("sd-horizons-content").innerHTML = el("cp-horizons")?.innerHTML || "Loading…";

    // Scroll to stock details
    section.scrollIntoView({ behavior: "smooth", block: "start" });
  };

  // Hook into phase1-shell to use stock details
  const oldOpen = window.__nepseOpenSymbol;
  window.__nepseOpenSymbol = function(symbol) {
    if (oldOpen) oldOpen(symbol);
    window.openStockDetails(symbol);
  };
})();
