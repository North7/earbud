/* earbud-ops：Cloudflare 的定時小程式，每 30 分鐘醒來一次，做三件事。
   1. 準時觸發每日更新：GitHub 自己的排程常常延遲幾小時、甚至整天沒跑（2026-12-10 就一次都沒跑），
      這裡照台北時間 06:30、08:30（週一到週五）和每天 11:30、17:30 叫 GitHub 跑 daily-update。
   2. 每天的提醒：今天的新集數出來了，就照每個人選的時間（早上 7 點／傍晚 6 點）發推播。
   3. 出狀況通知 Aron：週一到週五早上 10 點還沒有今天的集數、晚上 8 點還沒有字稿、
      當天網頁有錯誤回報，都開一則 GitHub issue（GitHub 會通知）。
   需要：KV（OPS，和網站的 functions 共用）、GH_TOKEN（這個 repo 的 Actions 和 Issues 寫入權）、
   VAPID_JWK（推播簽名用的私鑰，JWK 格式）。少了哪個就略過那一件。 */

const SITE = "https://earbud.aronlab.dev";
const REPO = "North7/earbud";
const SHOWS = { nfk: "國小", nb: "國中" };
const te = new TextEncoder();

export default {
  async scheduled(ev, env, ctx) { ctx.waitUntil(tick(env, new Date(ev.scheduledTime))); },
  // 手動檢查：GET /run?key=<OPS_KEY>&dry=1（dry=1 只看不做；at= 指定時間）
  async fetch(req, env) {
    const u = new URL(req.url);
    if (u.pathname === "/run" && env.OPS_KEY && u.searchParams.get("key") === env.OPS_KEY) {
      const at = u.searchParams.get("at") ? new Date(u.searchParams.get("at")) : new Date();
      return Response.json(await tick(env, at, u.searchParams.get("dry") === "1"));
    }
    return new Response("earbud-ops", { status: 200 });
  },
};

// 台北時間
function tw(at) {
  const t = new Date(at.getTime() + 8 * 3600e3);
  return { day: t.toISOString().slice(0, 10), hm: t.toISOString().slice(11, 16), h: t.getUTCHours(), m: t.getUTCMinutes(), wd: t.getUTCDay() };
}
const near = (T, hh, mm) => T.h === hh && Math.abs(T.m - mm) < 15;  // 排程每 30 分鐘一次，前後 15 分鐘內都算到了

