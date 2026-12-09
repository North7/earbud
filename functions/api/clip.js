// 跟讀用的原音片段：/api/clip?show=nfk&d=2026-12-08&t0=20.5&t1=23.2
// 節目的音檔放在別人的網站（anchor.fm／CloudFront），瀏覽器不讓網頁直接讀聲音資料（沒有 CORS），
// 這裡照那一集的 JSON 找到音檔網址，只抓這一句前後的那一小段（MP3 可以照位元組切），轉給網頁分析。
// 只認得自己網站上有的集數，不能拿來轉任意網址。片段不會變，快取一年。
const PAD = 0.35; // 前後多抓一點
// 切出來的開頭對齊到第一個完整的音框：Chrome 會自己跳過半個音框，iPhone Safari 會整段解碼失敗

export async function onRequestGet({ request, env, waitUntil }) {
  const url = new URL(request.url);
  const show = url.searchParams.get("show") || "";
  const d = url.searchParams.get("d") || "";
  const t0 = +url.searchParams.get("t0"), t1 = +url.searchParams.get("t1");
  if (!/^[a-z0-9-]{1,24}$/.test(show) || !/^\d{4}-\d\d-\d\d$/.test(d) || !(t0 >= 0) || !(t1 > t0) || t1 - t0 > 40) {
    return new Response("bad request", { status: 400 });
  }
  const cache = caches.default;
  const key = new Request(`${url.origin}/api/clip?show=${show}&d=${d}&t0=${t0.toFixed(2)}&t1=${t1.toFixed(2)}&v=3`);
  const hit = await cache.match(key);
  if (hit) return hit;

  const ep = await env.ASSETS.fetch(new URL(`/data/${show}/ep/${d}.json`, url));
  if (!ep.ok) return new Response("no episode", { status: 404 });
  const src = (await ep.json()).audio;
  if (!src) return new Response("no audio", { status: 404 });

  try {
    const m = await mp3Info(src);
    const a = Math.max(0, t0 - PAD), b = t1 + PAD;
    const [o0, o1] = [m.offset(a), m.offset(b)];
    const r = await fetch(m.url, { headers: { range: `bytes=${o0}-${Math.min(m.total - 1, o1)}` } });
    if (r.status !== 206 && r.status !== 200) throw new Error("range " + r.status);
    const raw = new Uint8Array(await r.arrayBuffer());
    const skip = firstFrame(raw);
    const body = raw.subarray(skip, lastFrameEnd(raw, skip));
    const res = new Response(body, {
      headers: {
        "content-type": "audio/mpeg",
        // 這段聲音的第一個樣本大約在原音檔的第幾秒（解碼時差不到一個音框，約 26ms）
        "x-clip-start": String(m.timeAt(o0 + skip)),
        "access-control-expose-headers": "x-clip-start",
        "cache-control": "public, max-age=31536000, immutable",
      },
    });
    waitUntil(cache.put(key, res.clone()));
    return res;
  } catch (e) {
    return new Response("clip failed: " + e.message, { status: 502 });
  }
}

/* 第一個完整音框的位置：這個音框的長度算完，下一個位置也要是同規格的音框，才算數 */
function frameAt(b, i) {
  if (i + 4 > b.length || b[i] !== 0xff || (b[i + 1] & 0xe0) !== 0xe0) return null;
  const ver = (b[i + 1] >> 3) & 3, layer = (b[i + 1] >> 1) & 3;
  if (ver === 1 || layer !== 1) return null;  // 只認 MPEG Layer III
  const bi = b[i + 2] >> 4, si = (b[i + 2] >> 2) & 3, pad = (b[i + 2] >> 1) & 1;
  if (bi === 0 || bi === 15 || si === 3) return null;
  const br = BR[ver === 3 ? 1 : 2][bi] * 1000, sr = SR[ver][si];
  return {len: Math.floor((ver === 3 ? 144 : 72) * br / sr) + pad, ver, si};
}
function firstFrame(b) {
  for (let i = 0; i + 4 < b.length && i < 16384; i++) {
    const f = frameAt(b, i); if (!f) continue;
    const g = frameAt(b, i + f.len), h = g && frameAt(b, i + f.len + g.len);
    if (g && g.ver === f.ver && g.si === f.si && h && h.ver === f.ver && h.si === f.si) return i;
  }
  return 0;
}
/* 結尾也只留完整的音框（最後半個音框丟掉） */
function lastFrameEnd(b, i) {
  let end = b.length;
  for (let n = 0; n < 5000; n++) {
    const f = frameAt(b, i); if (!f) return n > 2 ? i : end;
    if (i + f.len > b.length) return n > 2 ? i : end;
    i += f.len;
  }
  return end;
}

