"use strict";
(() => {
  const button = document.getElementById("finance-news-refresh");
  const status = document.getElementById("finance-news-status");
  const host = document.getElementById("finance-news-items");
  if (!button || !status || !host) return;

  const endpoint = "https://kchakhabar.com/api/v1/today/finance.json?limit=24";
  const creditUrl = "https://kchakhabar.com/";
  const minimumIntervalMs = 60_000;
  const lastRequestKey = "nepse.finance-news.last-request.v1";
  let lastRequestAt = 0;
  let activeController = null;

  function lastRequest() {
    let stored = 0;
    try {
      stored = Number(window.localStorage.getItem(lastRequestKey)) || 0;
    } catch (_error) {
      // Storage can be disabled; the in-memory guard still applies.
    }
    return Math.max(lastRequestAt, stored);
  }

  function rememberRequest(timestamp) {
    lastRequestAt = timestamp;
    try {
      // Store only a request timestamp, never provider headlines or summaries.
      window.localStorage.setItem(lastRequestKey, String(timestamp));
    } catch (_error) {
      // Storage can be disabled; keep the in-memory guard.
    }
  }

  function safeTimestamp(value, required = false) {
    if (value === null && !required) return null;
    if (typeof value !== "string" || !value.trim()) return null;
    const timestamp = Date.parse(value);
    return Number.isFinite(timestamp) ? timestamp : null;
  }

  function canonicalStoryUrl(value) {
    if (typeof value !== "string") return null;
    try {
      const parsed = new URL(value);
      if (parsed.protocol !== "https:" || parsed.hostname !== "kchakhabar.com" ||
          parsed.username || parsed.password || parsed.port ||
          !parsed.pathname.startsWith("/story/")) return null;
      return value;
    } catch (_error) {
      return null;
    }
  }

  function normalizePayload(payload) {
    if (!payload || typeof payload !== "object" || payload.channel !== "finance" ||
        !Number.isFinite(safeTimestamp(payload.generated_at, true)) ||
        !Array.isArray(payload.stories) || payload.stories.length > 24 ||
        payload.story_count !== payload.stories.length) {
      throw new Error("The finance feed response did not match the documented v1 contract.");
    }

    const stories = [];
    let omitted = 0;
    for (const story of payload.stories) {
      const url = canonicalStoryUrl(story?.url);
      const firstReported = story?.first_reported === null
        ? null : safeTimestamp(story?.first_reported, true);
      const updatedAt = safeTimestamp(story?.updated_at, true);
      const valid = story && typeof story.id === "string" && story.id.trim() &&
        typeof story.topic_en === "string" && story.topic_en.trim() &&
        (story.summary_en === null || typeof story.summary_en === "string") &&
        Number.isInteger(story.source_count) && story.source_count >= 0 &&
        updatedAt !== null &&
        (story.first_reported === null || firstReported !== null) && url;
      if (!valid) {
        omitted += 1;
        continue;
      }
      stories.push({
        id: story.id,
        title: story.topic_en.trim(),
        summary: (story.summary_en || "").trim(),
        url,
        sourceCount: story.source_count,
        firstReported,
        updatedAt
      });
    }
    return {
      generatedAt: safeTimestamp(payload.generated_at, true),
      stories,
      omitted
    };
  }

  function addText(parent, tag, className, value) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    node.textContent = value;
    parent.append(node);
    return node;
  }

  function dateLabel(timestamp) {
    if (!timestamp) return "Date not supplied";
    return new Intl.DateTimeFormat(undefined, {
      dateStyle: "medium",
      timeStyle: "short"
    }).format(new Date(timestamp));
  }

  function render(feed) {
    host.replaceChildren();
    if (!feed.stories.length) {
      addText(host, "p", "news-empty", "No finance-channel stories are available in this response.");
      return;
    }
    for (const story of feed.stories) {
      const article = document.createElement("article");
      article.className = "news-card";
      addText(article, "div", "news-meta",
        "K cha khabar · Finance channel · " + story.sourceCount +
        (story.sourceCount === 1 ? " original article" : " original articles"));
      const heading = document.createElement("h3");
      const link = document.createElement("a");
      link.className = "news-headline";
      link.textContent = story.title;
      link.href = story.url;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      heading.append(link);
      article.append(heading);
      if (story.summary) addText(article, "p", "news-summary", story.summary);
      addText(article, "p", "news-timing",
        "First reported: " + dateLabel(story.firstReported) +
        " · Cluster updated: " + dateLabel(story.updatedAt));
      host.append(article);
    }
  }

  async function loadFinanceNews() {
    const now = Date.now();
    const previous = lastRequest();
    const remaining = minimumIntervalMs - (now - previous);
    if (previous && remaining > 0) {
      status.textContent = "Refresh is rate-limited. Try again in " +
        Math.ceil(remaining / 1000) + " seconds (one request per minute).";
      return;
    }
    if (activeController) activeController.abort();
    const controller = new AbortController();
    activeController = controller;
    rememberRequest(now);
    button.disabled = true;
    button.setAttribute("aria-busy", "true");
    status.textContent = "Loading the read-only finance news channel from K cha khabar…";
    host.replaceChildren();

    const timeout = setTimeout(() => controller.abort(), 15_000);
    try {
      const response = await fetch(endpoint, {
        method: "GET",
        mode: "cors",
        credentials: "omit",
        cache: "default",
        redirect: "error",
        signal: controller.signal,
        headers: { "Accept": "application/json" }
      });
      if (!response.ok) throw new Error("Finance news service returned HTTP " + response.status + ".");
      const feed = normalizePayload(await response.json());
      render(feed);
      status.textContent = feed.stories.length + " finance stories · feed generated " +
        dateLabel(feed.generatedAt) + " · attribution: via K cha khabar." +
        (feed.omitted ? " " + feed.omitted + " malformed item(s) were withheld." : "");
    } catch (error) {
      if (error.name === "AbortError") {
        status.textContent = "Finance news request timed out or was cancelled. Try again after the rate limit.";
      } else {
        status.textContent = "Finance news unavailable — " + error.message;
      }
      host.replaceChildren();
      addText(host, "p", "news-empty", "No finance stories are displayed because the feed could not be validated.");
    } finally {
      clearTimeout(timeout);
      if (activeController === controller) activeController = null;
      button.disabled = false;
      button.setAttribute("aria-busy", "false");
    }
  }

  button.addEventListener("click", loadFinanceNews);
  const credit = document.getElementById("finance-news-credit");
  if (credit) {
    credit.href = creditUrl;
    credit.target = "_blank";
    credit.rel = "noopener noreferrer";
  }
})();
