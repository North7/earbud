/* Earbud 跟讀：錄音、原音片段、把評分引擎（worker.js）的結果整理成給小朋友看的回饋。
   index.html 第一次打開跟讀時才 import 這個檔。 */

/* ---------- 音標：CMU 音素 → KK 音標（台灣學校教的） ---------- */
const KK = {AA:"ɑ",AE:"æ",AH:"ʌ",AO:"ɔ",AW:"aʊ",AY:"aɪ",B:"b",CH:"tʃ",D:"d",DH:"ð",EH:"ɛ",ER:"ɝ",EY:"e",F:"f",G:"g",HH:"h",IH:"ɪ",IY:"i",JH:"dʒ",K:"k",L:"l",M:"m",N:"n",NG:"ŋ",OW:"o",OY:"ɔɪ",P:"p",R:"r",S:"s",SH:"ʃ",T:"t",TH:"θ",UH:"ʊ",UW:"u",V:"v",W:"w",Y:"j",Z:"z",ZH:"ʒ"};
export const kk = (p, stress) => p === "AH" && stress === "0" ? "ə" : p === "ER" && stress === "0" ? "ɚ" : KK[p] || p.toLowerCase();
const VOWEL = /^(AA|AE|AH|AO|AW|AY|EH|ER|EY|IH|IY|OW|OY|UH|UW)$/;

