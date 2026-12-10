// 下載整集音檔給「離線收聽」：/api/audio?show=nfk&d=2026-12-10
// 音檔在 anchor.fm／CloudFront，沒有 CORS，網頁讀不到內容也存不起來；這裡照那一集的 JSON 找到網址轉一手。
// 只認得自己網站上有的集數，不能拿來轉任意網址。
export async function onRequestGet({ request, env }) {
  const url = new URL(request.url);
  const show = url.searchParams.get("show") || "";
  const d = url.searchParams.get("d") || "";
  if (!/^[a-z0-9-]{1,24}$/.test(show) || !/^\d{4}-\d\d-\d\d$/.test(d)) return new Response("bad request", { status: 400 });

  const idx = await env.ASSETS.fetch(new URL(`/data/${show}/index.json`, url));
  if (!idx.ok) return new Response("no show", { status: 404 });
  const ep = ((await idx.json()).episodes || []).find(e => e.d === d);
  if (!ep?.a) return new Response("no episode", { status: 404 });

  const r = await fetch(ep.a, { redirect: "follow", cf: { cacheTtl: 86400, cacheEverything: true } });
  if (!r.ok) return new Response("upstream " + r.status, { status: 502 });
  const h = new Headers({ "content-type": "audio/mpeg", "cache-control": "public, max-age=86400" });
  const len = r.headers.get("content-length"); if (len) h.set("content-length", len);
  return new Response(r.body, { headers: h });
}
