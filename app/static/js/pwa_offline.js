/**
 * Lightweight offline UX controller for QR provenance pages (`/lo-gom/{batch_code}`)
 * and the bilingual fallback page (`/offline`).
 *
 * Security: stores only public batch metadata (code, title, workshop, canonical path)
 * in localStorage and builds all DOM nodes via textContent / createElement.
 */

const QR_PAGES_CACHE = "vcraft-qr-pages-v1";
const RECENT_BATCHES_KEY = "vcraft-recent-batches";
const MAX_RECENT_BATCHES = 8;
const BATCH_PATH_RE = /^\/lo-gom\/([A-Za-z0-9_-]+)\/?$/;

function readRecentBatches() {
  try {
    const raw = localStorage.getItem(RECENT_BATCHES_KEY);
    if (!raw) {
      return [];
    }
    const parsed = JSON.parse(raw);
    if (!Array.isArray(parsed)) {
      return [];
    }
    return parsed.filter(
      (item) =>
        item &&
        typeof item === "object" &&
        typeof item.code === "string" &&
        typeof item.url === "string" &&
        BATCH_PATH_RE.test(item.url),
    );
  } catch {
    return [];
  }
}

function saveRecentBatch({ code, title, workshop, url }) {
  if (!code || !BATCH_PATH_RE.test(url)) {
    return;
  }
  const existing = readRecentBatches().filter((entry) => entry.code !== code);
  const next = [{ code, title, workshop, url }, ...existing].slice(0, MAX_RECENT_BATCHES);
  try {
    localStorage.setItem(RECENT_BATCHES_KEY, JSON.stringify(next));
  } catch {
    // Ignore storage quota or privacy-mode errors.
  }
}

function initSaveOffline(root, path) {
  const button = root.querySelector("[data-save-offline]");
  const error = root.querySelector("[data-save-error]");
  if (!button || !error || !("caches" in window) || !BATCH_PATH_RE.test(path)) return;
  button.hidden = false;
  button.addEventListener("click", async () => {
    button.disabled = true;
    error.hidden = true;
    try {
      const cache = await caches.open(QR_PAGES_CACHE);
      const response = await fetch(path, {
        headers: { "X-Vcraft-Offline": "1" },
        cache: "no-store",
        redirect: "error",
      });
      if (!response.ok || response.url !== new URL(path, location.origin).href ||
          /private|no-store/i.test(response.headers.get("Cache-Control") || "")) {
        throw new Error();
      }
      // Load below-the-fold photos and the QR through the worker's public media cache.
      // A missing optional photo should not prevent saving the batch log.
      const images = root.querySelectorAll("img[loading=lazy]");
      await Promise.allSettled(Array.from(images, image => {
        image.loading = "eager";
        return image.decode();
      }));
      await cache.put(path, response);
      button.textContent = button.dataset.saved;
      button.setAttribute("aria-pressed", "true");
    } catch {
      error.hidden = false;
    } finally {
      button.disabled = false;
    }
  });
}

function initBatchTraceOffline() {
  const root = document.querySelector("[data-batch-trace-root]");
  if (!(root instanceof HTMLElement)) {
    return;
  }

  const batchCode = (root.dataset.batchCode || "").trim();
  const batchTitle = (root.dataset.batchTitle || "").trim();
  const workshopName = (root.dataset.workshopName || "").trim();
  if (batchCode) {
    initSaveOffline(root, `/lo-gom/${encodeURIComponent(batchCode)}`);
    saveRecentBatch({
      code: batchCode,
      title: batchTitle,
      workshop: workshopName,
      url: `/lo-gom/${encodeURIComponent(batchCode)}`,
    });
  }

  const banner = root.querySelector("[data-offline-banner]");
  const reloadBtn = root.querySelector("[data-offline-reload]");
  if (reloadBtn instanceof HTMLButtonElement) {
    reloadBtn.addEventListener("click", () => {
      window.location.reload();
    });
  }

  if (!(banner instanceof HTMLElement)) {
    return;
  }

  const syncBanner = () => {
    banner.hidden = navigator.onLine !== false;
  };
  syncBanner();
  window.addEventListener("offline", syncBanner);
  window.addEventListener("online", syncBanner);
}

