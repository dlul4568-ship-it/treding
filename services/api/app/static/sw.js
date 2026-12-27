/* Lets the app be installed and open quickly. Prices and account data (/api/) are never stored. */
const SHELL = "shell-14";
const FILES = ["/", "/static/app.css", "/static/app.js", "/static/core.js", "/static/chart.js", "/static/pages.js", "/static/learn.js", "/static/tester.js", "/static/brandt.js", "/static/vendor/lightweight-charts.mjs", "/static/vendor/anek-latin.woff2", "/static/vendor/anek-latin-rupee.woff2", "/static/manifest.webmanifest", "/static/ct-192.png"];
self.addEventListener("install", (e) => { self.skipWaiting(); e.waitUntil(caches.open(SHELL).then((c) => c.addAll(FILES))); });
self.addEventListener("activate", (e) => e.waitUntil(caches.keys().then((all) => Promise.all(all.filter((k) => k !== SHELL).map((k) => caches.delete(k)))).then(() => self.clients.claim())));
self.addEventListener("fetch", (e) => {
  const url = new URL(e.request.url);
  if (e.request.method !== "GET" || url.origin !== location.origin || url.pathname.startsWith("/api/")) return;
  e.respondWith(fetch(e.request).then((r) => { if (r.ok) { const copy = r.clone(); caches.open(SHELL).then((c) => c.put(e.request, copy)); } return r; }).catch(() => caches.match(e.request)));
});
self.addEventListener("notificationclick", (e) => {
  e.notification.close();
  e.waitUntil(self.clients.matchAll({ type: "window" }).then((w) => (w[0] ? w[0].focus().then((c) => c.navigate("/" + (e.notification.data || ""))) : self.clients.openWindow("/" + (e.notification.data || "")))));
});
