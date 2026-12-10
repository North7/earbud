/* Earbud 的 service worker：
   1. 離線：頁面、圖示、字型、看過的集數資料都留一份；沒網路時用留下來的，有網路時先拿新的。
      下載的音檔不在這裡處理：頁面自己放在 "earbud-audio" 這個快取，播的時候直接讀。
   2. 每天的提醒：收到推播就跳通知，點了打開那一集。 */
const SHELL = "earbud-shell-v1", DATA = "earbud-data-v1", STATIC = "earbud-static-v1";
// 只清自己這三種舊版本；"earbud-audio"（下載的音檔）和跟讀模型的快取都不動
const CORE = ["./", "manifest.webmanifest", "icon.svg", "icon-192.png", "icon-512.png"];

self.addEventListener("install", ev => {
  ev.waitUntil(caches.open(SHELL).then(c => c.addAll(CORE)).catch(() => {}).then(() => self.skipWaiting()));
});
self.addEventListener("activate", ev => {
  ev.waitUntil(caches.keys()
    .then(ks => Promise.all(ks.filter(k => /^earbud-(shell|data|static)-v\d+$/.test(k) && ![SHELL, DATA, STATIC].includes(k)).map(k => caches.delete(k))))
    .then(() => self.clients.claim()));
});

// 先上網拿新的（太久沒回就先用留下來的），拿到了順便存一份
async function netFirst(req, cacheName, key = req, wait = 4000) {
  const c = await caches.open(cacheName);
  const net = fetch(req).then(r => { if (r.ok) c.put(key, r.clone()); return r; });
  const old = await c.match(key);
  if (!old) return net;
  return Promise.race([net.catch(() => old), new Promise(res => setTimeout(() => res(old), wait))]);
}
// 先用留下來的，背景再更新
async function cacheFirst(req, cacheName) {
  const c = await caches.open(cacheName);
  const old = await c.match(req);
  const net = fetch(req).then(r => { if (r.ok || r.type === "opaque") c.put(req, r.clone()); return r; }).catch(() => old);
  return old || net;
}

self.addEventListener("fetch", ev => {
  const req = ev.request;
  if (req.method !== "GET") return;
  const u = new URL(req.url);
  if (u.origin === location.origin) {
    const p = u.pathname;
    if (req.mode === "navigate") {
      // 首頁（App 本體）存一份；每集的靜態頁是給搜尋引擎的，沒網路時也接回 App
      ev.respondWith(p === "/" || p === "/index.html" ? netFirst(req, SHELL, "./").catch(() => caches.match("./")) : fetch(req).catch(() => caches.match("./")));
      return;
    }
    if (p.startsWith("/api/") || p === "/version.json" || /\/(search\.json|vec\.(bin|json)|rel\.json)$/.test(p)) return;
    if (p.startsWith("/data/")) { ev.respondWith(netFirst(req, DATA, req, 3000)); return; }
    if (/\.(png|svg|webmanifest)$/.test(p) && !p.startsWith("/og/") && !p.startsWith("/splash/")) { ev.respondWith(cacheFirst(req, STATIC)); return; }
    return;
  }
  if (u.hostname === "fonts.googleapis.com" || u.hostname === "fonts.gstatic.com") ev.respondWith(cacheFirst(req, STATIC));
});

/* ---------- 每天的提醒 ---------- */
self.addEventListener("push", ev => {
  let j = {};
  try { j = ev.data ? ev.data.json() : {}; } catch (e) { j = {body: ev.data?.text()}; }
  ev.waitUntil(self.registration.showNotification(j.title || "Earbud 小耳朵", {
    body: j.body || "今天的英文新聞到了",
    icon: "icon-192.png",
    badge: "icon-192.png",
    tag: j.tag || "earbud-daily",
    data: {url: j.url || "./"},
  }));
});
self.addEventListener("notificationclick", ev => {
  ev.notification.close();
  const url = new URL(ev.notification.data?.url || "./", self.registration.scope).href;
  ev.waitUntil((async () => {
    const all = await self.clients.matchAll({type: "window", includeUncontrolled: true});
    for (const c of all) {
      if (new URL(c.url).origin === location.origin) { await c.focus(); c.postMessage({open: url}); return; }
    }
    await self.clients.openWindow(url);
  })());
});
