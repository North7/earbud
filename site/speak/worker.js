/* Earbud 跟讀評分引擎（在背景執行緒跑，畫面不會卡）
   1. 模型：HuBERT-base 音素辨識（Peacockery/hubert-base-phoneme-en，Apache-2.0），
      轉成 ONNX、矩陣權重 4 位元，約 63MB。第一次下載後存在瀏覽器的 Cache Storage。
   2. 評分：模型每 20 毫秒給一組「聽起來像哪個音」的機率。每個音拿「念對」和
      「念成別的 38 個音、或沒念」的可能性比（CTC 版本的 GOP），得到這個音念對的機率，
      順便知道最可能念成了什麼。
   3. 時間：同一組機率做強制對齊，知道每個字從幾秒念到幾秒；另外算音高（YIN）和音量。
   全部在手機上算，錄音不會送出去。 */
import * as ort from "./ort/ort.wasm.min.mjs";

const MODEL = {v: "hubert-phone-q4-1", parts: ["phone.onnx.partaa", "phone.onnx.partab", "phone.onnx.partac", "phone.onnx.partad"], size: 63031630};
const PH = ["AA","AE","AH","AO","AW","AY","B","CH","D","DH","EH","ER","EY","F","G","HH","IH","IY","JH","K","L","M","N","NG","OW","OY","P","R","S","SH","T","TH","UH","UW","V","W","Y","Z","ZH"];
const PID = Object.fromEntries(PH.map((p, i) => [p, i]));
const NP = PH.length, BLANK = 40, HOP = 0.02;
const NEG = -Infinity;

ort.env.wasm.wasmPaths = new URL("./ort/", import.meta.url).href;
ort.env.wasm.numThreads = self.crossOriginIsolated ? Math.min(4, navigator.hardwareConcurrency || 1) : 1;

let session = null, loading = null;

async function fetchModel(onProgress) {
  const base = new URL("./model/", import.meta.url).href;
  let cache = null;
  try { cache = await caches.open("earbud-" + MODEL.v); } catch (e) {}
  const bufs = [];
  let got = 0;
  for (const p of MODEL.parts) {
    const url = base + p + "?v=" + MODEL.v;
    let res = cache && await cache.match(url);
    if (!res) {
      const r = await fetch(url);
      if (!r.ok) throw new Error("模型下載失敗 " + r.status);
      // 邊下載邊回報進度
      const reader = r.body.getReader(), chunks = [];
      let n = 0;
      for (;;) {
        const {done, value} = await reader.read();
        if (done) break;
        chunks.push(value); n += value.length;
        onProgress((got + n) / MODEL.size);
      }
      const blob = new Blob(chunks);
      if (cache) await cache.put(url, new Response(blob)).catch(() => {});
      bufs.push(new Uint8Array(await blob.arrayBuffer()));
      got += n;
    } else {
      const b = new Uint8Array(await res.arrayBuffer());
      bufs.push(b); got += b.length;
      onProgress(got / MODEL.size);
    }
  }
  const all = new Uint8Array(got);
  let o = 0; for (const b of bufs) { all.set(b, o); o += b.length; }
  // 舊版本的模型快取清掉
  try { for (const k of await caches.keys()) if (k.startsWith("earbud-hubert") && k !== "earbud-" + MODEL.v) caches.delete(k); } catch (e) {}
  return all;
}

/* 下載只跑一次：預先下載（網站一打開就在背景做）和真的要用時同時來，共用同一次下載和進度 */
let fetching = null;
const listeners = new Set();
function getModel(onProgress) {
  if (onProgress) listeners.add(onProgress);
  if (!fetching) fetching = fetchModel(p => listeners.forEach(f => f(p))).catch(e => { fetching = null; throw e; });
  return fetching;
}
async function prefetch() {
  if (session || await cached()) return;
  await getModel();
  if (!loading) fetching = null;  // 已經存進快取，記憶體裡這份先放掉
  // 引擎的 wasm 也先拿一次，放進瀏覽器的 HTTP 快取
  await fetch(ort.env.wasm.wasmPaths + "ort-wasm-simd-threaded.wasm").then(r => r.arrayBuffer()).catch(() => {});
}