/* 讀 MP3 開頭：跳過 ID3、看第一個音框的位元率；有 Xing 表（VBR）就照表換算時間和位元組 */
const BR = { 1: [0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320], 2: [0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160] };
const SR = { 3: [44100, 48000, 32000], 2: [22050, 24000, 16000], 0: [11025, 12000, 8000] };
const INFO = new Map();

async function mp3Info(src) {
  if (INFO.has(src)) return INFO.get(src);
  // 先拿前 64KB：跟著轉址拿到真正的網址、總長度、ID3 和第一個音框
  let r = await fetch(src, { headers: { range: "bytes=0-65535" } });
  const finalUrl = r.url || src;
  const total = +((r.headers.get("content-range") || "").split("/")[1] || r.headers.get("content-length"));
  let buf = new Uint8Array(await r.arrayBuffer());
  let start = 0;
  if (buf[0] === 0x49 && buf[1] === 0x44 && buf[2] === 0x33) {
    start = 10 + ((buf[6] & 127) << 21 | (buf[7] & 127) << 14 | (buf[8] & 127) << 7 | (buf[9] & 127)) + (buf[5] & 0x10 ? 10 : 0);
    if (start + 4096 > buf.length) {
      r = await fetch(finalUrl, { headers: { range: `bytes=${start}-${start + 8191}` } });
      const b2 = new Uint8Array(await r.arrayBuffer());
      buf = new Uint8Array(start + b2.length); buf.set(b2, start);
    }
  }
  let i = start;
  while (i + 4 < buf.length && !(buf[i] === 0xff && (buf[i + 1] & 0xe0) === 0xe0)) i++;
  const h1 = buf[i + 1], h2 = buf[i + 2], h3 = buf[i + 3];
  const ver = (h1 >> 3) & 3, mono = (h3 >> 6) === 3;
  const bitrate = BR[ver === 3 ? 1 : 2][h2 >> 4] * 1000;
  const sr = SR[ver][(h2 >> 2) & 3];
  if (!bitrate || !sr) throw new Error("not mp3");
  const audioStart = i;
  // Xing／Info 標頭：VBR 檔的時間和位元組不是等比例，要照表
  const side = ver === 3 ? (mono ? 17 : 32) : (mono ? 9 : 17);
  const x = i + 4 + side;
  const tag = String.fromCharCode(buf[x], buf[x + 1], buf[x + 2], buf[x + 3]);
  let info;
  if (tag === "Xing") {
    const flags = buf[x + 7];
    let p = x + 8, frames = 0, bytes = total - audioStart, toc = null;
    if (flags & 1) { frames = (buf[p] << 24 | buf[p + 1] << 16 | buf[p + 2] << 8 | buf[p + 3]) >>> 0; p += 4; }
    if (flags & 2) { bytes = (buf[p] << 24 | buf[p + 1] << 16 | buf[p + 2] << 8 | buf[p + 3]) >>> 0; p += 4; }
    if (flags & 4) { toc = buf.slice(p, p + 100); }
    const dur = frames * (ver === 3 ? 1152 : 576) / sr;
    if (toc && dur) {
      info = {
        offset: t => {
          const pc = Math.min(99.999, Math.max(0, t / dur * 100)), k = Math.floor(pc);
          const a = toc[k], b = k < 99 ? toc[k + 1] : 256;
          return Math.round(audioStart + (a + (b - a) * (pc - k)) / 256 * bytes);
        },
        timeAt: o => {
          const f = (o - audioStart) / bytes * 256;
          let k = 0; while (k < 99 && toc[k + 1] <= f) k++;
          const a = toc[k], b = k < 99 ? toc[k + 1] : 256;
          return +((k + (b > a ? (f - a) / (b - a) : 0)) / 100 * dur).toFixed(3);
        },
      };
    }
  }
  if (!info) {
    const bps = bitrate / 8;
    info = {
      offset: t => Math.round(audioStart + t * bps),
      timeAt: o => +((o - audioStart) / bps).toFixed(3),
    };
  }
  Object.assign(info, { url: finalUrl, total });
  INFO.set(src, info);
  return info;
}
