/**
 * Oxi Demo App Service Worker
 * Network-first strategy with static shell fallback.
 * Bypasses non-GET requests, SSE streams, and dynamic API endpoints.
 */
const CACHE_NAME = "oxi-demo-v3";
const PRECACHE_URLS = [
    "/",
    "/offline.html",
    "/manifest.json",
    "/css/index.css",
    "/js/index.js",
    "/js/oxi-password.js",
    "/img/oxi_logo.png",
    "/img/oxi_icon_192.png",
    "/img/oxi_icon_512.png",
    "/img/oxi_icon_520.png",
];

self.addEventListener("install", (event) => {
    event.waitUntil(
        caches
            .open(CACHE_NAME)
            .then((cache) => cache.addAll(PRECACHE_URLS))
            .then(() => self.skipWaiting())
    );
});

self.addEventListener("activate", (event) => {
    event.waitUntil(
        caches
            .keys()
            .then((keys) =>
                Promise.all(keys.filter((k) => k !== CACHE_NAME).map((k) => caches.delete(k)))
            )
            .then(() => self.clients.claim())
    );
});

self.addEventListener("fetch", (event) => {
    const req = event.request;
    if (req.method !== "GET") return;

    const url = new URL(req.url);
    if (url.origin !== self.location.origin) return;

    // Never intercept SSE streams, WebSocket upgrades, or dynamic APIs
    if (
        url.pathname.startsWith("/ssetime") ||
        url.pathname.startsWith("/ws") ||
        url.pathname.includes("/api/") ||
        req.headers.get("accept") === "text/event-stream"
    ) {
        return;
    }

    event.respondWith(
        fetch(req)
            .then((resp) => {
                if (resp && resp.status === 200 && resp.type === "basic") {
                    const copy = resp.clone();
                    caches.open(CACHE_NAME).then((cache) => cache.put(req, copy));
                }
                return resp;
            })
            .catch(() =>
                caches.match(req).then((cached) => {
                    if (cached) return cached;
                    if (req.mode === "navigate" || (req.headers.get("accept") || "").includes("text/html")) {
                        return caches.match("/offline.html");
                    }
                    return cached;
                })
            )
    );
});