async function load(onProgress) {
  if (session) return session;
  if (!loading) loading = (async () => {
    const bytes = await getModel(onProgress);
    fetching = null; listeners.clear();
    session = await ort.InferenceSession.create(bytes, {executionProviders: ["wasm"], graphOptimizationLevel: "all"});
    return session;
  })().catch(e => { loading = null; throw e; });
  return loading;
}

async function cached() {
  try {
    const c = await caches.open("earbud-" + MODEL.v);
    for (const p of MODEL.parts) if (!await c.match(new URL("./model/" + p + "?v=" + MODEL.v, import.meta.url).href)) return false;
    return true;
  } catch (e) { return false; }
}

/* ---------- 模型輸出：每一格（20ms）對每個音的對數機率 ---------- */
async function logprobs(pcm) {
  let m = 0; for (let i = 0; i < pcm.length; i++) m += pcm[i]; m /= pcm.length;
  let v = 0; for (let i = 0; i < pcm.length; i++) v += (pcm[i] - m) ** 2;
  const sd = Math.sqrt(v / pcm.length) + 1e-7;
  const x = new Float32Array(pcm.length);
  for (let i = 0; i < pcm.length; i++) x[i] = (pcm[i] - m) / sd;
  const out = await session.run({audio: new ort.Tensor("float32", x, [1, x.length])});
  const t = out.logp;
  return {E: t.data, T: t.dims[1], V: t.dims[2]};
}

/* ---------- CTC：前向、後向、替換／刪除／插入的可能性 ---------- */
const lae = (a, b) => a === NEG ? b : b === NEG ? a : a > b ? a + Math.log1p(Math.exp(b - a)) : b + Math.log1p(Math.exp(a - b));

function ext(seq) { const z = [BLANK]; for (const s of seq) z.push(s, BLANK); return z; }

function forward(E, T, V, z) {
  const S = z.length, A = new Float64Array(T * S).fill(NEG);
  A[0] = E[BLANK]; if (S > 1) A[1] = E[z[1]];
  for (let t = 1; t < T; t++) {
    const o = t * S, p = o - S, e = t * V;
    for (let s = 0; s < S; s++) {
      let a = A[p + s];
      if (s >= 1) a = lae(a, A[p + s - 1]);
      if (s >= 2 && z[s] !== BLANK && z[s] !== z[s - 2]) a = lae(a, A[p + s - 2]);
      A[o + s] = a === NEG ? NEG : a + E[e + z[s]];
    }
  }
  return A;
}
function backward(E, T, V, z) {
  const S = z.length, B = new Float64Array(T * S).fill(NEG);
  const o = (T - 1) * S;
  B[o + S - 1] = E[(T - 1) * V + BLANK]; if (S > 1) B[o + S - 2] = E[(T - 1) * V + z[S - 2]];
  for (let t = T - 2; t >= 0; t--) {
    const q = t * S, n = q + S, e = t * V;
    for (let s = 0; s < S; s++) {
      let b = B[n + s];
      if (s + 1 < S) b = lae(b, B[n + s + 1]);
      if (s + 2 < S && z[s + 2] !== BLANK && z[s + 2] !== z[s]) b = lae(b, B[n + s + 2]);
      B[q + s] = b === NEG ? NEG : b + E[e + z[s]];
    }
  }
  return B;
}
// t == T 時（最後一格之後）只允許停在結尾兩個狀態
const bAt = (B, T, S, t, s) => s >= S ? NEG : t === T ? (s >= S - 2 ? 0 : NEG) : B[t * S + s];

/* 在 inA（前綴停的狀態）和 outB（後綴開始的狀態）之間塞一個音 k，算整句的可能性。
   替換第 i 個音、在第 i 個音後面插入一個音，都是這個樣子。 */
