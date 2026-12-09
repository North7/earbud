// 查字小卡、生字本的「念給我聽」：/api/say?w=wheelchair
// iPhone 的網頁語音（speechSynthesis）常常沒聲音（靜音鍵、剛錄完音、cancel 後馬上 speak 都會吞掉），
// 所以改成這裡用 Workers AI 的 Deepgram Aura-2 念成 MP3，網頁用一般的 <audio> 播，和原音走同一條路。
// 只收英文字和短句（例句沒有原音時用），同樣的字快取一年，不會一直重算。
const VOICE = "thalia"; // 清楚、偏慢的美式女聲
const V = 2; // 改了念法就加一（快取的名字跟著換）

export async function onRequestGet({ request, env, waitUntil }) {
  const url = new URL(request.url);
  const w = (url.searchParams.get("w") || "").replace(/\s+/g, " ").trim();
  if (!w || w.length > 240 || !/^[A-Za-z0-9 ,.'’!?;:"()\-]+$/.test(w) || !/[A-Za-z]/.test(w)) {
    return new Response("bad request", { status: 400 });
  }
  const cache = caches.default;
  const key = new Request(`${url.origin}/api/say?w=${encodeURIComponent(w.toLowerCase())}&v=${VOICE}${V}`);
  const hit = await cache.match(key);
  if (hit) return hit;
  if (!env.AI) return new Response("AI binding missing", { status: 503 });
  try {
    // 單獨一個短字（people、some）Aura 只會出一聲「喀」就沒了；後面加句號才會好好念
    const text = /[.!?]$/.test(w) ? w : w + ".";
    const r = await env.AI.run("@cf/deepgram/aura-2-en", { text, speaker: VOICE, encoding: "mp3" }, { returnRawResponse: true });
    if (!r.ok) throw new Error("tts " + r.status);
    const body = await r.arrayBuffer();
    if (body.byteLength < 200) throw new Error("tts empty");
    const res = new Response(body, {
      headers: { "content-type": "audio/mpeg", "cache-control": "public, max-age=31536000, immutable" },
    });
    waitUntil(cache.put(key, res.clone()));
    return res;
  } catch (e) {
    return new Response("tts failed: " + e.message, { status: 502 });
  }
}