async function listCachedBatchEntries() {
  const recentList = readRecentBatches();
  const metaByCode = new Map(recentList.map((entry) => [entry.code, entry]));

  if (!("caches" in window)) {
    return recentList;
  }

  try {
    const cache = await caches.open(QR_PAGES_CACHE);
    const keys = await cache.keys();
    const cachedByCode = new Map();

    for (const req of keys) {
      const url = new URL(req.url);
      if (url.origin !== window.location.origin) {
        continue;
      }
      const match = BATCH_PATH_RE.exec(url.pathname);
      if (!match) {
        continue;
      }
      const code = decodeURIComponent(match[1]);
      if (cachedByCode.has(code)) {
        continue;
      }
      const meta = metaByCode.get(code);
      cachedByCode.set(code, {
        code,
        title: meta && typeof meta.title === "string" ? meta.title : "",
        workshop: meta && typeof meta.workshop === "string" ? meta.workshop : "",
        url: `/lo-gom/${encodeURIComponent(code)}`,
      });
    }

    // Preserve most-recently-visited ordering first, then append any remaining cached entries.
    const ordered = [];
    for (const recent of recentList) {
      const entry = cachedByCode.get(recent.code);
      if (entry) {
        ordered.push(entry);
        cachedByCode.delete(recent.code);
      }
    }
    for (const remaining of cachedByCode.values()) {
      ordered.push(remaining);
    }
    return ordered.slice(0, MAX_RECENT_BATCHES);
  } catch {
    return recentList;
  }
}

async function initOfflineFallbackPage() {
  const page = document.querySelector("[data-offline-page]");
  if (!(page instanceof HTMLElement)) {
    return;
  }

  const retryBtn = page.querySelector("[data-offline-retry]");
  if (retryBtn instanceof HTMLButtonElement) {
    retryBtn.addEventListener("click", () => {
      window.location.reload();
    });
  }

  const listEl = page.querySelector("[data-cached-batches-list]");
  const emptyEl = page.querySelector("[data-cached-batches-empty]");
  if (!(listEl instanceof HTMLElement) || !(emptyEl instanceof HTMLElement)) {
    return;
  }

  const fallbackTitleTpl = page.dataset.fallbackTitle || "__CODE__";
  const openAriaTpl = page.dataset.openAria || "__CODE__";
  const entries = await listCachedBatchEntries();

  if (entries.length === 0) {
    listEl.hidden = true;
    emptyEl.hidden = false;
    return;
  }

  listEl.replaceChildren();
  for (const entry of entries) {
    const li = document.createElement("li");
    const link = document.createElement("a");
    link.href = entry.url;
    link.setAttribute("aria-label", openAriaTpl.replaceAll("__CODE__", entry.code));
    link.className =
      "flex items-center justify-between gap-3 px-4 py-3 transition-colors hover:bg-cream-deep/80 focus-visible:outline-2 focus-visible:outline-offset-[-2px] focus-visible:outline-cobalt";

    const info = document.createElement("div");
    info.className = "min-w-0 flex-1";

    const title = document.createElement("p");
    title.className = "truncate font-display text-sm font-bold text-cobalt sm:text-base";
    title.textContent = entry.title || fallbackTitleTpl.replaceAll("__CODE__", entry.code);
    info.appendChild(title);

    if (entry.workshop) {
      const workshop = document.createElement("p");
      workshop.className = "truncate text-xs text-ink-muted";
      workshop.textContent = entry.workshop;
      info.appendChild(workshop);
    }

    const badge = document.createElement("span");
    badge.className =
      "shrink-0 rounded-full bg-cobalt-soft px-2.5 py-0.5 font-mono text-xs font-semibold text-cobalt";
    badge.textContent = entry.code;

    link.appendChild(info);
    link.appendChild(badge);
    li.appendChild(link);
    listEl.appendChild(li);
  }

  listEl.hidden = false;
  emptyEl.hidden = true;
}

initBatchTraceOffline();
void initOfflineFallbackPage();
