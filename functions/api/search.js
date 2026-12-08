// 語意搜尋：/api/search?show=nfk&q=森林大火
// 用 Workers AI 的 bge-m3 把搜尋字轉成向量，和每集的向量（tools/embed.py 用同一個模型算好，
// 放在 /data/<節目>/vec.bin）比意思遠近，回傳最接近的幾集。同一個字的結果快取一天。
const VEC = {}; // 節目 → {d: [...日期], k: Float32Array, q: Int8Array, dim}

async function loadVec(env, url, show) {
  const get = async p => { const r = await env.ASSETS.fetch(new URL(p, url)); if (!r.ok) throw new Error("no vec"); return r; };
  const [m, b] = await Promise.all([
    get(`/data/${show}/vec.json`).then(r => r.json()),
    get(`/data/${show}/vec.bin`).then(r => r.arrayBuffer()),
  ]);
  // 扣分：每集「平常跟什麼都像」比中位數高多少，扣一半（tools/embed.py 的 hubness）
  const r = m.r || [], med = r.length ? [...r].sort((a, c) => a - c)[r.length >> 1] : 0;
  const hub = Float32Array.from(m.d, (_, i) => r.length ? (r[i] - med) * 0.5 : 0);
  return { d: m.d, k: Float32Array.from(m.k), q: new Int8Array(b), dim: m.dim, hub, v: m.h.length + ":" + m.h[0] };
}

const json = (obj, extra = {}, status = 200) => new Response(JSON.stringify(obj), {
  status,
  headers: { "content-type": "application/json; charset=utf-8", "access-control-allow-origin": "*", ...extra },
});

export async function onRequestGet({ request, env, waitUntil }) {
  const url = new URL(request.url);
  const q = (url.searchParams.get("q") || "").trim().slice(0, 80);
  const show = url.searchParams.get("show") || "nfk";
  if (!/^[a-z0-9-]{1,24}$/.test(show)) return json({ error: "bad show" }, {}, 400);
  if (!q) return json({ q, r: [] });
  if (!env.AI) return json({ error: "AI binding missing" }, {}, 503);

  const cache = caches.default;
  if (!VEC[show]) {
    try { VEC[show] = await loadVec(env, url, show); } catch { return json({ error: "unknown show" }, {}, 404); }
  }
  // 快取鍵帶上向量檔的版本：每天多了新集數，舊的快取自然不用
  const key = new Request(`${url.origin}/api/search?show=${show}&t=3&v=${encodeURIComponent(VEC[show].v)}&q=${encodeURIComponent(q.toLowerCase())}`);
  const hit = await cache.match(key);
  if (hit) return hit;

  // 包成一句話再算：一兩個字的查詢（「熊」「恐龍」）單獨算向量不穩，包起來準很多（tools/dev_server.py 用同一句）
  const out = await env.AI.run("@cf/baai/bge-m3", { text: [asQuery(q)] });
  const v = out.data[0];
  let n = 0; for (const x of v) n += x * x; n = Math.sqrt(n) || 1;
  const { d, k, q: Q, dim, hub } = VEC[show];
  const scores = new Array(d.length);
  for (let i = 0; i < d.length; i++) {
    let s = 0; const o = i * dim;
    for (let j = 0; j < dim; j++) s += v[j] * Q[o + j];
    scores[i] = [d[i], +(s * k[i] / n - hub[i]).toFixed(4)];
  }
  scores.sort((a, b) => b[1] - a[1]);
  const res = json({ q, r: scores.slice(0, 30) }, { "cache-control": "public, max-age=600, s-maxage=86400" });
  waitUntil(cache.put(key, res.clone()));
  return res;
}

function asQuery(q) {
  return /[\u3400-\u9fff]/.test(q) ? `關於${q}的新聞` : `news about ${q}`;
}
