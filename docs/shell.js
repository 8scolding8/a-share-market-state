/* 九页共用的外壳：侧栏（选中底块、收成窄栏、气泡）、更新面板、搜索。页面结构见 mstate/site/shell.py，样式见 style.css「外壳」。
   没有这段脚本时侧栏照样能点、能看，只是没有搜索和更新面板。ES2017，无依赖。 */
(function () {
  "use strict";
  var doc = document.documentElement, U = window.__MSU || {}, say = U.say || function () {}, me = document.currentScript;
  var $ = function (id) { return document.getElementById(id); }, all = function (s, r) { return Array.prototype.slice.call((r || document).querySelectorAll(s)); };
  var reduce = window.matchMedia ? window.matchMedia("(prefers-reduced-motion: reduce)") : { matches: false };
  function make(tag, cls, text) { var e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; }
  function icon(n, c) { var s = document.createElementNS("http://www.w3.org/2000/svg", "svg"), u = document.createElementNS("http://www.w3.org/2000/svg", "use"); s.setAttribute("class", "ic" + (c ? " " + c : "")); s.setAttribute("aria-hidden", "true"); u.setAttribute("href", "#i-" + n); s.appendChild(u); return s; }
  function md(d) { return String(d).slice(5, 10); }

  // ---------------------------------------------------------------- 侧栏：选中底块滑过去；收成窄栏，记在 localStorage 的 hx-rail
  var side = $("hx-side"), nav = side && side.querySelector(".hx-nav"), pill = $("hx-pill"), railB = $("hx-rail"), group = nav && nav.querySelector("details");
  function isRail() { return parseFloat(getComputedStyle(doc).getPropertyValue("--side")) < 100; }
  function placePill(still) {
    if (!nav || !pill) return;
    var a = all('a[aria-current="page"]', nav).filter(function (x) { return x.offsetParent !== null || x.getClientRects().length; })[0];
    if (!a) { nav.classList.remove("has-pill"); return; }   // 市场状态收起来时：选中的那一条不在眼前，底块也不画
    var r = a.getBoundingClientRect(), n = nav.getBoundingClientRect(), first = !nav.classList.contains("has-pill");
    pill.classList.toggle("now", !!still || first || reduce.matches);
    pill.style.setProperty("--py", Math.round(r.top - n.top) + "px");
    pill.style.height = Math.round(r.height) + "px";
    pill.style.left = a.closest(".hx-tree") ? "42px" : "";
    nav.classList.add("has-pill");
  }
  function railText() {
    var on = isRail();
    if (railB) { railB.setAttribute("aria-pressed", String(on)); railB.setAttribute("aria-label", on ? "展开侧栏" : "收成窄栏"); railB.title = on ? "展开侧栏" : "收成窄栏"; }
  }
  if (side) {
    railB.addEventListener("click", function () {
      var on = !isRail(), end = 0;
      doc.setAttribute("data-rail", on ? "1" : "0");
      try { localStorage.setItem("hx-rail", on ? "1" : "0"); } catch (e) { /* 无痕窗口存不下：只管这一次 */ }
      railText(); hideTip(); nav.classList.remove("has-pill");
      say(on ? "侧栏已收成窄栏" : "侧栏已展开");
      // 宽度到位以后再摆底块、让图按新的正文宽重画
      var done = function () { if (end) return; end = 1; placePill(true); window.dispatchEvent(new Event("resize")); };
      side.addEventListener("transitionend", function f(e) { if (e.target === side && e.propertyName === "width") { side.removeEventListener("transitionend", f); done(); } });
      setTimeout(done, reduce.matches ? 0 : 300);
    });
    if (group) group.addEventListener("toggle", function () { placePill(true); });
    window.addEventListener("ms:view", function () { placePill(false); });
    var rz = 0;
    window.addEventListener("resize", function () { clearTimeout(rz); rz = setTimeout(function () { railText(); placePill(true); }, 80); }, { passive: true });
    railText(); placePill(true);
  }

  // 小金鱼和三步教程（docs/fish.js）：首屏用不到，页面都读完、空下来才读。没读到时「怎么看」照样打开全部说明
  var fishJs = me && me.getAttribute("data-fish");
  if (fishJs) {
    var getFish = function () { var s = document.createElement("script"); s.src = fishJs; document.head.appendChild(s); };
    var soon = function () { if (window.requestIdleCallback) window.requestIdleCallback(getFish, { timeout: 1500 }); else setTimeout(getFish, 400); };
    if (document.readyState === "complete") soon(); else window.addEventListener("load", soon);
  }

  // 窄栏的气泡：第一个等 400 毫秒，350 毫秒内再指下一个立刻出
  var tip = $("hx-tipbox"), tipT = 0, warm = 0, tipOn = false;
  function showTip(el) {
    if (!tip || !isRail() || !el.dataset.tip) return;
    clearTimeout(tipT);
    var quick = Date.now() - warm < 350, run = function () {
      var r = el.getBoundingClientRect();
      tip.textContent = ""; tip.appendChild(make("b", "", el.dataset.tip));
      if (el.dataset.tipv) tip.appendChild(make("span", "", el.dataset.tipv));
      tip.hidden = false; tip.classList.toggle("now", quick); tip.classList.add("pre");
      tip.style.left = side.getBoundingClientRect().right + 8 + "px";
      tip.style.top = Math.min(Math.max(r.top + r.height / 2 - tip.offsetHeight / 2, 8), window.innerHeight - tip.offsetHeight - 8) + "px";
      void tip.offsetWidth; tip.classList.remove("pre"); tipOn = true;
    };
    if (quick) run(); else tipT = setTimeout(run, 400);
  }
  function hideTip() { clearTimeout(tipT); if (tipOn) warm = Date.now(); tipOn = false; if (tip) tip.hidden = true; }
  if (side) {
    side.addEventListener("pointerover", function (e) { var a = e.target.closest("[data-tip]"); if (a && e.pointerType === "mouse") showTip(a); });
    side.addEventListener("pointerout", function (e) { var a = e.target.closest("[data-tip]"); if (a && !a.contains(e.relatedTarget)) hideTip(); });
    side.addEventListener("focusin", function (e) { var a = e.target.closest("[data-tip]"); if (a && a.matches(":focus-visible")) { warm = Date.now(); showTip(a); } });
    side.addEventListener("focusout", hideTip);
    side.addEventListener("click", hideTip);
    window.addEventListener("keydown", function (e) { if (e.key === "Escape") hideTip(); });
  }

  // ---------------------------------------------------------------- 数据更新：这一版是哪次更新做出来的（建站时写进页面），可按实际耗时回放
  // 更新程序另外放出状态文件时（config/ops.toml 的 [page]，默认不开），才知道「正在更新、没抓完、没过检查」；没有它时只能算出「该有新数据了还没有」
  var R = null, S = null, mode = "ok";
  try { R = JSON.parse($("update-data").textContent); } catch (e) { R = null; }
  var updB = $("hx-upd"), panel = $("hx-panel"), note = $("hx-note"), NAMES = ["定日期", "抓数据", "计算", "检查", "提交", "上线"];
  function bj() { return new Date(Date.now() + 288e5).toISOString().slice(0, 16).replace("T", " "); }   // 北京时间，形如 2026-12-29 18:41
  function dur(s) { s = Math.round(s); return s >= 60 ? Math.floor(s / 60) + " 分 " + s % 60 + " 秒" : s + " 秒"; }
  function secs(a, b) { return (Date.parse(b.replace(" ", "T") + "Z") - Date.parse(a.replace(" ", "T") + "Z")) / 1000; }
  function overdue(now) { return (R.next || []).filter(function (d) { return now >= d + " " + R.late_after; }); }   // 过了当天最后一次更新还没有的交易日
  function isDay(x) { return typeof x === "string" && /^\d{4}-\d\d-\d\d$/.test(x); }
  function isAt(x) { return typeof x === "string" && /^\d{4}-\d\d-\d\d \d\d[:]\d\d$/.test(x); }
  // 状态文件里的话只在说得通时才信：目标比这一版新、写的时间不离谱；「正在更新」超过两小时没有动静就当它断了
  function pick(st) {
    if (!st || st.v !== 1 || !isDay(st.to) || !isAt(st.at)) return null;
    var now = bj(), age = secs(st.at, now);
    if (st.state === "ok") return st.to >= R.to && isAt(st.live) ? st : null;
    if (st.to <= R.to || age < -600) return null;
    if (st.state === "run") return age < 7200 && st.step >= 1 && st.step <= 6 ? st : null;
    return /^(fail|back|stop)$/.test(st.state) ? st : null;
  }
  function decide() {
    var late = overdue(bj());
    if (S && S.state === "ok") mode = S.to > R.to ? "newer" : "ok";
    else if (S && S.state === "run") mode = "run";
    else if (S && (S.state === "back" || S.state === "stop" || !late.length || late[late.length - 1] <= S.to)) mode = S.state;
    else mode = late.length ? "stale" : "ok";
    return late;
  }
  function words(late) {
    var last = md(R.to), to = S ? md(S.to) : late.length ? md(late[0]) : "";
    return {
      run: ["正在更新到 " + to, "现在看的是 " + last + "，照常能看", "pending", "run"],
      fail: ["能看，还没有 " + to, "数据没抓完 · " + (S && S.next ? "下一次 " + S.next : "今天不再试了"), "alert", ""],
      back: ["能看，停在 " + last, to + " 没过检查 · 要人处理", "alert", ""],
      stop: ["能看，停在 " + last, to + " 没更新成 · 要人处理", "alert", ""],
      stale: ["能看，晚了 " + late.length + " 个交易日", "停在 " + last + " · " + to + (late.length > 1 ? " 起还没有新数据" : " 还没有新数据"), "alert", ""],
      newer: ["能看，网站上已经有 " + to, "刷新一下就能看到", "calendar", "run"]
    }[mode];
  }
  function draw() {
    var late = decide(), w = words(late), bad = /^(fail|back|stop|stale)$/.test(mode), t = $("hx-upd-t"), dm = updB.querySelector(".hx-dm");
    if (note) {
      note.hidden = !w; note.textContent = "";
      if (w) {
        note.className = "hx-note" + (w[3] ? " " + w[3] : "");
        var p = make("p"), b = make("button", "", mode === "newer" ? "刷新" : "看过程");
        p.appendChild(make("b", "", w[0])); p.appendChild(document.createTextNode(" ")); p.appendChild(make("span", "", w[1]));
        b.type = "button"; b.addEventListener("click", function (e) { if (mode === "newer") location.reload(); else openPanel(b, !e.detail); });
        note.appendChild(icon(w[2])); note.appendChild(p); note.appendChild(b);
      }
    }
    dm.className = "hx-dm" + (mode === "run" ? " run" : bad ? " bad" : "");
    t.textContent = mode === "run" ? "正在更新 " : bad ? "停在 " : "数据到 ";
    t.appendChild(make("b", "", md(mode === "run" ? S.to : R.to)));
    if (!bad && mode !== "run") t.appendChild(make("span", "w", " · " + R.test.ok + " / " + R.test.n + " 项通过"));
    if (panel && !panel.hidden) { if (playing) stop(); idle(); }
  }

  // 点阵画：左边是网站现在这一版，右边是正在做的新一版，水面 = 做完多少；退回时反向流、换荧光黄
  var cv = $("hx-cv"), g2 = cv && cv.getContext("2d"), C = {};
  ["ink", "ink-3", "main", "hot"].forEach(function (k) { C[k] = getComputedStyle(doc).getPropertyValue("--" + k).trim(); });
  function stage(o) {
    if (!g2) return;
    var W = 424, H = 150, r = Math.min(window.devicePixelRatio || 1, 2), i, j;
    if (cv.width !== W * r) { cv.width = W * r; cv.height = H * r; }
    g2.setTransform(r, 0, 0, r, 0, 0); g2.clearRect(0, 0, W, H);
    var dot = function (x, y, a, c, s) { g2.globalAlpha = a; g2.fillStyle = c; g2.fillRect(x - s / 2, y - s / 2, s, s); };
    var rnd = function (x, y) { var v = Math.sin(x * 12.9898 + y * 78.233) * 43758.5453; return v - Math.floor(v); };   // 固定的散布，每次画都一样
    for (i = 0; i < 90; i++) dot(rnd(i, 1) * W, rnd(i, 2) * H, 0.05 + rnd(i, 3) * 0.13, C.ink, 1.5);
    var cyl = function (cx, lv, c, on) {
      var rx = 38, ry = 9, y0 = 56, y1 = 112, x, y;
      g2.globalAlpha = on ? 0.95 : 0.5; g2.strokeStyle = c; g2.lineWidth = 1.1;
      g2.beginPath(); g2.ellipse(cx, y0, rx, ry, 0, 0, 7); g2.stroke();
      g2.beginPath(); g2.moveTo(cx - rx, y0); g2.lineTo(cx - rx, y1); g2.ellipse(cx, y1, rx, ry, 0, Math.PI, 0, true); g2.lineTo(cx + rx, y0); g2.stroke();
      var s = y1 - lv * (y1 - y0 - 4);
      if (lv > 0.01) for (y = y0; y < y1 + ry; y += 3.6) for (x = cx - rx + 3; x < cx + rx - 1; x += 3.6) {
        var k = Math.sqrt(1 - Math.pow((x - cx) / rx, 2)) * ry;
        if (y > s - k * 0.5 && y < y1 + k - 2) dot(x, y, (on ? 0.5 : 0.26) + rnd(x, y) * 0.42, c, 1.7);
      }
    };
    cyl(80, 1, C.ink, !o.done); cyl(W - 80, o.r, o.c, o.r > 0.01);
    for (i = 0; i < 46; i++) {
      var t = i / 45, x = 100 + t * 224, y = 44 - Math.sin(t * Math.PI) * 24, still = o.flow == null;
      var ph = still ? 0 : (((o.back ? 1 - t : t) * 3 - o.flow) % 1 + 1) % 1, a = still ? 0.2 : ph > 0.62 ? 0.95 : 0.22;
      for (j = 0; j < 3; j++) dot(x, y + (j - 1) * 3.6 * (0.5 + rnd(i, j)), a * (0.5 + rnd(i, j + 5) * 0.5), still ? C["ink-3"] : o.c, 1.7);
    }
    g2.globalAlpha = 1;
  }
  // f：正在做第几步（0 起，6 = 全做完）；k：这一步做了多少；how：run 正在做 / est 正在做但进度是按上次耗时估的 / bad 停住 / back 没过已退回；to：做到哪天
  function steps(f, k, how, to, typed) {
    var fact = ["到 " + md(to), dur(R.collect.s), dur(R.calc.s), dur(R.test.s), R.files + " 个文件", S && S.state === "ok" && S.to === R.to ? S.live.slice(11) + " 核对一致" : "你看到的就是这一版"];
    var ol = $("hx-steps"); ol.textContent = "";
    NAMES.forEach(function (n, i) {
      var st = i < f ? "done" : i > f ? "todo" : how === "run" || how === "est" ? "run" : "bad", live = how === "run" || (how !== "est" && how !== "bad" && how !== "back");
      var li = make("li", st), head = make("div");
      li.appendChild(make("i", "hx-dm" + (st === "run" ? " run" : st === "bad" ? " bad" : st === "todo" ? " off" : ""))); li.firstChild.setAttribute("aria-hidden", "true");
      head.appendChild(make("span", "n", n));
      // 正在更新时，前面几步这一次花了多久还不知道，只写做完了；耗时只在说上一次完整记录时写
      head.appendChild(make("span", "s", i > f ? "" : i < f ? (live || i === 0 ? fact[i] : "做完了") : how === "back" ? "没过，已退回" : how === "bad" ? (S && S.state === "stop" ? "停在这一步" : "没抓完") : "正在做"));
      li.appendChild(head);
      if (i === f && f >= 1 && f <= 3) {
        var ty = "", ct = "", z;
        if (f === 1) { ty = "补 " + md(to) + " 这一天的行情和财务"; ct = how === "run" ? "接口 " + Math.round(R.collect.calls * k) + " / " + R.collect.calls + " 次" : ""; }
        if (f === 2) { var e = k * R.calc.s, a = 0, j = 0; while (j < R.calc.sub.length - 1 && a + R.calc.sub[j][1] < e) a += R.calc.sub[j++][1]; if (how === "run") { ty = R.calc.sub[j][0]; ct = "第 " + (j + 1) + " / " + R.calc.sub.length + " 项"; } else ty = "指标、市场状态和网页"; }
        if (f === 3) { z = Math.min(R.test.n - 1, Math.floor(k * R.test.n)); ty = how === "run" ? R.test.items[z][0] : how === "back" ? (S && S.what) || "有一项没过" : R.test.n + " 项检查"; ct = how === "run" ? z + 1 + " / " + R.test.n + " 项" : how === "back" && S && S.ok != null ? S.ok + " / " + S.n + " 项通过" : ""; }
        if (how === "est") ct = "约 " + Math.round(k * 100) + "% · 按上次耗时估";
        var more = make("div", "hx-more2"), bar;
        more.appendChild(make("div", "ty", typed == null ? ty : ty.slice(0, Math.ceil(ty.length * typed))));
        if (ct) { bar = make("div", "hx-pb"); bar.appendChild(make("span", "", ct)); if (how !== "back") { bar.appendChild(make("i")); bar.lastChild.style.setProperty("--w", (k * 100).toFixed(1) + "%"); } more.appendChild(bar); }
        li.appendChild(more);
      }
      ol.appendChild(li);
    });
  }
  function head(day, em, cls, rest) { $("hx-pd1").textContent = md(day); var p = $("hx-ps"); p.textContent = ""; if (em) p.appendChild(make("em", cls, em)); p.appendChild(document.createTextNode(rest)); }
  function mid(a, b) { var p = $("hx-ct"); p.textContent = a; p.appendChild(make("b", "", b)); }
  var raf = 0, playing = false;
  // 不在回放时的样子：正常 = 上一次完整记录；其余按状态文件写到哪就画到哪
  function idle() {
    var K = R.collect.s + R.calc.s + R.test.s, base = [0, 0, R.collect.s, R.collect.s + R.calc.s, K, K], now = bj(), late = overdue(now);
    var span = [40, R.collect.s, R.calc.s, R.test.s, 60, 120], f, k, p, to;
    if (mode === "ok" || mode === "newer" || mode === "stale") {
      steps(6, 0, "ok", R.to);
      head(R.to, R.test.ok + " / " + R.test.n, "", " 项检查通过");
      $("hx-c0").textContent = "上一版 " + md(R.frm); $("hx-c1").textContent = "这一版 " + md(R.to);
      mid("已上线", S && S.state === "ok" && S.to === R.to ? S.live.slice(11) : md(R.to));
      $("hx-try").textContent = mode === "stale" ? "上一次完整的更新 · 之后 " + late.length + " 个交易日还没有" : R.start.slice(5) + " 开始，" + R.end + " 做完" + (R.tries.length > 1 ? " · 试了 " + R.tries.length + " 次" : "");
      $("hx-play").hidden = false;
      stage({ r: 1, c: C.ink, done: true });
      return;
    }
    to = S.to; f = Math.max(0, Math.min(5, (S.step || 1) - 1)); $("hx-play").hidden = true;
    k = mode === "run" ? Math.min(0.95, Math.max(0.02, secs(S.step_at || S.at, now) / span[f])) : 0;   // 估的进度封顶 95%：没报做完就不画满
    p = mode === "back" ? 0.35 : Math.min(0.97, (base[f] + (f >= 1 && f <= 3 ? k * span[f] : 0)) / K);
    steps(f, k, mode === "run" ? "est" : mode === "back" ? "back" : "bad", to);
    head(to, mode === "run" ? "第 " + (f + 1) + " 步" : mode === "back" ? "没过检查" : mode === "stop" ? "没更新成" : "没抓完", mode === "run" ? "run" : "bad", mode === "run" ? " 共 6 步" : " 网站仍是 " + md(R.to));
    $("hx-c0").textContent = "网站 " + md(R.to); $("hx-c1").textContent = "新的 " + md(to);
    if (mode === "run") mid(NAMES[f], "约 " + Math.round(p * 100) + "%"); else mid(mode === "back" ? "退回" : "停住", mode === "back" ? md(R.to) : NAMES[f]);
    $("hx-try").textContent = (S.start ? S.start + " 开始" : "") + (mode === "fail" ? " · " + (S.next ? "下一次 " + S.next : "今天不再试了") : mode === "run" ? "" : " · 要人处理");
    stage({ r: p, c: mode === "run" ? C.main : C.hot, flow: 0.4, back: mode === "back" });
  }
  function stop() { cancelAnimationFrame(raf); playing = false; $("hx-play").classList.remove("on"); $("hx-play-t").textContent = "回放这一次"; idle(); }
  function play() {
    playing = true; $("hx-play").classList.add("on"); $("hx-play-t").textContent = "停"; $("hx-try").textContent = "回放 · 比实际快 100 倍";
    $("hx-c0").textContent = "网站 " + md(R.frm);
    var D = [40, R.collect.s, R.calc.s, R.test.s, 40, 60], K = D[1] + D[2] + D[3], sum = K + 140, t0 = 0, lf = -1, ts = 0;
    (function tick(now) {
      if (!playing) return;
      if (!t0) t0 = now || performance.now();
      var e = ((now || t0) - t0) / 10, f = 0, a = 0;
      if (e >= sum) { stop(); return; }
      while (a + D[f] < e) a += D[f++];
      if (f !== lf) { lf = f; ts = e; }
      var k = (e - a) / D[f], p = Math.min(1, Math.max(0, (e - 40) / K));
      steps(f, k, "run", R.to, reduce.matches ? null : Math.min(1, (e - ts) / 60));
      head(R.to, "第 " + (f + 1) + " 步", "run", " 共 6 步"); $("hx-c1").textContent = "新的 " + md(R.to); mid(NAMES[f], Math.round(p * 100) + "%");
      stage({ r: p, c: C.main, flow: reduce.matches ? 0.4 : e / 90 });
      raf = requestAnimationFrame(tick);
    })();
  }
  var opener = null;
  function openPanel(b, quick) {
    if (!panel || !R) return;
    opener = b; panel.hidden = false; idle();
    if (window.innerWidth > 960) {
      var r = updB.getBoundingClientRect();
      panel.style.left = "auto"; panel.style.right = Math.max(12, doc.clientWidth - r.right) + "px"; panel.style.top = r.bottom + window.scrollY + 8 + "px"; panel.style.setProperty("--ox", 440 - r.width / 2 + "px");
      if (r.bottom < 0) window.scrollTo(0, 0);
    } else panel.removeAttribute("style");
    panel.classList.toggle("now", !!quick || reduce.matches); panel.classList.add("pre"); void panel.offsetWidth; panel.classList.remove("pre");
    updB.setAttribute("aria-expanded", "true"); $("hx-pc").focus({ preventScroll: true });
  }
  function closePanel(back) {
    if (!panel || panel.hidden) return;
    if (playing) stop();
    updB.setAttribute("aria-expanded", "false"); panel.hidden = true;
    if (back) (opener && document.contains(opener) ? opener : updB).focus({ preventScroll: true });
  }
  if (R && panel) {
    updB.disabled = false; updB.setAttribute("aria-expanded", "false"); updB.setAttribute("aria-controls", "hx-panel");
    updB.addEventListener("click", function (e) { if (panel.hidden) openPanel(updB, !e.detail); else closePanel(true); });
    $("hx-pc").addEventListener("click", function () { closePanel(true); });
    $("hx-play").addEventListener("click", function () { if (playing) stop(); else play(); });
    document.addEventListener("pointerdown", function (e) { if (!panel.hidden && !panel.contains(e.target) && !(e.target.closest && e.target.closest("#hx-upd, #hx-note"))) closePanel(false); });
    document.addEventListener("keydown", function (e) { if (e.key === "Escape" && !panel.hidden && !(cmd && cmd.open)) { e.preventDefault(); e.stopPropagation(); closePanel(true); } }, true);
    document.addEventListener("focusin", function (e) { if (!panel.hidden && !panel.contains(e.target) && e.target !== updB && e.target !== opener) closePanel(false); });   // Tab 走出面板就收起，不留一块挡着
    window.addEventListener("ms:view", function () { closePanel(false); });
    window.addEventListener("resize", function () { closePanel(false); }, { passive: true });
    draw();
    var url = R.status_url, asked = 0;
    // 状态文件读不到、读坏了、过时了都当没有。后问的说了算：先发出去的那次晚到不作数
    var ask = function () {
      if (!url || !window.fetch) return;
      var id = ++asked;
      fetch(url, { cache: "no-store" }).then(function (r) { return r.ok ? r.json() : null; }).catch(function () { return null; }).then(function (st) { if (id !== asked) return; S = pick(st); draw(); });
    };
    ask();
    setInterval(function () { if (document.visibilityState === "visible") { ask(); if (!url) draw(); } }, 60000);
    document.addEventListener("visibilitychange", function () { if (document.visibilityState === "visible") { ask(); if (!url) draw(); } });
  }

  // ---------------------------------------------------------------- 搜索：九页和三级指标。先列最极端的 6 个指标，打字以后页面在前；↑↓ 选、回车去
  var cmd = $("hx-cmd"), inp = $("hx-in"), ls = $("hx-ls"), findB = $("hx-find"), PAGES = null, INDS = null, ops = [], sel = 0, leave = false;
  function read() {
    if (PAGES) return;
    PAGES = all("#help .g-pages a").map(function (a) { return { href: a.getAttribute("href"), t: a.querySelector("b").textContent, q: a.querySelector(".g-q").textContent.replace(/[？?]$/, "") }; });
    // 指标直接读三级指标页的清单：名字、编号、分位、极端与否都和那一页同一份；同一个数用在两处的只列一次
    INDS = all("#lib .lc[data-code]").filter(function (x) { return x.getAttribute("data-reuse") !== "1"; }).map(function (x) {
      var p = x.querySelector(".lc-p"), v = p ? parseFloat(p.lastChild && p.lastChild.nodeType === 3 ? p.lastChild.nodeValue : "") : NaN, g = x.querySelector(".lc-g");
      return { href: "#lib/" + x.getAttribute("data-code"), code: x.getAttribute("data-code"), t: x.querySelector(".lc-n").textContent, v: v, hot: x.classList.contains("is-hot"), s: (x.getAttribute("data-l1") || "") + " " + (g ? g.textContent : "") };
    });
  }
  function find() {
    var k = inp.value.trim(), w = k.toLowerCase().split(/\s+/), n = 0;
    var hit = function (s) { s = s.toLowerCase(); if (s.indexOf("隐含波动率") >= 0) s += " iv"; return w.every(function (x) { return s.indexOf(x) >= 0; }); };
    var pages = PAGES.filter(function (x) { return !k || hit(x.t + " " + x.q); }), far = function (x) { return isNaN(x.v) ? 100 : Math.min(x.v, 100 - x.v); };
    var inds = INDS.filter(function (x) { return k ? hit(x.code + " " + x.t + " " + x.s) : x.hot && !isNaN(x.v); }).sort(function (a, b) { return b.hot - a.hot || far(a) - far(b) || (a.code < b.code ? -1 : 1); }), total = inds.length;
    ls.textContent = "";
    var op = function (href, a, b, c, hot) {
      var o = make("a", "hx-op"); o.href = href; o.id = "hx-o" + n++; o.tabIndex = -1; o.setAttribute("role", "option");
      o.appendChild(make("span", "", a)); o.appendChild(make("small", "", b)); if (c != null) o.appendChild(make("b", hot ? "h" : "", c));
      ls.appendChild(o);
    };
    var pg = function () { if (!pages.length) return; ls.appendChild(make("p", "", "页面")); pages.forEach(function (x) { op(x.href, x.t, x.q); }); };
    if (k) pg();
    if (inds.length) {
      ls.appendChild(make("p", "", k ? "指标 " + total + " 个 · 右边是分位" + (total > 30 ? " · 先列 30 个" : "") : "到了极端的指标 · 右边是分位"));
      inds.slice(0, k ? 30 : 6).forEach(function (x) { op(x.href, x.t, x.code, isNaN(x.v) ? "" : x.v.toFixed(1), x.hot); });
    }
    if (!k) pg();
    if (!n) {
      var p = make("p", "hx-none", "没有「" + k + "」"), b = make("button", "", "清空"); b.type = "button";
      b.addEventListener("click", function () { inp.value = ""; find(); inp.focus(); }); p.appendChild(b); ls.appendChild(p);
    }
    ops = all(".hx-op", ls); mark(0);
    if (k) say(n ? n + " 条" : "没有结果");
  }
  function mark(i) {
    if (!ops.length) { inp.removeAttribute("aria-activedescendant"); return; }
    sel = (i + ops.length) % ops.length;
    ops.forEach(function (o, j) { o.setAttribute("aria-selected", String(j === sel)); });
    inp.setAttribute("aria-activedescendant", ops[sel].id);
    ops[sel].scrollIntoView({ block: "nearest" }); if (!sel) ls.scrollTop = 0;
  }
  function openFind(quick) {
    if (!cmd || !cmd.showModal || cmd.open || doc.classList.contains("has-full") || document.querySelector("dialog[open]")) return;
    closePanel(false); read(); leave = false;
    cmd.classList.toggle("now", !!quick || reduce.matches); inp.value = ""; cmd.showModal(); find();
    if (!quick) doc.classList.add("hx-dimmed");
    inp.focus();
  }
  if (cmd && findB) {
    findB.addEventListener("click", function (e) { openFind(!e.detail); });
    document.addEventListener("keydown", function (e) { if ((e.ctrlKey || e.metaKey) && !e.altKey && !e.shiftKey && e.key.toLowerCase() === "k") { e.preventDefault(); if (cmd.open) cmd.close(); else openFind(true); } });
    cmd.addEventListener("close", function () { doc.classList.remove("hx-dimmed"); if (!leave) findB.focus({ preventScroll: true }); });
    cmd.addEventListener("pointerdown", function (e) { if (e.target === cmd) { var r = cmd.getBoundingClientRect(); if (e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom) cmd.close(); } });
    $("hx-qx").addEventListener("click", function () { cmd.close(); });
    inp.addEventListener("input", find);
    inp.addEventListener("keydown", function (e) {
      if (e.isComposing) return;   // 正在打拼音：回车和上下键归输入法
      if (e.key === "ArrowDown") { e.preventDefault(); mark(sel + 1); } else if (e.key === "ArrowUp") { e.preventDefault(); mark(sel - 1); }
      else if (e.key === "Enter" && ops[sel]) { e.preventDefault(); ops[sel].click(); }
    });
    ls.addEventListener("pointermove", function (e) { var o = e.target.closest(".hx-op"), i = o ? ops.indexOf(o) : -1; if (i >= 0 && i !== sel) mark(i); });
    ls.addEventListener("click", function (e) { var o = e.target.closest(".hx-op"); if (!o) return; leave = !(e.ctrlKey || e.metaKey || e.shiftKey) && o.hash !== location.hash; if (!(e.ctrlKey || e.metaKey || e.shiftKey)) cmd.close(); });
  }
})();
