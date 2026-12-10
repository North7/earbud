// 每天的提醒：網頁訂閱推播後把訂閱資料送來這裡存（KV：OPS），ops/worker.js 每天照時間發。
// POST   {sub, show, h}  訂閱或更新（換節目、換時間）
// DELETE {endpoint}      取消
// 存的只有推播服務給的網址和加密金鑰，沒有任何個人資料。
const keyOf = async ep => "sub:" + [...new Uint8Array(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(ep)))]
  .slice(0, 16).map(b => b.toString(16).padStart(2, "0")).join("");
const ok = /^https:\/\/[a-z0-9.-]+(:\d+)?\//i;

export async function onRequestPost({ request, env }) {
  if (!env.OPS) return new Response("not ready", { status: 503 });
  let j;
  try { j = await request.json(); } catch (e) { return new Response("bad request", { status: 400 }); }
  const s = j.sub || {};
  if (!ok.test(s.endpoint || "") || s.endpoint.length > 800 || !s.keys?.p256dh || !s.keys?.auth) return new Response("bad request", { status: 400 });
  const show = /^[a-z0-9-]{1,24}$/.test(j.show) ? j.show : "nfk";
  const h = [7, 18].includes(+j.h) ? +j.h : 7;
  const meta = { e: s.endpoint, p: s.keys.p256dh, a: s.keys.auth, show, h };
  await env.OPS.put(await keyOf(s.endpoint), "1", { metadata: meta });
  return new Response(null, { status: 204 });
}

export async function onRequestDelete({ request, env }) {
  if (!env.OPS) return new Response(null, { status: 204 });
  let j;
  try { j = await request.json(); } catch (e) { return new Response("bad request", { status: 400 }); }
  if (j.endpoint) await env.OPS.delete(await keyOf(j.endpoint));
  return new Response(null, { status: 204 });
}

// 網頁先問一下後台準備好了沒（KV 綁上了才顯示「提醒我」）
export async function onRequestGet({ env }) {
  return Response.json({ ready: !!env.OPS }, { headers: { "cache-control": "no-store" } });
}