/* 每個音怎麼念（短、口語） */
const TIP = {
  TH: "舌尖輕輕伸到上下門牙中間吹氣，不出聲。", DH: "舌尖放在上下門牙中間，喉嚨要震動。",
  V: "上排牙齒輕碰下嘴唇，喉嚨震動。", F: "上排牙齒輕碰下嘴唇，吹氣。",
  R: "舌頭往後捲、不要碰到上面，嘴唇微微嘟起。", L: "舌尖頂住上排牙齒後面；字尾的 l 舌尖也要頂上去。",
  N: "舌尖頂住上排牙齒後面，聲音從鼻子出來。", NG: "舌頭後面抬起來貼住上顎，聲音從鼻子出來，像「ㄥ」的尾巴。",
  M: "雙唇閉起來，聲音從鼻子出來；字尾也要把嘴巴閉上。",
  IY: "嘴角往兩邊拉開像微笑，聲音拉長一點（sheep）。", IH: "比 i 短、放鬆，嘴巴不要拉那麼開（ship）。",
  EY: "從「ㄝ」滑到「ㄧ」（day）。", EH: "嘴巴半開，像短短的「ㄝ」（bed）。",
  AE: "嘴巴張大、嘴角往兩邊拉，介於「ㄚ」和「ㄝ」之間（cat）。", AA: "嘴巴張大，舌頭放低，像「ㄚ」（hot）。",
  AO: "嘴巴張開成圓形，像「ㄛ」（saw）。", OW: "從「ㄛ」滑到「ㄨ」，嘴唇慢慢收圓（go）。",
  UH: "短短的、放鬆的「ㄨ」（book）。", UW: "嘴唇嘟圓往前，拉長的「ㄨ」（food）。",
  AH: "嘴巴輕鬆半開，短短的「ㄜ」（cup）。", ER: "捲舌的「ㄦ」（bird）。",
  AY: "從「ㄚ」滑到「ㄧ」（my）。", AW: "從「ㄚ」滑到「ㄨ」（now）。", OY: "從「ㄛ」滑到「ㄧ」（boy）。",
  P: "雙唇閉起來再爆開送氣。", B: "雙唇閉起來，喉嚨震動。",
  T: "舌尖頂住上排牙齒後面再放開。", D: "舌尖頂住上排牙齒後面，喉嚨震動。",
  K: "舌頭後面頂住上顎再放開。", G: "舌頭後面頂住上顎，喉嚨震動。",
  S: "舌尖靠近上排牙齒後面，讓氣「ㄙ」地出來。", Z: "和 s 同一個位置，但喉嚨要震動，像蜜蜂嗡嗡聲。",
  SH: "嘴唇微微嘟起，像叫人小聲的「噓」。", ZH: "像 sh，但喉嚨要震動（television）。",
  CH: "嘴唇微嘟，像用力的「ㄑ」（church）。", JH: "像 ch，但喉嚨要震動（job）。",
  HH: "輕輕吹一口氣，像很輕的「ㄏ」。", W: "嘴唇先嘟圓再放開，像「ㄨ」開頭。", Y: "像「ㄧ」開頭（yes）。",
};
/* 台灣學生常見的混淆：目標>聽到的 */
const MIX = {
  "TH>S": "th 不是 s：舌尖要伸出來一點，放在上下門牙中間吹氣。", "TH>F": "th 不是 f：用舌尖，不是咬下嘴唇。",
  "TH>T": "th 不是 t：舌尖不要頂住，輕放在牙齒中間吹氣。", "DH>D": "th 不是 d：舌尖伸到牙齒中間，喉嚨震動。",
  "DH>Z": "th 不是 z：舌尖要伸出來放在牙齒中間。", "DH>L": "th 不是 l：舌尖放在牙齒中間，不是頂在牙齒後面。",
  "V>B": "v 不是 b：嘴唇不要閉起來，用上排牙齒碰下嘴唇。", "V>W": "v 不是 w：上排牙齒要碰到下嘴唇。",
  "V>F": "v 的喉嚨要震動，f 不震動。", "F>HH": "f 要用上排牙齒碰下嘴唇吹氣。",
  "R>L": "r 不是 l：舌尖不要碰到上面，往後捲。", "L>R": "l 不是 r：舌尖要頂住上排牙齒後面。",
  "N>NG": "字尾的 n 要收在舌尖（頂住牙齒後面），不是「ㄥ」。", "NG>N": "ng 要用舌頭後面收，像「ㄥ」，不是舌尖。",
  "N>L": "n 的聲音要從鼻子出來，捏著鼻子念會念不出來就對了。", "L>N": "l 的聲音從嘴巴出來，不是鼻子。",
  "IY>IH": "這裡要念長的 i：嘴角拉開像微笑，拉長一點。", "IH>IY": "這裡是短的 ɪ：放鬆、短一點，不要拉成「ㄧ～」。",
  "AE>EH": "æ 嘴巴要張得更大，嘴角往兩邊拉。", "EH>AE": "ɛ 嘴巴不要張那麼大，像短的「ㄝ」。",
  "AE>AA": "æ 不是「ㄚ」：嘴角要往兩邊拉開。", "AA>AE": "ɑ 嘴巴張大、舌頭放低，像「ㄚ」。",
  "UW>UH": "這裡要念長的 u：嘴唇嘟圓往前，拉長一點。", "UH>UW": "這裡是短的 ʊ：放鬆、短一點。",
  "Z>S": "z 的喉嚨要震動（摸著喉嚨念，會感覺到震動）。", "S>Z": "s 不出聲，只有氣。",
  "S>SH": "s 舌尖在牙齒後面，嘴唇不要嘟。", "SH>S": "sh 嘴唇要微微嘟起，像「噓」。",
  "AO>OW": "ɔ 是張開的「ㄛ」，不要滑到「ㄨ」。", "OW>AO": "o 要從「ㄛ」滑到「ㄨ」，嘴唇慢慢收圓。",
  "EY>EH": "e 要從「ㄝ」滑到「ㄧ」，不要只念「ㄝ」。", "AY>AA": "aɪ 要從「ㄚ」滑到「ㄧ」。",
  "AW>AO": "aʊ 要從「ㄚ」滑到「ㄨ」。", "ER>AH": "ɝ 要捲舌。", "ER>AA": "ɝ 要捲舌，不是「ㄚ」。",
  "AH>AA": "ʌ 嘴巴不要張那麼大，短短的「ㄜ」。", "W>V": "w 嘴唇嘟圓，牙齒不要碰嘴唇。",
  "M>N": "m 要把雙唇閉起來。", "JH>ZH": "dʒ 開頭要先頂一下，像 j。", "CH>SH": "tʃ 開頭要先頂一下，像「ㄑ」。",
};