function midLL(E, T, V, A, B, S, k, ins) {
  let cur = NEG, ll = NEG;
  for (let t = 0; t < T; t++) {
    let inc = t === 0 ? (ins.start ? 0 : NEG) : NEG;
    if (t > 0) {
      for (const s of ins.from) inc = lae(inc, A[(t - 1) * S + s]);
      inc = lae(inc, cur);
    }
    cur = inc === NEG ? NEG : inc + E[t * V + k];
    if (cur === NEG) continue;
    let out = NEG;
    for (const s of ins.to) out = lae(out, bAt(B, T, S, t + 1, s));
    if (out !== NEG) ll = lae(ll, cur + out);
  }
  return ll;
}
function delLL(E, T, V, A, B, S, z, i, N) {
  if (N === 1) { let s = 0; for (let t = 0; t < T; t++) s += E[t * V + BLANK]; return s; }
  const sb = 2 * i, sl = 2 * i - 1, sn = 2 * i + 3;
  if (i === N - 1) return lae(A[(T - 1) * S + sb], A[(T - 1) * S + sl]);
  let ll = i === 0 ? bAt(B, T, S, 0, sn) : NEG;
  for (let t = 0; t < T; t++) {
    const nb = bAt(B, T, S, t + 1, sn);
    if (nb === NEG) continue;
    ll = lae(ll, A[t * S + sb] + nb);
    if (i > 0 && z[sl] !== z[sn]) ll = lae(ll, A[t * S + sl] + nb);
  }
  return ll;
}

/* 強制對齊（Viterbi）：每個音落在哪幾格 */
function align(E, T, V, z) {
  const S = z.length, D = new Float64Array(T * S).fill(NEG), P = new Int8Array(T * S);
  D[0] = E[BLANK]; if (S > 1) D[1] = E[z[1]];
  for (let t = 1; t < T; t++) {
    const o = t * S, p = o - S, e = t * V;
    for (let s = 0; s < S; s++) {
      let best = D[p + s], arg = 0;
      if (s >= 1 && D[p + s - 1] > best) { best = D[p + s - 1]; arg = 1; }
      if (s >= 2 && z[s] !== BLANK && z[s] !== z[s - 2] && D[p + s - 2] > best) { best = D[p + s - 2]; arg = 2; }
      D[o + s] = best === NEG ? NEG : best + E[e + z[s]]; P[o + s] = arg;
    }
  }
  let s = S > 1 && D[(T - 1) * S + S - 2] > D[(T - 1) * S + S - 1] ? S - 2 : S - 1;
  const path = new Int32Array(T);
  for (let t = T - 1; t >= 0; t--) { path[t] = s; s -= P[t * S + s]; }
  return path;
}

/* ---------- 音高（YIN）和音量，每 10ms 一格 ---------- */
function prosody(pcm, sr = 16000) {
  const W = 512, hop = 160, lo = Math.floor(sr / 600), hi = Math.ceil(sr / 70);
  const n = Math.max(0, Math.floor((pcm.length - W - hi) / hop));
  const f0 = new Float32Array(n), db = new Float32Array(n), d = new Float32Array(hi + 1);
  for (let k = 0; k < n; k++) {
    const o = k * hop;
    let e = 0; for (let i = 0; i < W; i++) e += pcm[o + i] ** 2;
    db[k] = 10 * Math.log10(e / W + 1e-10);
    for (let tau = 1; tau <= hi; tau++) {
      let s = 0;
      for (let i = 0; i < W; i++) { const x = pcm[o + i] - pcm[o + i + tau]; s += x * x; }
      d[tau] = s;
    }
    // 累積平均正規化差分，找第一個低於門檻的谷
    let run = 0, tauBest = 0;
    for (let tau = 1; tau <= hi; tau++) {
      run += d[tau]; const c = run ? d[tau] * tau / run : 1; d[tau] = c;
      if (tau >= lo && tau > 2 && d[tau - 1] < 0.15 && d[tau - 1] <= c && d[tau - 1] <= d[tau - 2]) { tauBest = tau - 1; break; }
    }
    if (tauBest) {
      const a = d[tauBest - 1], b = d[tauBest], c = d[tauBest + 1];
      const shift = (a - c) / (2 * (a - 2 * b + c) || 1);
      f0[k] = sr / (tauBest + (Math.abs(shift) < 1 ? shift : 0));
    }
  }
  // 太小聲的格子不算音高
  const sorted = [...db].sort((a, b) => a - b), floor = sorted[Math.floor(sorted.length * .9)] - 32;
  for (let k = 0; k < n; k++) if (db[k] < floor) f0[k] = 0;
  return {f0, db};
}

