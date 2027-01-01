/**
 * vCraft Bát Tràng lightweight Service Worker.
 *
 * Strategy:
 * - Precache core shell assets and `/offline` fallback page.
 * - Network-First with Cache Fallback for `/lo-gom/{batch_code}`, public `/media/*`,
 *   public inline `/api/batches/{batch_code}/qr` PNGs, and `/static/*`.
 * - Strictly bypass non-GET requests, private portals, auth routes, news covers,
 *   and all other `/api/*` endpoints so private data never enters Cache Storage.
 */

const STATIC_CACHE = "vcraft-static-v1";
const QR_PAGES_CACHE = "vcraft-qr-pages-v1";
const MEDIA_CACHE = "vcraft-media-v1";
const ACTIVE_CACHES = [STATIC_CACHE, QR_PAGES_CACHE, MEDIA_CACHE];

const OFFLINE_URL = "/offline";
const PRECACHE_URLS = [
  OFFLINE_URL,
  "/static/css/app.css",
  "/static/js/theme.js",
  "/static/js/layout.js",
  "/static/js/api.js",
  "/static/js/search_autocomplete.js",
  "/static/js/workshop_gallery.js",
  "/static/js/pwa_offline.js",
  "/static/img/favicon.svg",
  "/static/img/icon-192.png",
  "/static/img/icon-512.png",
];

const PRIVATE_PREFIXES = [
  "/sw.js",
  "/manifest.webmanifest",
  "/lang",
  "/dang-nhap",
  "/dang-ky",
  "/dang-xuat",
  "/nghe-nhan",
  "/quan-tri",
  "/yeu-cau-bao-gia",
  "/media/news/",
];

const BATCH_TRACE_RE = /^\/lo-gom\/[A-Za-z0-9_-]+\/?$/;
const PUBLIC_BATCH_QR_RE = /^\/api\/batches\/[A-Za-z0-9_-]+\/qr$/;

function isPrivatePath(pathname) {
  return PRIVATE_PREFIXES.some((prefix) => {
    if (prefix.endsWith("/")) {
      return pathname.startsWith(prefix);
    }
    return pathname === prefix || pathname.startsWith(`${prefix}/`);
  });
}

function isPublicBatchQrRequest(url) {
  return PUBLIC_BATCH_QR_RE.test(url.pathname) && url.searchParams.get("download") !== "1";
}

function isCacheableResponse(response) {
  if (!response || !response.ok || response.type !== "basic") {
    return false;
  }
  const cacheControl = (response.headers.get("Cache-Control") || "").toLowerCase();
  return !cacheControl.includes("no-store") && !cacheControl.includes("private");
}

function normalizeBatchCacheKey(url) {
  const cleanPath = url.pathname.replace(/\/+$/, "");
  return `${url.origin}${cleanPath}`;
}

async function networkFirst(request, cacheName, { cacheKey = request, fallbackUrl = null, ignoreSearch = false } = {}) {
  const cache = await caches.open(cacheName);
  try {
    const response = await fetch(request);
    if (isCacheableResponse(response)) {
      await cache.put(cacheKey, response.clone());
    }
    return response;
  } catch {
    const exact = await cache.match(cacheKey);
    if (exact) {
      return exact;
    }
    if (ignoreSearch) {
      const loose = await cache.match(request, { ignoreSearch: true });
      if (loose) {
        return loose;
      }
    }
    if (fallbackUrl) {
      const staticCache = await caches.open(STATIC_CACHE);
      const fallback = await staticCache.match(fallbackUrl);
      if (fallback) {
        return fallback;
      }
    }
    return Response.error();
  }
}

self.addEventListener("install", (event) => {
  event.waitUntil(
    (async () => {
      const cache = await caches.open(STATIC_CACHE);
      await cache.addAll(PRECACHE_URLS);
      await self.skipWaiting();
    })(),
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    (async () => {
      const keys = await caches.keys();
      await Promise.all(
        keys.filter((key) => !ACTIVE_CACHES.includes(key)).map((key) => caches.delete(key)),
      );
      await self.clients.claim();
    })(),
  );
});

self.addEventListener("fetch", (event) => {
  const { request } = event;
  if (request.method !== "GET") {
    return;
  }

  const url = new URL(request.url);
  if (url.origin !== self.location.origin) {
    return;
  }

  const { pathname } = url;
  if (isPrivatePath(pathname)) {
    return;
  }

  if (pathname.startsWith("/api/") && !isPublicBatchQrRequest(url)) {
    return;
  }

  if (BATCH_TRACE_RE.test(pathname)) {
    // The save button handles its own cache write and must never save the fallback page.
    if (request.headers.get("X-Vcraft-Offline") === "1") return;
    event.respondWith(
      networkFirst(request, QR_PAGES_CACHE, {
        cacheKey: normalizeBatchCacheKey(url),
        fallbackUrl: OFFLINE_URL,
      }),
    );
    return;
  }

  if (pathname.startsWith("/media/") || isPublicBatchQrRequest(url)) {
    event.respondWith(networkFirst(request, MEDIA_CACHE));
    return;
  }

  if (pathname.startsWith("/static/")) {
    event.respondWith(
      networkFirst(request, STATIC_CACHE, {
        ignoreSearch: true,
      }),
    );
    return;
  }

  if (pathname === OFFLINE_URL) {
    event.respondWith(
      networkFirst(request, STATIC_CACHE, {
        cacheKey: OFFLINE_URL,
        fallbackUrl: OFFLINE_URL,
      }),
    );
    return;
  }

  if (request.mode === "navigate") {
    event.respondWith(
      (async () => {
        try {
          return await fetch(request);
        } catch {
          const staticCache = await caches.open(STATIC_CACHE);
          const fallback = await staticCache.match(OFFLINE_URL);
          return fallback || Response.error();
        }
      })(),
    );
  }
});