/* ---------- 字母和音對起來：讓畫面可以說「think 的 th」 ---------- */
const SPELL = {
  AA:"a o au aw ah al",AE:"a ai au",AH:"u o a e i ou oo y io",AO:"o a au aw ou oa al augh ough",AW:"ou ow ough",AY:"i y ie igh ai ey uy eye ye",
  EH:"e ea a ai ie ue",ER:"er ir ur or ear ar our yr re r",EY:"a ai ay ei ey ea eigh e",IH:"i y e ui a ee",IY:"e ee ea y ie ei i ey eo",
  OW:"o oa ow oe ough ou eau",OY:"oi oy",UH:"oo u ou o",UW:"oo u ew ue o ou ui eu wo",
  B:"b bb",CH:"ch tch t c",D:"d dd ed",DH:"th",F:"f ff ph gh",G:"g gg gu gh",HH:"h wh",JH:"j g ge dg dge gi",K:"k c ck ch q cc kk",
  L:"l ll le",M:"m mm mb mn",N:"n nn kn gn",NG:"ng n",P:"p pp",R:"r rr wr rh",S:"s ss c ce sc se",SH:"sh ti ci s ch ss ssi si",
  T:"t tt ed th",TH:"th",V:"v f ve",W:"w wh u o",Y:"y i j u",Z:"z s zz se ze x ss",ZH:"s si g ge z",
};
const SP = Object.fromEntries(Object.entries(SPELL).map(([k, v]) => [k, new Set(v.split(" "))]));
const SILENT = new Set(["e", "h", "u", "w", "b", "k", "l", "g", "t", "'", "-", "."]);
/* 回傳每個音對到的字母範圍 [[a,b],...]（b 不含） */
export function letterMap(word, phones) {
  const w = word.toLowerCase(), n = w.length, m = phones.length;
  const INF = 1e9, C = Array.from({length: n + 1}, () => new Float64Array(m + 1).fill(INF)), BK = Array.from({length: n + 1}, () => new Array(m + 1));
  C[0][0] = 0;
  for (let i = 0; i <= n; i++) for (let j = 0; j <= m; j++) {
    const c = C[i][j]; if (c >= INF) continue;
    if (i < n) { const v = c + (SILENT.has(w[i]) ? 0.6 : 2.5); if (v < C[i + 1][j]) { C[i + 1][j] = v; BK[i + 1][j] = [i, j]; } }  // 不發音的字母
    if (j < m) {
      const p = phones[j].replace(/\d/, "");
      for (let L = 1; L <= 4 && i + L <= n; L++) {
        const s = w.slice(i, i + L), ok = SP[p]?.has(s);
        const v = c + (ok ? 0.1 * L : L === 1 ? 2 : INF);
        if (v < C[i + L][j + 1]) { C[i + L][j + 1] = v; BK[i + L][j + 1] = [i, j]; }
      }
      // x 一個字母念兩個音（k s／g z）
      if (w[i] === "x" && j + 1 < m) {
        const a = phones[j].replace(/\d/, ""), b = phones[j + 1].replace(/\d/, "");
        if ((a === "K" && b === "S") || (a === "G" && b === "Z")) { const v = c + 0.2; if (v < C[i + 1][j + 2]) { C[i + 1][j + 2] = v; BK[i + 1][j + 2] = [i, j, "x"]; } }
      }
      const v2 = c + 3; if (v2 < C[i][j + 1]) { C[i][j + 1] = v2; BK[i][j + 1] = [i, j]; }  // 沒有對應字母的音
    }
  }
  const out = new Array(m).fill(null);
  let i = n, j = m;
  while (i > 0 || j > 0) {
    const b = BK[i][j]; if (!b) break;
    const [pi, pj, x] = b;
    if (x) { out[pj] = [pi, i]; out[pj + 1] = [pi, i]; }
    else if (pj < j) out[pj] = pi < i ? [pi, i] : null;
    i = pi; j = pj;
  }
  return out;
}