async function tick(env, at, dry = false) {
  const T = tw(at), log = [];
  const weekday = T.wd >= 1 && T.wd <= 5;

  // 1. 觸發每日更新
  if ((weekday && (near(T, 6, 30) || near(T, 8, 30))) || near(T, 11, 30) || near(T, 17, 30)) {
    log.push(dry ? "dispatch (dry)" : await dispatch(env));
  }

  // 今天兩個節目的集數
  const today = {};
  for (const s of Object.keys(SHOWS)) {
    try {
      const j = await fetch(`${SITE}/data/${s}/index.json`, { cf: { cacheTtl: 60 } }).then(r => r.json());
      today[s] = (j.episodes || []).find(e => e.d === T.day) || null;
    } catch (e) { today[s] = undefined; }
  }

  // 2. 推播（7 點起、18 點起各一輪；每個節目、每個時段一天只發一次）
  if (env.OPS && env.VAPID_JWK) {
    for (const h of [7, 18]) {
      if (T.h < h || T.h > 21) continue;
      for (const [s, e] of Object.entries(today)) {
        if (!e) continue;
        const flag = `sent:${T.day}:${s}:${h}`;
        if (await env.OPS.get(flag)) continue;
        if (!dry) await env.OPS.put(flag, "1", { expirationTtl: 3 * 86400 });
        log.push(`push ${s} ${h}: ` + (dry ? "(dry)" : await sendAll(env, s, h, e)));
      }
    }
  }

  // 3. 出狀況通知
  if (env.OPS && env.GH_TOKEN) {
    const once = async (k, title, body) => {
      const flag = `alert:${T.day}:${k}`;
      if (await env.OPS.get(flag)) return;
      if (!dry) { await env.OPS.put(flag, "1", { expirationTtl: 3 * 86400 }); await issue(env, title, body); }
      log.push("alert " + k);
    };
    const md = T.day.slice(5).replace("-", "/").replace(/^0/, "");
    if (weekday && T.h >= 10) {
      const miss = Object.keys(SHOWS).filter(s => today[s] === null);
      if (miss.length) await once("noep", `${md} ${miss.map(s => SHOWS[s]).join("、")}還沒有今天的集數`,
        `台北時間 ${T.hm} 檢查：${miss.map(s => SHOWS[s]).join("、")}的清單裡還沒有 ${T.day} 這一集。\n\n可能是 ICRT 今天沒出、RSS 晚了，或每日更新沒跑。看一下 Actions：https://github.com/${REPO}/actions/workflows/daily.yml`);
    }
    if (weekday && T.h >= 20) {
      const nt = Object.keys(SHOWS).filter(s => today[s] && !today[s].n);
      if (nt.length) await once("notext", `${md} ${nt.map(s => SHOWS[s]).join("、")}還沒有字稿`,
        `台北時間 ${T.hm} 檢查：${nt.map(s => `${SHOWS[s]}「${today[s].t}」`).join("、")}到現在還沒有逐句字稿。\n\n先看 ICRT 網站貼了沒；貼了就手動跑一次每日更新：https://github.com/${REPO}/actions/workflows/daily.yml`);
    }
    if (T.h >= 21) {
      const errs = [];
      let cur;
      do {
        const r = await env.OPS.list({ prefix: `err:${T.day}:`, cursor: cur });
        for (const k of r.keys) { const v = await env.OPS.get(k.name, "json"); if (v) errs.push(v); }
        cur = r.list_complete ? null : r.cursor;
      } while (cur && errs.length < 60);
      if (errs.length) {
        errs.sort((a, b) => b.n - a.n);
        await once("errs", `${md} 網頁錯誤回報：${errs.length} 種`, errs.slice(0, 20).map(e =>
          `- **${e.m}**（${e.n} 次）\n  \`${e.s}:${e.l}:${e.c}\` · 版本 ${e.v || "?"} · ${e.p || ""}\n  ${e.ua}` + (e.st ? `\n  \`\`\`\n  ${e.st.split("\n").slice(0, 4).join("\n  ")}\n  \`\`\`` : "")).join("\n"));
      }
    }
  }
  return { at: T, today: Object.fromEntries(Object.entries(today).map(([s, e]) => [s, e ? { t: e.t, n: e.n || 0 } : e])), log };
}

/* ---------- GitHub ---------- */
const gh = (env, path, body) => fetch(`https://api.github.com/repos/${REPO}${path}`, {
  method: "POST",
  headers: { authorization: `Bearer ${env.GH_TOKEN}`, accept: "application/vnd.github+json", "user-agent": "earbud-ops", "content-type": "application/json" },
  body: JSON.stringify(body),
});
async function dispatch(env) {
  if (!env.GH_TOKEN) return "dispatch: no token";
  const r = await gh(env, "/actions/workflows/daily.yml/dispatches", { ref: "main" });
  return `dispatch ${r.status}`;
}
async function issue(env, title, body) {
  const r = await gh(env, "/issues", { title, body: body + "\n\n— earbud-ops 自動通知" });
  return r.status;
}

/* ---------- 推播 ---------- */
async function sendAll(env, show, h, e) {
  const md = e.d.slice(5).replace("-", "/").replace(/^0/, "");
  const payload = JSON.stringify({
    title: "今天的英文新聞到了",
    body: `${md} ${e.t}`,
    url: `${SITE}/#${show}/${e.d}`,
    tag: `earbud-${show}-${e.d}`,
  });
  let sent = 0, gone = 0, fail = 0, cur;
  do {
    const r = await env.OPS.list({ prefix: "sub:", cursor: cur });
    for (const k of r.keys) {
      const m = k.metadata;
      if (!m || m.show !== show || m.h !== h) continue;
      try {
        const st = await sendPush(env, { endpoint: m.e, keys: { p256dh: m.p, auth: m.a } }, payload);
        if (st === 404 || st === 410) { await env.OPS.delete(k.name); gone++; }
        else if (st >= 200 && st < 300) sent++;
        else fail++;
      } catch (err) { fail++; }
    }
    cur = r.list_complete ? null : r.cursor;
  } while (cur);
  return `sent ${sent}, gone ${gone}, fail ${fail}`;
}

export async function sendPush(env, sub, payload) {
  const body = await encrypt(sub, payload);
  const r = await fetch(sub.endpoint, {
    method: "POST",
    headers: {
      authorization: await vapid(sub.endpoint, env.VAPID_JWK),
      "content-encoding": "aes128gcm",
      "content-type": "application/octet-stream",
      ttl: "43200",
      urgency: "normal",
    },
    body,
  });
  return r.status;
}