/* ---------- 換成 16kHz（窗函數 sinc），再切掉前後的安靜 ---------- */
function resample(x, sr) {
  if (sr === 16000) return x;
  const r = sr / 16000, n = Math.floor(x.length / r), y = new Float32Array(n);
  const fc = Math.min(1, 1 / r) * .92 / 2, K = Math.ceil(8 * r);
  for (let i = 0; i < n; i++) {
    const c = i * r, c0 = Math.floor(c);
    let s = 0, ws = 0;
    for (let k = c0 - K + 1; k <= c0 + K; k++) {
      if (k < 0 || k >= x.length) continue;
      const d = k - c, a = Math.PI * 2 * fc * d;
      const h = (d === 0 ? 1 : Math.sin(a) / a) * (0.42 + 0.5 * Math.cos(Math.PI * d / K) + 0.08 * Math.cos(2 * Math.PI * d / K));
      s += x[k] * h; ws += h;
    }
    y[i] = ws ? s / ws : 0;
  }
  return y;
}
function trim(x) {
  const F = 320, n = Math.floor(x.length / F), e = new Float32Array(n);
  for (let k = 0; k < n; k++) { let s = 0; for (let i = 0; i < F; i++) s += x[k * F + i] ** 2; e[k] = 10 * Math.log10(s / F + 1e-10); }
  const top = [...e].sort((a, b) => b - a)[Math.floor(n * .05)] ?? 0, th = Math.max(top - 35, -65);
  let a = 0, b = n - 1;
  while (a < n && e[a] < th) a++;
  while (b > a && e[b] < th) b--;
  const s0 = Math.max(0, (a - 15) * F), s1 = Math.min(x.length, (b + 16) * F);  // 前後各留 0.3 秒
  return {x: x.subarray(s0, s1), off: s0 / 16000};
}