/* ---------- 斷字：和 tools/derive.py 的 key_of 同一套規則 ---------- */
export function keyOf(tok) {
  let k = tok.toLowerCase().replace(/[’‘]/g, "'").replace(/[^a-z0-9'.%$,\-]/g, "");
  return k.replace(/^[.,'\-]+|[.,'\-$]+$/g, "");
}
export function wordsOf(sentence, dict) {
  // 句號後面忘了空格的（Africa.The）也拆開；規則和 tools/derive.py 的 tokens() 一樣
  return sentence.replace(/([A-Za-z][.,!?])(?=[A-Za-z][a-z])/g, "$1 ").split(/\s+/).filter(Boolean).map(raw => {
    const key = keyOf(raw), p = key && dict[key];
    return {raw, key, pron: p ? p.split("|").map(v => v.split(" ")) : null};
  });
}

/* ---------- 引擎（背景執行緒） ---------- */
let worker = null, seq = 0;
const pend = new Map();
function call(type, data = {}, onProgress, transfer = []) {
  if (!worker) {
    worker = new Worker(new URL("./worker.js", import.meta.url), {type: "module"});
    worker.onmessage = ({data: m}) => {
      const p = pend.get(m.id); if (!p) return;
      if (m.progress != null) { p.onProgress?.(m.progress); return; }
      pend.delete(m.id);
      m.ok ? p.res(m.r) : p.rej(new Error(m.err));
    };
    worker.onerror = e => { for (const p of pend.values()) p.rej(new Error(e.message || "worker error")); pend.clear(); worker = null; };
  }
  const id = ++seq;
  return new Promise((res, rej) => { pend.set(id, {res, rej, onProgress}); worker.postMessage({id, type, ...data}, transfer); });
}
export const prefetch = () => call("prefetch");
export const isCached = () => call("cached");
export const loadModel = onProgress => call("load", {}, onProgress);
export function analyze(pcm, sr, words, full = true) {
  const x = pcm.slice(0);
  return call("analyze", {pcm: x, sr, words: words.map(w => ({pron: w.pron})), full}, null, [x.buffer]);
}

/* ---------- 聲音：錄音、原音片段、播放 ---------- */
let ctx = null;
export function audioCtx() {
  if (!ctx) ctx = new (window.AudioContext || window.webkitAudioContext)();
  if (ctx.state === "suspended") ctx.resume();
  return ctx;
}
const WORKLET = `class R extends AudioWorkletProcessor{process(i){const c=i[0]&&i[0][0];if(c)this.port.postMessage(c.slice(0));return true}}registerProcessor("earbud-rec",R)`;
const worklets = new WeakMap();  // 每個 AudioContext 要各自載一次
export const micSupported = () => !!(navigator.mediaDevices?.getUserMedia && (window.AudioWorkletNode || window.ScriptProcessorNode));

/* 開始錄音：回傳 {stop()}。onLevel(0–1) 每一小段呼叫一次，畫面畫音量。 */
/* 麥克風：每句錄完就關。試過整段跟讀一直開著（iPhone 就不會每句都問權限），
   但開著麥克風時 iPhone 會把播放切到聽筒、聲音變很小，原音聽不清楚，所以不這樣做。
   iPhone Safari 沒設「永遠允許」時每次開麥克風都會問；Safari 不告訴網頁有沒有問，所以看打開花多久：
   設了允許幾乎瞬間打開，跳出詢問要等人按，會超過 1.5 秒（micPrompted），網頁就教使用者設成允許。
   不開回音消除：開了 iPhone 會改用通話模式、把播放的聲音壓小；錄音時原音已經停了，不需要它。
   錄音用一個自己的 AudioContext，錄完就關掉：接過麥克風的 AudioContext 留著，iPhone 會一直停在
   通話模式（聲音從聽筒出來、變小）；播放用另一個，從來不接麥克風。
   設了允許，iPhone 打開麥克風也要切聲音模式、偶爾要將近一秒，所以超過 1.5 秒才算有跳出詢問。 */
let mic = null, prompted = false;
export const micPrompted = () => prompted;
async function getMic() {
  if (mic && mic.getAudioTracks().some(t => t.readyState === "live")) return mic;
  try { if (navigator.audioSession) navigator.audioSession.type = "auto"; } catch (e) {}
  const t0 = performance.now();
  const stream = await navigator.mediaDevices.getUserMedia({audio: {echoCancellation: false, noiseSuppression: true, autoGainControl: true, channelCount: 1}});
  prompted = performance.now() - t0 > 1500;
  mic = stream;
  stream.getAudioTracks().forEach(t => t.addEventListener("ended", () => { if (mic === stream) mic = null; }));
  return mic;
}
export function releaseMic() {
  if (!mic) return;
  mic.getTracks().forEach(t => t.stop());
  mic = null;
}
function backToSpeaker() {
  try { if (navigator.audioSession) navigator.audioSession.type = "playback"; } catch (e) {}
}
/* 錄音專用的 AudioContext；開不起來（例如 iPhone 不讓沒按按鈕就出聲）就退回共用的那個 */
// 測試用：網址加 ?rec=shared 就不開錄音專用的 AudioContext，錄音和播放共用一個（比較兩種做法在 iPhone 上的差別）；?rec=own 換回來
const sharedRec = () => { try { return localStorage.getItem("earbud.rec") === "shared"; } catch (e) { return false; } };
async function recCtx() {
  if (sharedRec()) return null;
  try {
    const rc = new (window.AudioContext || window.webkitAudioContext)();
    if (rc.state !== "running") await Promise.race([rc.resume(), new Promise(r => setTimeout(r, 400))]);
    if (rc.state === "running") return rc;
    rc.close().catch(() => {});
  } catch (e) {}
  return null;
}
/* 開始錄音：等聲音真的進來了才回傳（iPhone 打開麥克風後頭幾百毫秒是空的，
   畫面要等這時候才說「換你念」，不然一開口就念的前一兩個字會錄不到） */
export async function record(onLevel) {
  const shared = audioCtx();
  if (shared.state === "suspended") await shared.resume().catch(() => {});
  // 錄音用的 AudioContext 和麥克風同時準備，省一點時間
  const [stream, rc0] = await Promise.all([getMic(), recCtx()]);
  let rc = rc0;
  if (rc && rc.state !== "running") { await Promise.race([rc.resume(), new Promise(r => setTimeout(r, 300))]); if (rc.state !== "running") { rc.close().catch(() => {}); rc = null; } }
  const ac = rc || shared;
  const src = ac.createMediaStreamSource(stream);
  const chunks = [];
  let node, live = false, onLive;
  const liveP = new Promise(r => { onLive = r; });
  const onData = d => {
    // 麥克風剛打開的空白（全是 0）不算
    if (!live) { let m = 0; for (let i = 0; i < d.length; i++) m = Math.max(m, Math.abs(d[i])); if (m < 1e-5) return; live = true; onLive(); }
    chunks.push(d);
    let s = 0; for (let i = 0; i < d.length; i++) s += d[i] * d[i];
    onLevel?.(Math.min(1, Math.sqrt(s / d.length) * 7));
  };
  if (window.AudioWorkletNode) {
    if (!worklets.has(ac)) worklets.set(ac, ac.audioWorklet.addModule(URL.createObjectURL(new Blob([WORKLET], {type: "text/javascript"}))));
    await worklets.get(ac);
    node = new AudioWorkletNode(ac, "earbud-rec");
    node.port.onmessage = e => onData(e.data);
  } else {
    node = ac.createScriptProcessor(2048, 1, 1);
    node.onaudioprocess = e => onData(e.inputBuffer.getChannelData(0).slice(0));
  }
  const mute = ac.createGain(); mute.gain.value = 0;
  src.connect(node); node.connect(mute); mute.connect(ac.destination);
  await Promise.race([liveP, new Promise(r => setTimeout(r, 1500))]);
  const t0 = performance.now();
  return {
    stop() {
      try { src.disconnect(node); } catch (e) {}
      node.disconnect(); mute.disconnect();
      if (node.port) node.port.onmessage = null;
      const sr = ac.sampleRate;
      releaseMic();
      if (rc) rc.close().catch(() => {});
      // 讓 iPhone 的聲音切回喇叭
      backToSpeaker();
      const n = chunks.reduce((a, c) => a + c.length, 0), pcm = new Float32Array(n);
      let o = 0; for (const c of chunks) { pcm.set(c, o); o += c.length; }
      const buf = shared.createBuffer(1, Math.max(1, n), sr); buf.copyToChannel(pcm, 0);
      return {pcm, sr, buf, ms: performance.now() - t0};
    },
  };
}

/* 原音片段：/api/clip 轉來的 MP3，解碼成聲音 */
const clipCache = new Map();
export function refClip(show, date, t0, t1) {
  const k = `${show}/${date}/${t0}/${t1}`;
  if (!clipCache.has(k)) clipCache.set(k, (async () => {
    const r = await fetch(`api/clip?show=${show}&d=${date}&t0=${(+t0).toFixed(2)}&t1=${(+t1).toFixed(2)}`);
    if (!r.ok) throw new Error("clip " + r.status);
    const start = +r.headers.get("x-clip-start") || Math.max(0, t0 - .35);
    const ab = await r.arrayBuffer();
    const buf = await new Promise((res, rej) => audioCtx().decodeAudioData(ab, res, rej));
    const pcm = buf.getChannelData(0).slice(0);
    if (buf.numberOfChannels > 1) { const c1 = buf.getChannelData(1); for (let i = 0; i < pcm.length; i++) pcm[i] = (pcm[i] + c1[i]) / 2; }
    return {buf, pcm, sr: buf.sampleRate, start};
  })().catch(e => { clipCache.delete(k); throw e; }));
  return clipCache.get(k);
}

let playing = null;
export function playBuf(buf, from = 0, to = null, rate = 1) {
  stopBuf();
  const ac = audioCtx(), s = ac.createBufferSource();
  s.buffer = buf; s.playbackRate.value = rate; s.connect(ac.destination);
  const a = Math.max(0, from), d = to == null ? undefined : Math.max(.05, to - a);
  s.start(0, a, d);
  playing = s;
  return new Promise(res => { s.onended = () => { if (playing === s) playing = null; res(); }; });
}
export function stopBuf() { try { playing?.stop(); } catch (e) {} playing = null; }

/* ---------- 把分析結果整理成回饋 ---------- */
const med = a => { const b = a.filter(x => x > 0).sort((x, y) => x - y); return b.length ? b[b.length >> 1] : 0; };
const st = (f, ref) => 12 * Math.log2(f / ref);

/* 一個字從幾秒到幾秒（照強制對齊）；沒對到的回 null */
function spans(res, nWords) {
  const sp = new Array(nWords).fill(null);
  for (const p of res.phones) {
    if (p.f0 < 0) continue;
    const a = p.f0 * res.hop + res.off, b = (p.f1 + 1) * res.hop + res.off;
    const s = sp[p.w];
    sp[p.w] = s ? [Math.min(s[0], a), Math.max(s[1], b)] : [a, b];
  }
  // CTC 的音常常只亮一兩格，字的開頭往前、結尾往後各補一點，聽起來才完整
  return sp.map(s => s && [Math.max(0, s[0] - .06), s[1] + .08]);
}
function wordPitch(res, sp) {
  const ref = med(res.f0);
  return sp.map(s => {
    if (!s || !ref) return null;
    const a = Math.max(0, Math.floor((s[0] - res.off) / .01)), b = Math.ceil((s[1] - res.off) / .01);
    const m = med(Array.from(res.f0.slice(a, b)));
    return m ? st(m, ref) : null;
  });
}
function corr(x, y) {
  const n = x.length; if (n < 3) return null;
  const mx = x.reduce((a, b) => a + b) / n, my = y.reduce((a, b) => a + b) / n;
  let sxy = 0, sxx = 0, syy = 0;
  for (let i = 0; i < n; i++) { sxy += (x[i] - mx) * (y[i] - my); sxx += (x[i] - mx) ** 2; syy += (y[i] - my) ** 2; }
  return sxx && syy ? sxy / Math.sqrt(sxx * syy) : null;
}
/* 句尾往上還是往下：最後 0.45 秒有聲音的格子，音高的斜率（半音／秒） */
function endSlope(res, sp) {
  const last = [...sp].reverse().find(Boolean); if (!last) return null;
  const ref = med(res.f0); if (!ref) return null;
  const b = Math.min(res.f0.length, Math.ceil((last[1] - res.off) / .01)), a = Math.max(0, b - 45);
  const xs = [], ys = [];
  for (let k = a; k < b; k++) if (res.f0[k] > 0) { xs.push(k * .01); ys.push(st(res.f0[k], ref)); }
  if (xs.length < 8) return null;
  const n = xs.length, mx = xs.reduce((s, v) => s + v) / n, my = ys.reduce((s, v) => s + v) / n;
  let num = 0, den = 0; for (let i = 0; i < n; i++) { num += (xs[i] - mx) * (ys[i] - my); den += (xs[i] - mx) ** 2; }
  return den ? num / den * (xs[n - 1] - xs[0]) : null;  // 這段的總變化（半音）
}
/* 每個母音有多「重」：音量＋音高 */
function vowelWeight(res, p) {
  if (p.f0 < 0) return null;
  const a = p.f0 * 2, b = (p.f1 + 1) * 2 + 2, ref = med(res.f0) || 1;
  let e = -1e9, f = 0;
  for (let k = Math.max(0, a - 2); k < Math.min(res.db.length, b); k++) { e = Math.max(e, res.db[k]); if (res.f0[k] > 0) f = Math.max(f, st(res.f0[k], ref)); }
  return e + f * .6;
}

export const band = s => s >= 85 ? "great" : s >= 70 ? "good" : s >= 50 ? "ok" : "low";
export const verdict = s => s >= 90 ? "好清楚，像主播一樣！" : s >= 80 ? "念得很好！" : s >= 70 ? "不錯，再修一兩個地方就更好。" : s >= 55 ? "聽得懂，有幾個音要再練。" : "跟著原音慢慢再念一次。";

export function feedback(words, user, ref) {
  const nW = words.length;
  const uSp = spans(user, nW), rSp = ref ? spans(ref, nW) : null;
  // ---- 每個字、每個音 ----
  const W = words.map((w, i) => ({i, raw: w.raw, key: w.key, scored: !!w.pron, phones: [], score: null, sp: uSp[i], rsp: rSp?.[i] || null}));
  for (const p of user.phones) {
    const w = words[p.w], v = w.pron[user.pick[p.w]], ph = v[p.j];
    W[p.w].phones.push({p: p.p, stress: (ph.match(/\d/) || [""])[0], post: p.post, alt: p.alt, gap: p.gap, alts: p.alts, f0: p.f0, f1: p.f1});
  }
  for (const w of W) {
    if (!w.phones.length) continue;
    const letters = letterMap(w.key.replace(/[^a-z']/g, "") || w.key, w.phones.map(p => p.p));
    w.phones.forEach((p, j) => { p.lt = letters[j]; });
    w.kk = w.phones.map(p => (p.stress === "1" && w.phones.filter(q => VOWEL.test(q.p)).length > 1 ? "ˋ" : "") + kk(p.p, p.stress)).join("");
    // 字的分數：平均之外，最差的那個音也算進去（一個音念錯，這個字就不算念對）。
    // 模型是用大人的聲音訓練的，小朋友的聲音機率會偏低一點，所以先開 0.6 次方放寬
    const ss = w.phones.map(p => Math.pow(p.post, .6));
    w.score = Math.round(100 * (.4 * ss.reduce((a, b) => a + b, 0) / ss.length + .6 * Math.min(...ss)));
    w.phones.forEach((p, j) => { p.s = Math.round(100 * ss[j]); });
    const bad = w.phones.filter(p => p.post < .25);
    // 真的沒念：大部分音都是「沒念」最像，而且這個字對到的時間很短
    const len = w.sp ? w.sp[1] - w.sp[0] : 0;
    w.omit = bad.length >= Math.max(1, w.phones.length * .7) && w.phones.filter(p => p.alt === "-").length >= w.phones.length / 2 && len < .14 + .02 * w.phones.length;
    w.mumble = !w.omit && bad.length >= Math.max(2, w.phones.length * .6);
  }
  const S = W.filter(w => w.scored && w.phones.length);
  const nPh = S.reduce((a, w) => a + w.phones.length, 0) || 1;
  const pron = Math.round(S.reduce((a, w) => a + w.score * w.phones.length, 0) / nPh);
  const omitted = S.filter(w => w.omit);
  const complete = Math.round(100 * (1 - omitted.length / (S.length || 1)));

  // ---- 時間：語速、停頓 ----
  const firstU = uSp.find(Boolean), lastU = [...uSp].reverse().find(Boolean);
  const uDur = firstU && lastU ? lastU[1] - firstU[0] : 0;
  let rDur = 0, ratio = null;
  if (rSp) { const a = rSp.find(Boolean), b = [...rSp].reverse().find(Boolean); rDur = a && b ? b[1] - a[0] : 0; if (rDur > .5 && uDur > .3) ratio = uDur / rDur; }
  const pauses = [];
  for (let i = 0; i + 1 < nW; i++) {
    const a = uSp[i], b = uSp.slice(i + 1).find(Boolean);
    if (!a || !b) continue;
    const g = b[0] - a[1];
    const rg = rSp && rSp[i] && rSp[i + 1] ? Math.max(0, rSp[i + 1][0] - rSp[i][1]) : 0;
    if (g > .5 && g > rg + .3 && !omitted.includes(W[i + 1])) pauses.push({after: i, gap: +g.toFixed(1)});
  }
  let flu = 100 - pauses.length * 12;
  if (ratio != null) { if (ratio > 1.3) flu -= (ratio - 1.3) * 90; if (ratio < .75) flu -= (.75 - ratio) * 120; }
  flu = Math.max(0, Math.min(100, Math.round(flu)));

  // ---- 語調：每個字的音高高低，和原音比走勢 ----
  let into = null, endU = null, endR = null, wp = null, rise = false;
  if (ref) {
    const pu = wordPitch(user, uSp), pr = wordPitch(ref, rSp);
    const xs = [], ys = [];
    pu.forEach((v, i) => { if (v != null && pr[i] != null && S.includes(W[i]) && !W[i].omit) { xs.push(v); ys.push(pr[i]); } });
    const c = corr(xs, ys);
    endU = endSlope(user, uSp); endR = endSlope(ref, rSp);
    if (c != null) {
      into = 62 + 38 * c;
      // 只抓一種有把握的：直述句（句號、驚嘆號結尾）原音句尾往下，你的明顯往上揚，聽起來像問句
      const stmt = /[.!]["”']?$/.test(words[words.length - 1]?.raw || "");
      if (stmt && endU != null && endR != null && endR < -1 && endU > 2.5) { into -= 15; rise = true; }
      into = Math.max(0, Math.min(100, Math.round(into)));
    }
    wp = {u: pu, r: pr, rise};
  }

  // ---- 重音：兩個音節以上的字，最重的母音是不是字典上的重音（原音也要同意才說） ----
  const stress = [];
  for (const w of S) {
    const vs = w.phones.map((p, j) => [p, j]).filter(([p]) => VOWEL.test(p.p));
    if (vs.length < 2 || w.omit || w.score < 50) continue;
    const want = vs.findIndex(([p]) => p.stress === "1"); if (want < 0) continue;
    const uw = vs.map(([p]) => vowelWeight(user, p));
    if (uw.some(x => x == null)) continue;
    const top = uw.indexOf(Math.max(...uw));
    if (top === want || uw[top] - uw[want] < 3) continue;
    if (ref) {
      const rr = ref.phones.filter(p => p.w === w.i && VOWEL.test(p.p)).map(p => vowelWeight(ref, p));
      if (rr.length !== vs.length || rr.some(x => x == null) || rr.indexOf(Math.max(...rr)) !== want) continue;
    }
    stress.push({w, want: vs[want][1], got: vs[top][1]});
  }

  // ---- 要注意的地方：照嚴重程度排，最多 4 個 ----
  const issues = [];
  for (const w of omitted) issues.push({k: "omit", w, sev: 3});
  for (const w of S) if (w.mumble) issues.push({k: "mumble", w, sev: 2.8});
  for (const w of S) {
    if (w.omit || w.mumble) continue;
    for (const [j, p] of w.phones.entries()) {
      if (p.post >= .5) continue;
      const heard = p.alt;
      const sev = p.post < .2 ? 2 + (p.gap > 2 ? .5 : 0) : 1;
      issues.push({k: heard === "-" ? "drop" : p.post < .2 ? "sub" : "weak", w, j, p, heard, sev: sev + (1 - p.post) * .3});
    }
  }
  for (const e of user.epi || []) if (W[e.w]?.phones.length && !W[e.w].omit) issues.push({k: "epi", w: W[e.w], sev: 1.4 + Math.min(1, e.gain / 4)});
  for (const s of stress) issues.push({k: "stress", w: s.w, j: s.want, got: s.got, sev: 1.2});
  issues.sort((a, b) => b.sev - a.sev);
  // 同一個字只留最嚴重的一個
  const seen = new Set(), top = [];
  for (const it of issues) { if (seen.has(it.w.i)) continue; seen.add(it.w.i); top.push(it); }

  const total = Math.round((into != null ? .65 * pron + .2 * flu + .15 * into : .75 * pron + .25 * flu) * (.4 + .6 * complete / 100));
  return {
    total, pron, flu, into, complete, words: W, issues: top, allIssues: issues, pauses, ratio, uDur, rDur, endU, endR, wp,
    uSp, rSp, user, ref,
  };
}

/* 一個問題寫成一句話：{title, body}（title 可以含 <b>） */
const esc = s => String(s).replace(/[&<>"]/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;"}[c]));
export function letters(w, j) {
  const p = w.phones[j], lt = p?.lt, word = w.key.replace(/[^a-z']/g, "") || w.key;
  if (!lt) return null;
  return word.slice(lt[0], lt[1]);
}
export function hiWord(w, js) {
  const word = w.key.replace(/[^a-z']/g, "") || w.key, mark = new Array(word.length).fill(false);
  for (const j of js) { const lt = w.phones[j]?.lt; if (lt) for (let k = lt[0]; k < lt[1]; k++) mark[k] = true; }
  return [...word].map((c, k) => mark[k] ? `<u>${esc(c)}</u>` : esc(c)).join("");
}
export function describe(it) {
  const w = it.w;
  if (it.k === "omit") return {title: `漏念了 <b>${esc(w.key)}</b>`, body: "這個字幾乎沒有聽到，先聽原音，再跟著念一次。"};
  if (it.k === "mumble") return {title: `<b>${esc(w.key)}</b> 念得不太清楚`, body: `好幾個音都聽不出來。先聽原音 /${esc(w.kk)}/，一個音一個音慢慢念。`};
  if (it.k === "epi") return {title: `<b>${esc(w.key)}</b> 後面多了一個「ㄜ」`, body: "字尾的子音輕輕收住就好，不要再加一個母音。"};
  if (it.k === "stress") {
    const p = w.phones[it.j], lt = letters(w, it.j);
    return {title: `<b>${hiWord(w, [it.j])}</b> 的重音放錯了`, body: `重音在 ${lt ? `「${esc(lt)}」` : `/${kk(p.p, p.stress)}/`} 這個音節，那裡要念得比較大聲、比較高。`};
  }
  const p = w.phones[it.j], lt = letters(w, it.j), sym = `/${kk(p.p, p.stress)}/`;
  const name = lt ? `「${esc(lt)}」${sym}` : sym;
  const last = it.j === w.phones.length - 1 && !VOWEL.test(p.p);
  if (it.k === "drop") return {title: `<b>${hiWord(w, [it.j])}</b> 的 ${name} 沒念出來`, body: (last ? "字尾的音也要念出來。" : "") + (TIP[p.p] || "")};
  if (it.k === "sub") {
    const h = it.heard, mix = MIX[`${p.p}>${h}`];
    return {title: `<b>${hiWord(w, [it.j])}</b> 的 ${name} 聽起來像 /${kk(h, "1")}/`, body: mix || TIP[p.p] || ""};
  }
  return {title: `<b>${hiWord(w, [it.j])}</b> 的 ${name} 不太清楚`, body: TIP[p.p] || ""};
}
export {TIP};
