// 網頁上的錯誤回報：POST /api/err，網頁出錯時自動送一筆（一個頁面最多 5 筆）。
// 存進 KV（OPS），同一天同一種錯誤只留一筆、記次數，14 天後自動清掉；
// ops/worker.js 每天晚上整理成一則 GitHub issue。KV 還沒綁上時只寫進 log。
export async function onRequestPost({ request, env }) {
  let j;
  try { j = await request.json(); } catch (e) { return new Response(null, { status: 204 }); }
  const cut = (s, n) => String(s || "").slice(0, n);
  const e = {
    m: cut(j.m, 300), s: cut(j.s, 160).replace(/^https?:\/\/[^/]+/, ""), l: +j.l || 0, c: +j.c || 0,
    st: cut(j.st, 600), v: cut(j.v, 16), p: cut(j.p, 60),
    ua: cut(request.headers.get("user-agent"), 160),
  };
  if (!e.m) return new Response(null, { status: 204 });
  if (!env.OPS) { console.log("err", JSON.stringify(e)); return new Response(null, { status: 204 }); }
  const day = new Date(Date.now() + 8 * 3600e3).toISOString().slice(0, 10);
  const h = [...new Uint8Array(await crypto.subtle.digest("SHA-1", new TextEncoder().encode(e.m + "|" + e.s + "|" + e.l)))]
    .slice(0, 6).map(b => b.toString(16).padStart(2, "0")).join("");
  const key = `err:${day}:${h}`;
  const old = await env.OPS.get(key, "json");
  e.n = (old?.n || 0) + 1;
  // 同一種錯誤記到 20 次就不再寫（KV 每天寫入有上限）
  if (!old || old.n < 20) await env.OPS.put(key, JSON.stringify(e), { expirationTtl: 14 * 86400 });
  return new Response(null, { status: 204 });
}
