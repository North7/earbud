// 語意搜尋：/api/search?q=森林大火
// 用 Workers AI 的 bge-m3 把搜尋字轉成向量，和每集的向量（tools/embed.py 用同一個模型算好，
// 放在 /data/vec.bin）比意思遠近，回傳最接近的幾集。同一個字的結果快取一天。
let VEC = null; // {d: [...日期], k: Float32Array, q: Int8Array, dim}

async function loadVec(env, url) {
  const [m, b] = await Promise.all([
    env.ASSETS.fetch(new URL("/data/vec.json", url)).then(r => r.json()),
    env.ASSETS.fetch(new URL("/data/vec.bin", url)).then(r => r.arrayBuffer()),
  ]);
  return { d: m.d, k: Float32Array.from(m.k), q: new Int8Array(b), dim: m.dim, h: m.h.join("").slice(0, 40) };
}

const json = (obj, extra = {}) => new Response(JSON.stringify(obj), {
  headers: { "content-type": "application/json; charset=utf-8", "access-control-allow-origin": "*", ...extra },
});

export async function onRequestGet({ request, env, waitUntil }) {
  const url = new URL(request.url);
  const q = (url.searchParams.get("q") || "").trim().slice(0, 80);
  if (!q) return json({ q, r: [] });
  if (!env.AI) return json({ error: "AI binding missing" }, { status: "503" });

  const cache = caches.default;
  const key = new Request(`${url.origin}/api/search?q=${encodeURIComponent(q.toLowerCase())}`);
  const hit = await cache.match(key);
  if (hit) return hit;

  if (!VEC) VEC = await loadVec(env, url);
  const out = await env.AI.run("@cf/baai/bge-m3", { text: [q] });
  const v = out.data[0];
  let n = 0; for (const x of v) n += x * x; n = Math.sqrt(n) || 1;
  const { d, k, q: Q, dim } = VEC;
  const scores = new Array(d.length);
  for (let i = 0; i < d.length; i++) {
    let s = 0; const o = i * dim;
    for (let j = 0; j < dim; j++) s += v[j] * Q[o + j];
    scores[i] = [d[i], +(s * k[i] / n).toFixed(4)];
  }
  scores.sort((a, b) => b[1] - a[1]);
  const res = json({ q, r: scores.slice(0, 30) }, { "cache-control": "public, max-age=86400" });
  waitUntil(cache.put(key, res.clone()));
  return res;
}
