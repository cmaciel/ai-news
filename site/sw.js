// Shell: stale-while-revalidate. feed.json: network-first with the last copy as offline fallback.
const CACHE = "ai-news-v2";
const SHELL = ["./", "index.html", "app.js", "lib.js", "style.css", "manifest.webmanifest",
  "icons/icon-192.png", "icons/icon-512.png"];

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(CACHE).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (e) => {
  e.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim()),
  );
});

// Cache a copy of a good response; a failing cache write never breaks the page.
function remember(req, res) {
  if (!res.ok) return Promise.resolve(res);
  const copy = res.clone();
  return caches.open(CACHE).then((c) => c.put(req, copy)).catch(() => {}).then(() => res);
}

self.addEventListener("fetch", (e) => {
  const req = e.request;
  if (req.method !== "GET" || new URL(req.url).origin !== location.origin) return;
  if (new URL(req.url).pathname.endsWith("/feed.json")) {
    const fresh = fetch(req)
      .then((res) => remember(req, res))
      .catch(() => caches.match(req).then((hit) => hit ?? Response.error()));
    e.waitUntil(fresh);
    e.respondWith(fresh);
    return;
  }
  e.respondWith(
    caches.match(req).then((hit) => {
      const refresh = fetch(req)
        .then((res) => remember(req, res))
        .catch(() => hit ?? Response.error()); // offline: never an unhandled rejection
      if (hit) {
        e.waitUntil(refresh);
        return hit;
      }
      return refresh;
    }),
  );
});
