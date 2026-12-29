/* 侧栏里的小金鱼和三步教程（用户 2026-12-29 定：丹顶，一直游）。
   鱼不表示任何数：不因为涨跌变色、变大小、变表情。它只管带路：点它，或点「怎么看」，它游到页面上真的那一处，指着讲三步。
   水浅得盖不住身子时，它到最底下「怎么看」那一行的空处游；水位高低从来不为它改。
   怎么做到一直游又不拖慢页面：各种姿势先画成一张图；接下来十几秒怎么游先算好，整段交给浏览器的合成线程放（transform 动画），游的时候主线程没有活。
   逐帧用脚本画试过：这一页很大，每帧都要把整页的图层重排一遍，一直占着大半个核。
   页面不在眼前、有浮层盖着、侧栏不显示时停住；系统设了减少动效、或收起小鱼，就不动。
   由 shell.js 在页面空下来以后加载。没有这段脚本时「怎么看」打开全部说明，水位和圆盘照常。ES2017，无依赖。 */
(function () {
  "use strict";
  var doc = document.documentElement, U = window.__MSU || {}, say = U.say || function () {}, PI = Math.PI;
  var $ = function (id) { return document.getElementById(id); }, all = function (s, r) { return Array.prototype.slice.call((r || document).querySelectorAll(s)); };
  var side = $("hx-side"), ask = $("gf-ask"), row = $("gf-row"), tog = $("gf-tog"), dock = $("gf-dock"), help = $("help"), tank = $("hx-tank"), water = $("hx-water");
  if (!side || !ask || !help || !help.showModal || !ask.animate) return;
  var reduce = window.matchMedia("(prefers-reduced-motion: reduce)");
  function get(k) { try { return localStorage.getItem(k); } catch (e) { return null; } }
  function put(k, v) { try { if (v == null) localStorage.removeItem(k); else localStorage.setItem(k, v); } catch (e) { /* 存不下就只管这一次 */ } }
  function clamp(x, a, b) { return Math.min(Math.max(x, a), b); }
  // 看得见的才算：收起来的分组里，浏览器仍报得出位置，要另外排除
  function shown(e) { var d = e && e.closest("details:not([open])"); return !!(e && e.getClientRects().length && e.getBoundingClientRect().width && !(d && !e.closest("summary"))); }

  // ================================================================ 画鱼：原创，全用路径画，没有图片文件。侧看，头朝右，鼻尖在 (16,1)，尾根在 (-10,0)
  // pose(ph, a)：ph 是摆尾走到哪（4π 一轮），a 是摆动幅度（0 = 停住的样子）
  var PX = -9, FULL = 4 * PI;
  function f(n) { return Math.round(n * 100) / 100; }
  // 尾和鳍上的点：离尾根越远（u 越大）摆得越多、越晚；尾巴朝里外摆，侧面看就是一伸一缩
  function mk(ph, a) { return function (x, y, u, lag) { var p = ph - 2.6 * u - (lag || 0); return f(PX + (x - PX) * (1 - a * 0.17 * (0.5 + 0.5 * Math.sin(p)))) + " " + f(y + a * (0.5 + 4.2 * u) * Math.sin(p)); }; }
  function pose(ph, a) {
    var t = mk(ph, a), w = a * Math.sin(ph * 0.5) * 2.2, d = a * Math.sin(ph - 1) * 1.4;
    return {   // 双尾：后面那片往上挑，前面那片往下垂，边上各有一道褶
      tb: "M" + t(-8, -3, 0) + "C" + t(-13, -8, .25, .6) + " " + t(-17, -16, .55, .6) + " " + t(-25, -19, .9, .6) + "C" + t(-29, -20.4, 1, .6) + " " + t(-32, -18, 1, .6) + " " + t(-33.5, -15, 1, .6) + "C" + t(-30, -13, .9, .6) + " " + t(-29.5, -9, .85, .6) + " " + t(-31, -5, .9, .6) + "C" + t(-24, -1, .7, .6) + " " + t(-15, 2, .3, .6) + " " + t(-8, 2, 0) + "Z",
      tf: "M" + t(-8, -3.4, 0) + "C" + t(-14, -6, .25) + " " + t(-20, -9, .55) + " " + t(-28, -8, .85) + "C" + t(-33, -7.4, 1) + " " + t(-37, -4.6, 1.05) + " " + t(-38.6, -1, 1.1) + "C" + t(-34, -.4, .95) + " " + t(-32.6, 3, .9) + " " + t(-35.4, 7, 1) + "C" + t(-32.4, 8, .92) + " " + t(-31, 12, .95) + " " + t(-33, 17.4, 1.1) + "C" + t(-24, 18.4, .8) + " " + t(-14, 10, .3) + " " + t(-8, 4, 0) + "Z",
      tr: "M" + t(-13, -.6, .18) + "C" + t(-19, -2.6, .45) + " " + t(-25, -4.6, .7) + " " + t(-32, -4, .95) + "M" + t(-13, 1.2, .18) + "C" + t(-18, 2.8, .4) + " " + t(-24, 5, .65) + " " + t(-30, 5.6, .85) + "M" + t(-12.6, 2.8, .18) + "C" + t(-17, 6.4, .4) + " " + t(-22, 11, .65) + " " + t(-28, 13.4, .9),
      df: "M7.4 -9.6C7 " + f(-16 + d * .3) + " " + f(2.4 + d * .3) + " " + f(-21.4 + d * .4) + " " + f(-6 + d) + " " + f(-21.6 + d * .4) + "C" + f(-5 + d * .7) + " " + f(-18 + d * .2) + " " + f(-6.4 + d * .4) + " -15.4 " + f(-9.4 + d * .6) + " -14.6C-8.6 -11.6 -7.6 -9 -6.4 -7Z",
      dr: "M3.4 -11C2.8 -14.4 1.2 -17.4 " + f(-1.6 + d * .4) + " -19.2M-.6 -11C-1.4 -13.6 -3 -16 " + f(-5 + d * .7) + " -17.4",
      af: "M2.6 9.6C2.4 " + f(13.4 + d * .3) + " " + f(-1 + d * .4) + " 17.6 " + f(-7 + d) + " 18.4C" + f(-6 + d * .5) + " 14.6 -5.6 11 -4.6 7.6Z",
      bd: "M16.2 1.2C16 -3.6 11.4 -11.4 2.6 -11.4C-3.6 -11.4 -7 -6.8 -10.4 -3.4C-11.2 -1.4 -11.2 1.8 -10.4 3.8C-7 7.4 -3.4 11 2.6 11C10.8 11 16 5.8 16.2 1.2Z",
      cp: "M13.8 -4.8C11.6 -8.6 8 -11.2 3.6 -11.4C1.6 -9.6 2 -6.6 4.4 -5.4C6.2 -4.5 7.4 -5.8 9.2 -6C11.2 -6.2 12.4 -5 13.8 -4.8Z",
      sd: "M-2 -7.2C-5.4 -7 -7.6 -4.6 -9 -2.2C-7 -.2 -3.6 -.2 -1.4 -2.2C.2 -3.8 .2 -7 -2 -7.2Z",
      pf: "M4.4 3.6C1.6 " + f(4.6 + w * .5) + " " + f(-2 + w * .3) + " " + f(7 + w) + " " + f(-3.4 + w * .4) + " " + f(11 + w * 1.4) + "C" + f(.8 + w * .3) + " " + f(11.6 + w) + " 5 9 6.4 5.8Z"
    };
  }
  // 颜色只取样式表里的令牌（--gf-*）
  var tok = getComputedStyle(doc), C = {};
  ["gf-cap", "gf-t0", "gf-t1", "gf-t2", "gf-b0", "gf-b2", "gf-fin", "ink", "bg"].forEach(function (k) { C[k] = tok.getPropertyValue("--" + k).trim(); });
  function thin(c, a) { var m = /^#([0-9a-f]{2})([0-9a-f]{2})([0-9a-f]{2})$/i.exec(c); return m ? "rgba(" + [1, 2, 3].map(function (i) { return parseInt(m[i], 16); }).join() + "," + a + ")" : c; }
  // 在画布上画一条：g 已经挪到鱼身中心、缩放好
  function fish(g, ph, a) {
    var p = pose(ph, a), lg = function (x1, y1, x2, y2, st) { var l = g.createLinearGradient(x1, y1, x2, y2); st.forEach(function (x) { l.addColorStop(x[0], x[1]); }); return l; };
    var end = thin(C["gf-t2"], .3), T = lg(-8, 0, -37, 5, [[0, C["gf-t0"]], [.45, C["gf-t1"]], [1, end]]), line = thin(C.ink, .42);
    var fill = function (k, c, o) { g.globalAlpha = o || 1; g.fillStyle = c; g.fill(new Path2D(p[k])); g.globalAlpha = 1; }, ray = function (k) { g.strokeStyle = line; g.lineWidth = .7; g.lineCap = "round"; g.stroke(new Path2D(p[k])); };
    var dot = function (x, y, r, c) { g.fillStyle = c; g.beginPath(); g.arc(x, y, r, 0, 7); g.fill(); };
    fill("tb", T, .55); fill("tf", T); ray("tr");
    fill("af", lg(0, 8, -6, 19, [[0, C["gf-t0"]], [1, end]])); fill("df", lg(1, -9, -3, -22, [[0, C["gf-t0"]], [1, end]])); ray("dr");
    fill("bd", lg(1, -12, 3, 11, [[0, C["gf-b0"]], [.55, C.ink], [1, C["gf-b2"]]])); fill("sd", C["gf-cap"]); fill("cp", C["gf-cap"]); fill("pf", C["gf-fin"], .8);
    dot(10.2, -1.8, 2.7, C.bg); dot(11.1, -2.7, .85, C["gf-b0"]);
  }
  // 停着的一条（「怎么看」的图标、卡片上的）：w 是整条鱼的宽
  function make(w, cls) {
    var c = document.createElement("canvas"), k = w / 58, r = Math.max(2, window.devicePixelRatio || 1), g;
    c.className = "gf-fish" + (cls ? " " + cls : ""); c.setAttribute("aria-hidden", "true"); c.width = Math.ceil(w * r); c.height = Math.ceil(46 * k * r); c.style.width = w + "px"; c.style.height = 46 * k + "px";
    g = c.getContext("2d"); g.scale(k * r, k * r); g.translate(40, 24); fish(g, 0, 0);
    return c;
  }

  // ================================================================ 一张图上的全部姿势：摆尾一轮 40 格，分两排；5 档摆动幅度，共 10 排。游的时候只是换着露出其中一格
  var COL = 40, AMP = [0, .25, .5, .75, 1], CW = 60, CH = 52, OX = 42, OY = 27;   // 一格 60 × 52 个单位，鱼身中心在格里的 (42, 27)
  var free = document.createElement("div"), strip = document.createElement("canvas"), word = document.createElement("div");
  var K = 0, W = 0, H = 0, baked = "", wait = null;   // K：1 个单位是几像素（鱼宽 42 时 0.724，矮屏上小一号，宽度写在样式表的 .gf-free）；W、H：一格多大
  free.className = "gf-free"; free.hidden = true; free.setAttribute("aria-hidden", "true"); free.appendChild(strip); document.body.appendChild(free);
  word.className = "gf-say"; word.setAttribute("aria-hidden", "true"); word.textContent = "怎么看"; document.body.appendChild(word);
  // 一排一排画，每排让出一次，不连着占住页面；没画完时又有人要用，就排队等
  function bake(done) {
    var fw = parseFloat(getComputedStyle(free).getPropertyValue("--fw")) || 42, r = Math.min(Math.max(1, window.devicePixelRatio || 1), 3), key = fw + "@" + r, i = 0, n = AMP.length * 2, g;
    if (baked === key) { if (wait) wait.push(done); else done(); return; }
    baked = key; wait = (wait || []).concat(done); K = fw / 58; W = Math.ceil(CW * K); H = Math.ceil(CH * K);
    free.style.width = W + "px"; free.style.height = H + "px"; free.style.transformOrigin = OX * K + "px " + OY * K + "px";
    strip.width = Math.round(COL / 2 * W * r); strip.height = Math.round(n * H * r); strip.style.width = COL / 2 * W + "px"; strip.style.height = n * H + "px";
    g = strip.getContext("2d");
    (function line() {
      if (baked !== key) return;
      for (var c = 0; c < COL / 2; c++) { g.setTransform(K * r, 0, 0, K * r, (c * W + OX * K) * r, (i * H + OY * K) * r); fish(g, (c + i % 2 * COL / 2) / COL * FULL, AMP[i >> 1]); }
      if (++i < n) { if (window.requestIdleCallback) window.requestIdleCallback(line, { timeout: 300 }); else setTimeout(line, 30); return; }
      var w = wait; wait = null; w.forEach(function (f) { f(); });
    })();
  }

  // ================================================================ 鱼在哪、往哪游
  // s：x y 鱼身中心在窗口里的位置、vx vy 速度、yaw 朝向（0 右，π 左）、tilt 仰俯、ph 摆尾、amp 幅度、wp 去处、wait 到了以后歇多久、pace 这一程多快、at 在水里还是在底下那一行
  var mode = "home", fishOn = get("hx-fish") !== "0", ptr = null, inside = false, E = null, P = null, wordT = 0, moveT = 0, moveAt = 0;
  var q = { x: 0, y: 0, vx: 0, vy: 0, yaw: 0, tilt: 0, ph: 0, amp: 0, wp: null, wait: 0, pace: 30, at: "row", near: false, rest: false };
  function bez(u) { var a = 0, b = 1, m = .5, i; for (i = 0; i < 16; i++) { m = (a + b) / 2; if (3 * m * (1 - m) * (1 - m) * .77 + 3 * m * m * (1 - m) * .175 + m * m * m < u) a = m; else b = m; } return 3 * m * m * (1 - m) + m * m * m; }   // 水位涨落用的那条曲线（--eio）
  // 量一次水池和底下那一行。水正在涨落时记下走到哪了、还要走多久，算游法时按同一条曲线跟着
  function look() {
    var s = side.getBoundingClientRect(), a = row.getBoundingClientRect(), at = ask.querySelector(".gf-at").getBoundingClientRect(), tg = tog.getBoundingClientRect(), g, w, e, an;
    e = { on: s.width > 0 && a.height > 0, rail: at.width <= 4, l: s.left, r: s.right, tank: false, row: { t: a.top, b: a.bottom, l: at.width > 4 ? at.right : s.left, r: tg.width ? tg.left : s.right } };   // 行里的空处：字和右边按钮之间；窄栏里就是整一格
    if (e.on && tank && !tank.classList.contains("none")) {
      g = tank.getBoundingClientRect(); w = parseFloat(water.style.getPropertyValue("--w")) || 0;
      e.tank = true; e.b = Math.min(g.bottom, a.top); e.y0 = Math.max(water.getBoundingClientRect().top, g.top); e.y1 = g.bottom - w * (g.bottom - g.top - 1);
      an = water.getAnimations && water.getAnimations()[0]; e.T = an ? an.effect.getComputedTiming().duration / 1000 : 0; e.u = an ? clamp(an.currentTime / 1000 / e.T, 0, .99) : 0;
      e.marks = all("i", tank).map(function (i) { var m = i.getBoundingClientRect(); return i.classList.contains("mid") ? { l: s.right - 48, t: m.top, b: m.top + 17 } : { l: m.width ? m.left : 1e4, t: m.top, b: m.bottom }; });
    }
    return e;
  }
  // t 秒时鱼身中心能到的范围：左右要转得开身（尾巴 38.6 个单位长），在水里时背鳍尽量不出水，水浅时先保住身子；盖不住身子就去行里
  function range(t, at) {
    var u = E.T ? E.u + t / E.T : 1, top = u < 1 ? E.y1 + (E.y0 - E.y1) * (1 - bez(u)) / (1 - bez(E.u)) : E.y1, wet = E.tank && E.b - top >= 30 * K + (at === "tank" ? 0 : 2), m = 39 * K + 2, z = wet ? E : E.row, o = { l: z.l + m, r: z.r - m, wet: wet, top: top };
    if (o.r < o.l) o.l = o.r = (z.l + z.r) / 2;
    if (wet) { o.b = Math.max(top + 11.5 * K + 1, E.b - 18.5 * K - 1); o.t = Math.min(top + 22 * K + 2, o.b); } else o.t = o.b = (z.t + z.b) / 2 - 1;
    return o;
  }
  // 挑下一处：先定高低，再看这个高度上最右能停到哪（别停在刻度的字上，路过可以），每次至少游过小半个池子
  function spot(o, x0) {
    var y = o.t + Math.random() * (o.b - o.t), r = o.r, x;
    if (o.wet) E.marks.forEach(function (m) { if (y - 22 * K < m.b && y + 19 * K > m.t) r = Math.min(r, m.l - 16 * K - 9); });
    r = Math.max(r, o.l); x = o.l + Math.random() * (r - o.l);
    if (Math.abs(x - x0) < (r - o.l) * .35) x = x0 < (o.l + r) / 2 ? r - Math.random() * 14 : o.l + Math.random() * 14;
    return { x: clamp(x, o.l, r), y: y };
  }
  // 往前走一小步，返回新的样子
  function step(a, t, dt) {
    var s = Object.assign({}, a), o = range(t, s.at), at = o.wet ? "tank" : "row", tx, ty, max;
    if (at !== s.at) { s.at = at; s.wp = null; s.wait = 0; }   // 水涨起来了就下水，退下去了就回行里
    max = s.pace; s.near = !!ptr && Math.hypot(ptr.x - s.x, ptr.y - s.y) < 44; s.rest = false;
    if (s.near) { tx = s.x; ty = s.y; }   // 指着它：停下、转过来看你，好点
    else {
      if (ptr && o.wet && ptr.y > o.top && ptr.y < E.b) { s.wp = { x: clamp(ptr.x + (ptr.x > s.x ? -30 : 30), o.l, o.r), y: ptr.y }; max = 62; }   // 指着水里：它过来
      else if (!s.wp) { s.wp = spot(o, s.x); s.pace = max = 24 + Math.random() * 16; s.wait = .3 + Math.random() * .9; }
      else if (Math.hypot(s.wp.x - s.x, clamp(s.wp.y, o.t, o.b) - s.y) < 5) { s.rest = true; if ((s.wait -= dt) <= 0) s.wp = null; }
      tx = s.wp ? clamp(s.wp.x, o.l, o.r) : s.x; ty = s.wp ? clamp(s.wp.y, o.t, o.b) : s.y;
      if (s.y < o.t - 6 || s.y > o.b + 6) max = 95;   // 换地方、追水面：游快一点
    }
    var dx = tx - s.x, dy = ty - s.y, dist = Math.hypot(dx, dy) || 1, sp = Math.min(max, dist * 2.2), k = Math.min(1, dt * (s.near ? 9 : 4));
    s.vx += (dx / dist * sp - s.vx) * k; s.vy += (dy / dist * sp - s.vy) * k; s.x += s.vx * dt; s.y += s.vy * dt;
    if (o.wet && s.y < E.b) s.y = Math.max(s.y, o.top + 11.5 * K + 1);   // 水面往下压，鱼跟着沉，头不出水
    var v = Math.hypot(s.vx, s.vy), face = s.near ? (ptr.x < s.x ? PI : 0) : Math.abs(s.vx) > 5 ? (s.vx < 0 ? PI : 0) : s.yaw > PI / 2 ? PI : 0;
    s.yaw += (face - s.yaw) * Math.min(1, dt * 9); s.tilt += (clamp(Math.atan2(s.vy, Math.abs(s.vx) + 24), -.45, .45) * (o.b - o.t < 6 ? .4 : 1) - s.tilt) * Math.min(1, dt * 7);
    s.amp += (clamp(v / 44, s.near ? 0 : .22, 1) - s.amp) * Math.min(1, dt * 5); s.ph = (s.ph + dt * (4.2 + v * .13)) % FULL;
    s.still = s.near && v < .6 && s.amp < .06 && Math.abs(face - s.yaw) < .03;
    return s;
  }

  // ================================================================ 放：一段游法变成两条动画，鱼的位置一条，露出哪个姿势一条
  function where(s) {   // 转身：压扁再翻过来
    var c = Math.cos(s.yaw), x = Math.abs(c) < .2 ? (c < 0 ? -.2 : .2) : c;
    return "translate(" + (s.x - OX * K).toFixed(1) + "px," + (s.y - OY * K).toFixed(1) + "px) scale(" + (x * (s.z || 1)).toFixed(3) + "," + (s.z || 1).toFixed(3) + ") rotate(" + s.tilt.toFixed(2) + "rad)";
  }
  function cell(s) { var c = Math.round(s.ph / FULL * COL) % COL, r = Math.round(clamp(s.amp, 0, 1) * (AMP.length - 1)), h = COL / 2; return "translate(" + -(c % h) * W + "px," + -(r * 2 + (c < h ? 0 : 1)) * H + "px)"; }
  function pin(s) { free.style.transform = where(s); strip.style.transform = cell(s); }
  function now() { return P ? P.S[clamp(Math.floor((P.a.currentTime || 0) / 1000 / P.dt), 0, P.S.length - 1)] : q; }   // 这一刻鱼的样子
  function stop() { q = now(); if (P) { P.a.onfinish = null; pin(q); P.a.cancel(); P.b.cancel(); P = null; } clearTimeout(wordT); word.classList.remove("on"); }
  // 一秒 30 步，一步一换（带路时逐帧）：慢慢游看不出差别，画的次数少一半
  function play(S, dt, smooth, done) {
    var n = S.length - 1, a = [], b = [], c = "", i, x, o = { duration: n * dt * 1000, fill: "both" };
    for (i = 0; i <= n; i++) { a.push({ offset: i / n, transform: where(S[i]), easing: smooth ? "linear" : "steps(1)" }); x = cell(S[i]); if (x !== c || i === n) b.push({ offset: i / n, transform: c = x, easing: "steps(1)" }); }
    stop(); pin(S[0]);
    P = { S: S, dt: dt, a: free.animate(a, o), b: strip.animate(b, o) };
    P.a.onfinish = function () { q = S[n]; pin(q); P.a.cancel(); P.b.cancel(); P = null; done(); };
  }
  function covered() { return !!document.querySelector("dialog[open]") || doc.classList.contains("has-full"); }
  function can() { return fishOn && !reduce.matches; }
  function hide() { stop(); mode = "home"; free.hidden = true; row.classList.remove("gf-over"); }
  // 算出接下来的一段（十来秒，停在它歇着的时候），放完再算下一段。水位变了、鼠标来了就从这一刻重算
  function plan() {
    if (mode !== "swim") return;
    stop();
    if (!can() || document.hidden || covered()) return;
    E = look();
    if (!E.on) { hide(); return; }
    row.classList.toggle("gf-over", E.rail && !range(1e3, q.at).wet);   // 窄栏里那一格只够放一样：鱼在时不画问号
    var dt = 1 / 30, s = Object.assign({}, q, { wp: ptr ? null : q.wp }), S = [s], t = 0, i, near = -1;
    for (i = 1; i < (ptr ? 120 : 540); i++) { t += dt; s = step(s, t, dt); S.push(s); if (s.near && near < 0) near = i; if (s.still || (s.rest && t > 10)) break; }
    play(S, dt, false, function () { if (!q.still) plan(); });   // 停在鼠标跟前时不再动，指针一走再接着
    if (near >= 0) wordT = setTimeout(function () { word.style.transform = "translate(" + Math.round(clamp(S[near].x - word.offsetWidth / 2, 16, innerWidth - word.offsetWidth - 8)) + "px," + Math.round(S[near].y - 24 * K - 30) + "px)"; word.classList.add("on"); }, near * dt * 1000);
  }
  // 出来游：从最底下那一行出来；from 有值时接着那里游
  function swim(from) {
    if (!can() || tour.open) return;
    bake(function () {
      if (!can() || tour.open || covered() || mode === "swim") return;
      E = look(); if (!E.on) return;
      free.hidden = false;
      q = Object.assign({}, q, { vx: 0, vy: 0, tilt: 0, amp: .25, z: 1, wp: null, wait: 0, near: false, still: false, at: "row" }, from || { x: E.row.l + 39 * K + 2, y: (E.row.t + E.row.b) / 2, yaw: 0 });
      mode = "swim"; pin(q); if (!from) free.animate([{ opacity: 0 }, { opacity: 1 }], 320); plan();
    });
  }
  // 侧栏收放、窗口变大小、侧栏自己滚：先藏一下，排好了再出来，不留在正文上
  var moveOut = 0;
  function settle(ms) {
    if (mode !== "swim") { if (mode === "home" && !tour.open) { clearTimeout(moveOut); moveOut = setTimeout(swim, ms); } return; }
    stop(); free.style.opacity = "0"; clearTimeout(moveOut);
    moveOut = setTimeout(function () {
      if (mode !== "swim") { free.style.opacity = ""; return; }
      bake(function () {
        E = look(); if (!E.on) { free.style.opacity = ""; hide(); return; }
        var o = range(1e3, q.at); q = Object.assign({}, q, { x: clamp(q.x, o.l, o.r), y: clamp(q.y, o.t, o.b), at: o.wet ? "tank" : "row", wp: null, wait: 0, vx: 0, vy: 0 });
        pin(q); free.style.opacity = ""; free.animate([{ opacity: 0 }, { opacity: 1 }], 200); plan();
      });
    }, ms);
  }

  // ================================================================ 带路：从一处游到另一处。最后一段从左上方过来，不从卡片的字上掠过
  function flyTo(a, b, o, done) {
    bake(function () {
      stop(); mode = "fly"; free.hidden = false; free.style.opacity = ""; row.classList.remove("gf-over");
      var d = Math.hypot(b.x - a.x, b.y - a.y), up = Math.min(90, d * .2), T = clamp(d / 900, .42, .78), dt = 1 / 60, n = Math.round(T / dt), S = [], i, s = Object.assign({}, q, { x: a.x, y: a.y, at: "row" });
      var z = 42 / 58 / K, c = { x: a.x + (b.x - a.x) * .35, y: Math.max(16, Math.min(a.y, b.y) - up) }, e = o.home ? { x: b.x, y: b.y - 40 } : { x: Math.max(20, b.x - 84), y: Math.max(16, b.y - 34) };
      S.push(s);
      for (i = 1; i <= n; i++) {
        var u = i / n, v = u < .5 ? 2 * u * u : 1 - Math.pow(-2 * u + 2, 2) / 2, w = 1 - v, x = w * w * w * a.x + 3 * w * w * v * c.x + 3 * w * v * v * e.x + v * v * v * b.x, y = w * w * w * a.y + 3 * w * w * v * c.y + 3 * w * v * v * e.y + v * v * v * b.y;
        var vx = (x - s.x) / dt, vy = (y - s.y) / dt, late = u > .86, face = late ? (o.left ? PI : 0) : vx < -5 ? PI : vx > 5 ? 0 : s.yaw;
        s = Object.assign({}, s, { x: x, y: y, yaw: s.yaw + (face - s.yaw) * Math.min(1, dt * 16), tilt: s.tilt + ((late ? o.tilt || 0 : clamp(Math.atan2(vy, Math.abs(vx) + 40), -.6, .6)) - s.tilt) * Math.min(1, dt * 12), amp: Math.sin(PI * Math.min(1, u * 1.02)) * .9 + .1, ph: (s.ph + dt * 21) % FULL, z: 1 + (z - 1) * (o.home ? w : v) });   // 卡片上那条固定 42 宽，矮屏上边游边长到一样大
        S.push(s);
      }
      play(S, dt, true, done);
    });
  }

  // ================================================================ 开关、鼠标、窗口
  function setFish(v, quiet) {
    var t = v ? "收起小鱼" : "放小鱼出来";
    fishOn = v; put("hx-fish", v ? null : "0"); if (!v) hide();
    doc.classList.toggle("gf-on", v); doc.classList.toggle("gf-still", v && reduce.matches);
    tog.hidden = false; tog.setAttribute("aria-pressed", String(v)); tog.setAttribute("aria-label", "小鱼"); tog.title = t;
    all(".gf-gt").forEach(function (b) { b.textContent = t; });
    if (!quiet) say(v ? "小鱼出来了" : "小鱼收起来了，怎么看还在原处");
    if (v) swim();
  }
  tog.addEventListener("click", function () { setFish(!fishOn); });
  function onFish(e) { var s = now(); return mode === "swim" && Math.abs(e.clientX - s.x) < 30 * K && Math.abs(e.clientY - s.y) < 22 * K; }
  // 指针在水里、或离鱼不远时才理它；一直在动时每 0.1 秒最多重算一次
  function follow(e) {
    var s = now(), y = E && E.tank ? Math.min(E.y0, E.y1) : 1e9, care = inside && mode === "swim" && E && ((e.clientY > y && e.clientY < E.b) || Math.hypot(e.clientX - s.x, e.clientY - s.y) < 60);
    side.classList.toggle("gf-hot", onFish(e));
    if (!care) { if (ptr) { ptr = null; q.wp = null; clearTimeout(moveT); moveT = 0; plan(); } return; }
    ptr = { x: e.clientX, y: e.clientY };
    if (moveT) return;
    moveT = setTimeout(function () { moveT = 0; moveAt = performance.now(); plan(); }, Math.max(0, 100 - (performance.now() - moveAt)));
  }
  side.addEventListener("pointerenter", function (e) { if (e.pointerType === "mouse") inside = true; });
  side.addEventListener("pointermove", function (e) { if (e.pointerType === "mouse") { inside = true; follow(e); } }, { passive: true });
  side.addEventListener("pointerleave", function () { inside = false; clearTimeout(moveT); moveT = 0; side.classList.remove("gf-hot"); if (ptr) { ptr = null; plan(); } });
  side.addEventListener("click", function (e) { if (onFish(e) && !e.target.closest("button")) { e.preventDefault(); e.stopPropagation(); openTour(ask); } }, true);
  side.addEventListener("scroll", function () { settle(160); }, { passive: true });
  window.addEventListener("hx:tide", function () { plan(); });
  var vw = innerWidth, vh = innerHeight, pr = window.devicePixelRatio;
  window.addEventListener("resize", function () { if (tour.open) place(true); if (vw === innerWidth && vh === innerHeight && pr === window.devicePixelRatio) return; vw = innerWidth; vh = innerHeight; pr = window.devicePixelRatio; settle(260); }, { passive: true });
  var rb = $("hx-rail"); if (rb) rb.addEventListener("click", function () { settle(400); });   // 一按就先藏，别等侧栏动了才藏
  // 侧栏收放要走一会儿，收起「市场状态」水池会变高：盯着尺寸，停稳了再出来
  if (window.ResizeObserver) { var sz = "", ro = new ResizeObserver(function () { var z = side.offsetWidth + "x" + side.offsetHeight + "x" + (tank ? tank.offsetHeight : 0), first = !sz; if (z === sz) return; sz = z; if (!first) settle(140); }); ro.observe(side); if (tank) ro.observe(tank); }
  document.addEventListener("visibilitychange", function () { if (document.hidden) stop(); else plan(); });
  (reduce.addEventListener ? reduce.addEventListener.bind(reduce, "change") : reduce.addListener.bind(reduce))(function () { doc.classList.toggle("gf-still", can() !== fishOn); if (reduce.matches) hide(); else swim(); });

  // ================================================================ 教程：三步。标题和说明直接取「怎么看」那一页的三条，只有一份字
  var STEPS = all(".g-steps li", help).map(function (li) { return { t: li.querySelector("b").textContent, x: li.querySelector("span").textContent }; }), at = 0, opener = null, y0 = 0, fishAt = null;
  var tour = document.createElement("dialog"); tour.className = "gf-tour"; tour.id = "gf-tour"; tour.setAttribute("aria-labelledby", "gf-ct");
  tour.innerHTML = '<div class="gf-hole" aria-hidden="true"></div><div class="gf-card"><header><span class="gf-slot" aria-hidden="true"></span><div aria-live="polite"><h2 id="gf-ct"></h2><span class="sr" id="gf-cs"></span></div><button type="button" class="hx-ib" data-x aria-label="关闭（Esc）"><svg class="ic" aria-hidden="true"><use href="#i-close"/></svg></button></header><p class="tx" id="gf-cx"></p>'
    + '<footer><span id="gf-cn"></span><button type="button" class="gf-b" data-all>全部说明</button><button type="button" class="gf-b" data-p>上一步</button><button type="button" class="gf-b go" data-n>下一步</button></footer></div>';
  document.body.appendChild(tour);
  var hole = tour.querySelector(".gf-hole"), card = tour.querySelector(".gf-card"), slot = tour.querySelector(".gf-slot"), nB = tour.querySelector("[data-n]"), pB = tour.querySelector("[data-p]"); slot.appendChild(make(42));
  // 每一步指哪里：从前往后取第一组看得见的（总览 / 别的页、展开 / 窄栏 / 手机，位置不一样）
  var WHERE = [
    ["#today.is-active #hx-ans", ".hx-top .nowchip", ".hx-side .nav a[data-view=today]", "#subnav a[data-view=today]", ".tabbar a[data-part]"],
    [".hx-side a[data-view=oversold], .hx-side a[data-view=lib]", ".tabbar a[data-view=oversold], .tabbar a[data-view=lib]"],
    [".hx-side .hx-tree a[data-view=timeline], .hx-side .hx-tree a[data-part=basis]", ".hx-side .hx-ro, .hx-side .hx-nav summary", "#subnav .sn-1 a[data-view=timeline], #subnav .sn-1 a[data-part=basis]", ".tabbar a[data-part]"]
  ];
  if (STEPS.length === 2) WHERE.splice(1, 1);   // 没有超跌分级和三级指标时，导览只有两条
  function targets() { var i, e; for (i = 0; i < WHERE[at].length; i++) { e = all(WHERE[at][i]).filter(shown); if (e.length) return e; } return []; }
  function place(still) {
    var es = targets(), W = innerWidth, H = innerHeight, l = 1e4, t = 1e4, r = 0, b = 0;
    if (!es.length) return "";
    var a = es[0].getBoundingClientRect(); if (!es[0].closest(".hx-side, .tabbar") && (a.top < 8 || a.bottom > H * .6)) scrollTo(0, Math.max(0, scrollY + a.top - 90));
    es.forEach(function (e) { var c = e.getBoundingClientRect(); l = Math.min(l, c.left); t = Math.min(t, c.top); r = Math.max(r, c.right); b = Math.max(b, c.bottom); });
    l = Math.max(3, l - 6); t = Math.max(3, t - 6); r = Math.min(W - 3, r + 6); b = Math.min(H - 3, b + 6);
    hole.classList.toggle("now", !!still || reduce.matches); hole.style.left = l + "px"; hole.style.top = t + "px"; hole.style.width = r - l + "px"; hole.style.height = b - t + "px";
    var cw = card.offsetWidth, ch = card.offsetHeight, x, y, how;
    if (r + 16 + cw < W - 8 && r - l < 320) { x = r + 16; y = clamp((t + b) / 2 - 34, 12, H - ch - 12); how = "l"; }   // 放右边，鱼头朝左看着它
    else if (b + 14 + ch < H - 8) { x = clamp(l, 8, W - cw - 8); y = b + 14; how = "u"; }
    else { x = clamp((l + r) / 2 - cw / 2, 8, W - cw - 8); y = Math.max(8, t - 14 - ch); how = "d"; }
    card.style.left = x + "px"; card.style.top = y + "px"; slot.className = "gf-slot " + how + (slot.classList.contains("w") ? " w" : "");
    return how;
  }
  function slotAt() { var r = slot.getBoundingClientRect(); return { x: r.left + (slot.classList.contains("l") ? 13 : 29), y: r.top + 17.4 }; }   // 朝左时整条在格里翻过来，身子就在左边
  function go(i, from) {
    at = i; var s = STEPS[i]; $("gf-ct").textContent = s.t; $("gf-cx").textContent = s.x; $("gf-cn").textContent = i + 1 + " / " + STEPS.length;
    pB.hidden = !i; nB.textContent = i === STEPS.length - 1 ? "看完了" : "下一步";
    var how = place(from !== undefined);
    // 读屏听到的：第几步、说明、那一处现在写着什么
    $("gf-cs").textContent = "第 " + (i + 1) + " 步，共 " + STEPS.length + " 步。" + s.x + (i < STEPS.length - 1 ? "现在：" + targets().map(function (e) { return e.textContent.trim().replace(/\s+/g, " "); }).join("；") : "");
    if (!fishOn) return;
    var a = from === undefined ? fishAt : from, b = slotAt();
    fishAt = b;
    if (!a || reduce.matches) { hide(); return; }
    slot.classList.add("w"); flyTo(a, b, { left: how === "l", tilt: how === "u" ? -.35 : 0 }, function () { hide(); slot.classList.remove("w"); });
  }
  function openTour(b) {
    if (tour.open || document.querySelector("dialog[open]")) return;
    opener = b || document.activeElement; y0 = scrollY; ptr = null; stop();
    var ic = b && b.querySelector && b.querySelector(".gf-m"), r = ic && shown(ic) ? ic.getBoundingClientRect() : null, from = mode === "swim" ? { x: q.x, y: q.y } : r ? { x: r.left + 24, y: r.top + 14 } : null;
    tour.appendChild(free); doc.classList.add("gf-gone"); tour.showModal(); go(0, from); nB.focus({ preventScroll: true });
  }
  var toHelp = false, goTo = null;
  tour.addEventListener("close", function () {
    var a = fishAt; fishAt = null; doc.classList.remove("gf-gone"); hide(); document.body.appendChild(free); slot.classList.remove("w");
    if (scrollY !== y0) scrollTo(0, y0);
    if (toHelp) { toHelp = false; if (opener && shown(opener)) opener.focus({ preventScroll: true }); if (U.guide) U.guide(); else help.showModal(); return; }   // 全部说明开着时鱼不出来，关了再出来（下面的 eye）
    if (goTo) { var x = goTo; goTo = null; x.click(); }
    else if (opener && document.contains(opener) && shown(opener)) opener.focus({ preventScroll: true });
    if (!can()) return;
    E = look();
    if (!E.on || !a) { swim(); return; }
    var o = range(1e3, "row"), to = { x: (o.l + o.r) / 2, y: (o.t + o.b) / 2 };
    flyTo(a, to, { home: 1 }, function () { mode = "home"; swim({ x: to.x, y: to.y, yaw: q.yaw, at: o.wet ? "tank" : "row" }); });   // 讲完游回去
  });
  tour.addEventListener("click", function (e) {
    var b = e.target.closest("button");
    if (b) { if (b.hasAttribute("data-x")) tour.close(); else if (b === pB) { go(at - 1); if (pB.hidden) nB.focus(); } else if (b === nB) { if (at === STEPS.length - 1) tour.close(); else go(at + 1); } else if (b.hasAttribute("data-all")) { toHelp = true; tour.close(); } return; }
    if (e.target.closest(".gf-card, .gf-free")) return;
    goTo = targets().filter(function (x) { var r = x.getBoundingClientRect(); return x.matches("a[href]") && e.clientX >= r.left && e.clientX <= r.right && e.clientY >= r.top && e.clientY <= r.bottom; })[0] || null;   // 点了亮着的那一项：就去那一页
    tour.close();
  });
  tour.addEventListener("keydown", function (e) { if (e.key === "ArrowRight" && at < STEPS.length - 1) go(at + 1); else if (e.key === "ArrowLeft" && at) { go(at - 1); if (pB.hidden) nB.focus(); } });
  // 几处「怎么看」都走教程；键盘 ? 和地址 #help 仍直接开全部说明
  document.addEventListener("click", function (e) { var a = e.target.closest && e.target.closest("[data-guide]"); if (a && !e.ctrlKey && !e.metaKey && !e.shiftKey) { e.preventDefault(); e.stopPropagation(); openTour(a); } }, true);
  var ops = document.createElement("div"); ops.className = "gf-gops"; ops.innerHTML = '<button type="button" class="gf-b" data-again>带我看一遍</button><button type="button" class="gf-b gf-gt"></button>'; help.appendChild(ops);
  ops.firstChild.addEventListener("click", function () { help.close(); openTour(shown(ask) ? ask : null); }); ops.lastChild.addEventListener("click", function () { setFish(!fishOn); });

  // 「怎么看」的图标：减少动效时鱼停在侧栏那个问号的位置；手机没有侧栏，鱼就是正文里那个链接的图标
  dock.appendChild(make(36)); all(".hx-hp").forEach(function (a) { a.insertBefore(make(34, "gf-m"), a.firstChild); });
  // 有浮层盖着就停住，关了接着游：搜索、全部说明、图表放大
  var cov = covered(), eye = new MutationObserver(function () { var c = covered(); if (c === cov || tour.open) return; cov = c; if (c) stop(); else if (mode === "swim") plan(); else if (mode === "home") swim(); });
  [help, $("hx-cmd")].forEach(function (d) { if (d) eye.observe(d, { attributes: true, attributeFilter: ["open"] }); }); eye.observe(doc, { attributes: true, attributeFilter: ["class"] });

  setFish(fishOn, true);
  window.__MSF = { state: function () { var s = now(); return { mode: mode, at: s.at, x: s.x, y: s.y, k: K, busy: !!P, near: s.near, range: E && mode === "swim" ? range(1e3, s.at) : null, step: at, open: tour.open, on: fishOn, left: P ? P.a.effect.getTiming().duration - P.a.currentTime : 0 }; }, look: look };   // 检查脚本用
})();