/* ---------- 一句話的完整分析 ---------- */
async function analyze({pcm: raw, sr, words, full}) {
  const t0 = performance.now();
  const {x: pcm, off} = trim(resample(raw, sr || 16000));
  const {E, T, V} = await logprobs(pcm);
  const tModel = performance.now() - t0;
  // 每個字選一種念法（有些字不只一種，例如 use、read）：挑跟聲音最合的
  const idx = words.map((w, i) => w.pron ? i : -1).filter(i => i >= 0);
  const pick = words.map(w => w.pron ? 0 : -1);
  const seqOf = () => { const seq = [], own = [], pos = []; for (const i of idx) words[i].pron[pick[i]].forEach((p, j) => { seq.push(PID[p.replace(/\d/, "")]); own.push(i); pos.push(j); }); return {seq, own, pos}; };
  const llOf = seq => { const z = ext(seq), A = forward(E, T, V, z), S = z.length; return lae(A[(T - 1) * S + S - 1], S > 1 ? A[(T - 1) * S + S - 2] : NEG); };
  if (!idx.length || T < 3) return {T, hop: HOP, off, phones: [], pick, epi: [], f0: new Float32Array(0), db: new Float32Array(0), tModel};
  let best = llOf(seqOf().seq);
  for (const i of idx) {
    if (words[i].pron.length < 2) continue;
    for (let v = 1; v < words[i].pron.length; v++) {
      const keep = pick[i]; pick[i] = v;
      const ll = llOf(seqOf().seq);
      if (ll > best) best = ll; else pick[i] = keep;
    }
  }
  const {seq, own, pos} = seqOf();
  const z = ext(seq), S = z.length, N = seq.length;
  const A = forward(E, T, V, z), B = backward(E, T, V, z);
  const base = lae(A[(T - 1) * S + S - 1], A[(T - 1) * S + S - 2]);
  const path = align(E, T, V, z);
  // 每個音落在哪幾格（CTC 的音常常只亮一兩格，另外記「這個音的範圍」到下一個音開始前）
  const first = new Int32Array(N).fill(-1), last = new Int32Array(N).fill(-1);
  for (let t = 0; t < T; t++) { const s = path[t]; if (s % 2) { const j = (s - 1) >> 1; if (first[j] < 0) first[j] = t; last[j] = t; } }
  const phones = [];
  for (let i = 0; i < N; i++) {
    const p = {p: PH[seq[i]], w: own[i], j: pos[i], f0: first[i], f1: last[i]};
    if (full) {
      // 換成別的音、或拿掉這個音，可能性各是多少
      const from = [2 * i], to = [2 * i + 2];
      const alts = new Float64Array(NP + 1).fill(NEG);
      for (let k = 0; k < NP; k++) {
        if (k === seq[i]) continue;
        const f = i > 0 && k !== seq[i - 1] ? [...from, 2 * i - 1] : from;
        const tt = i < N - 1 && k !== seq[i + 1] ? [...to, 2 * i + 3] : to;
        alts[k] = midLL(E, T, V, A, B, S, k, {from: f, to: tt, start: i === 0});
      }
      alts[NP] = delLL(E, T, V, A, B, S, z, i, N);
      // 念對的機率：念對、念成別的音、沒念，三種比。但「念成別的」「沒念」要明顯比念對更像才算：
      // 模型是用美國人的朗讀訓練的，口音、語速、連音都會讓別的音的機率冒出來。
      // 先驗上認定大部分音是念對的（別的音打 e^-3、沒念打 e^-4 的折扣）；
      // 和旁邊同一個音連在一起時（help people 的 p）本來就會併成一個，沒念幾乎不算。
      // 用 macOS 的英文語音（美、英、澳、印度口音）和故意念錯的句子校過：念對的字大多 80 分以上，念錯的字 50 分以下
      const same = (i > 0 && seq[i - 1] === seq[i]) || (i < N - 1 && seq[i + 1] === seq[i]);
      let tot = base, bk = -1, bv = NEG;
      for (let k = 0; k <= NP; k++) {
        if (alts[k] === NEG) continue;
        tot = lae(tot, alts[k] - (k === NP ? (same ? 8 : 4) : 3));
        if (alts[k] > bv) { bv = alts[k]; bk = k; }
      }
      p.post = Math.exp(base - tot);
      p.alt = bk === NP ? "-" : PH[bk];
      p.gap = bv - base;  // >0：念成別的（或沒念）比念對更像
      // 第二、三像的也記下來，畫面上可以說「聽起來像 s 或 f」
      const order = [...alts.keys()].filter(k => alts[k] !== NEG).sort((a, b) => alts[b] - alts[a]).slice(0, 3);
      p.alts = order.map(k => [k === NP ? "-" : PH[k], +(alts[k] - base).toFixed(2)]);
    }
    phones.push(p);
  }
  // 字尾子音後面多了一個「ㄜ」（例如 good 念成 good-uh）
  const epi = [];
  if (full) {
    const AH = PID.AH;
    for (let i = 0; i < N; i++) {
      const lastOfWord = i === N - 1 || own[i + 1] !== own[i];
      if (!lastOfWord || /^(A|E|I|O|U)/.test(PH[seq[i]]) || seq[i] === AH || (i < N - 1 && seq[i + 1] === AH)) continue;
      const tt = i < N - 1 ? [2 * i + 2, 2 * i + 3] : [2 * i + 2];
      const ll = midLL(E, T, V, A, B, S, AH, {from: [2 * i + 2, 2 * i + 1], to: tt, start: false});
      if (ll - base > 1.2) epi.push({w: own[i], gain: +(ll - base).toFixed(2)});
    }
  }
  const pr = prosody(pcm);
  return {
    T, hop: HOP, off, tModel, tAll: performance.now() - t0, ll: base / Math.max(1, T),
    pick, phones, epi, dur: pcm.length / 16000,
    f0: pr.f0, db: pr.db,
    // 每一格最像的音（除了空白），畫面上「你念的是」用
    heard: (() => { const out = []; let prev = -1; for (let t = 0; t < T; t++) { let b = 0, bv = NEG; for (let k = 0; k < V; k++) if (E[t * V + k] > bv) { bv = E[t * V + k]; b = k; } if (b !== prev && b < NP) out.push([PH[b], t]); prev = b; } return out; })(),
  };
}

let queue = Promise.resolve();
self.onmessage = async ({data}) => {
  const {id, type} = data;
  try {
    if (type === "cached") return self.postMessage({id, ok: true, r: await cached()});
    if (type === "prefetch") { await prefetch(); return self.postMessage({id, ok: true}); }
    if (type === "load") {
      await load(p => self.postMessage({id, progress: p}));
      return self.postMessage({id, ok: true});
    }
    if (type === "analyze") {
      await load(() => {});
      // 一次只算一句（同時跑兩個 session.run 會出錯）
      const r = await (queue = queue.then(() => analyze(data), () => analyze(data)));
      return self.postMessage({id, ok: true, r}, [r.f0.buffer, r.db.buffer]);
    }
  } catch (e) {
    self.postMessage({id, ok: false, err: String(e && e.message || e)});
  }
};