// base64url
export const b64u = {
  enc: buf => btoa(String.fromCharCode(...new Uint8Array(buf))).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, ""),
  dec: s => Uint8Array.from(atob(s.replace(/-/g, "+").replace(/_/g, "/") + "=".repeat((4 - s.length % 4) % 4)), c => c.charCodeAt(0)),
};
const cat = (...a) => { const o = new Uint8Array(a.reduce((n, x) => n + x.length, 0)); let i = 0; for (const x of a) { o.set(x, i); i += x.length; } return o; };

// VAPID（RFC 8292）：用私鑰簽一張 12 小時有效的 JWT
async function vapid(endpoint, jwkStr) {
  const jwk = JSON.parse(jwkStr);
  const key = await crypto.subtle.importKey("jwk", { kty: "EC", crv: "P-256", x: jwk.x, y: jwk.y, d: jwk.d }, { name: "ECDSA", namedCurve: "P-256" }, false, ["sign"]);
  const head = b64u.enc(te.encode(JSON.stringify({ typ: "JWT", alg: "ES256" })));
  const claims = b64u.enc(te.encode(JSON.stringify({ aud: new URL(endpoint).origin, exp: Math.floor(Date.now() / 1000) + 12 * 3600, sub: SITE })));
  const sig = await crypto.subtle.sign({ name: "ECDSA", hash: "SHA-256" }, key, te.encode(`${head}.${claims}`));
  const pub = b64u.enc(cat(new Uint8Array([4]), b64u.dec(jwk.x), b64u.dec(jwk.y)));
  return `vapid t=${head}.${claims}.${b64u.enc(sig)}, k=${pub}`;
}

async function hkdf(salt, ikm, info, len) {
  const k = await crypto.subtle.importKey("raw", ikm, "HKDF", false, ["deriveBits"]);
  return new Uint8Array(await crypto.subtle.deriveBits({ name: "HKDF", hash: "SHA-256", salt, info }, k, len * 8));
}

// 推播內容加密（RFC 8291，aes128gcm）。test 只給測試用：固定的臨時金鑰和 salt，對 RFC 附錄的範例
export async function encrypt(sub, payload, test) {
  const uaPub = b64u.dec(sub.keys.p256dh), auth = b64u.dec(sub.keys.auth);
  let asPriv, asPub;
  if (test) {
    asPub = b64u.dec(test.asPub);
    asPriv = await crypto.subtle.importKey("jwk", { kty: "EC", crv: "P-256", x: b64u.enc(asPub.slice(1, 33)), y: b64u.enc(asPub.slice(33, 65)), d: test.asPriv }, { name: "ECDH", namedCurve: "P-256" }, false, ["deriveBits"]);
  } else {
    const kp = await crypto.subtle.generateKey({ name: "ECDH", namedCurve: "P-256" }, true, ["deriveBits"]);
    asPriv = kp.privateKey; asPub = new Uint8Array(await crypto.subtle.exportKey("raw", kp.publicKey));
  }
  const uaKey = await crypto.subtle.importKey("raw", uaPub, { name: "ECDH", namedCurve: "P-256" }, false, []);
  const secret = new Uint8Array(await crypto.subtle.deriveBits({ name: "ECDH", public: uaKey }, asPriv, 256));
  const ikm = await hkdf(auth, secret, cat(te.encode("WebPush: info\0"), uaPub, asPub), 32);
  const salt = test ? b64u.dec(test.salt) : crypto.getRandomValues(new Uint8Array(16));
  const cek = await hkdf(salt, ikm, te.encode("Content-Encoding: aes128gcm\0"), 16);
  const nonce = await hkdf(salt, ikm, te.encode("Content-Encoding: nonce\0"), 12);
  const key = await crypto.subtle.importKey("raw", cek, "AES-GCM", false, ["encrypt"]);
  const ct = new Uint8Array(await crypto.subtle.encrypt({ name: "AES-GCM", iv: nonce }, key, cat(te.encode(payload), new Uint8Array([2]))));
  const head = new Uint8Array(21 + asPub.length);
  head.set(salt, 0); new DataView(head.buffer).setUint32(16, 4096); head[20] = asPub.length; head.set(asPub, 21);
  return cat(head, ct);
}
