/* 交互图（Apache ECharts 6.1.0 common 包，放在 vendor/ 同源加载）。
   静态 SVG 一直是底：这段脚本和图表库都就绪后，才把时间线等换成可缩放、可联动的图。
   颜色和字体全部读 style.css 的令牌；数字格式、每日读数复用 app.js（window.__MSU）；数据来自页面内嵌的 hover-data 和 chart-data.js。 */
(function () {
  "use strict";
  var E = window.echarts, M = window.__MS, D = window.__MSD, U = window.__MSU;
  if (!E || !M || !D || !U) return;

  var cs = getComputedStyle(document.querySelector(".mc-box") || document.documentElement);
  function tk(n) { return cs.getPropertyValue(n).trim(); }
  // 令牌色加透明度：Canvas 不认 color-mix()，所以把 #rgb / #rrggbb 换成 rgba()；不是十六进制的原样返回
  function alpha(hex, a) {
    var h = (hex || "").replace("#", "");
    if (h.length === 3) h = h.replace(/./g, "$&$&");
    if (!/^[0-9a-f]{6}$/i.test(h)) return hex;
    return "rgba(" + parseInt(h.slice(0, 2), 16) + "," + parseInt(h.slice(2, 4), 16) + "," + parseInt(h.slice(4, 6), 16) + "," + a + ")";
  }
  // 颜色、线粗都从令牌读。换成黑夜版 / 亮色版时再读一遍，写回同一个对象，各处引用不用动
  var C = {}, LW = {}, FX = {}, TXT = { fontSize: 12 };
  function readTokens() {
    Object.assign(C, {
      ink2: tk("--ink-2"), ink3: tk("--ink-3"), line: tk("--line"), line2: tk("--line-2"),
      bg: tk("--bg"), main: tk("--main"),
      surface: tk("--surface"), sunken: tk("--sunken"), raised: tk("--raised"), band: tk("--band"),
      lineB: tk("--line-b"), tb: [tk("--tb0"), tk("--tb1"), tk("--tb2")], t: [tk("--t0"), tk("--t1"), tk("--t2")], m: [tk("--m0"), tk("--m1"), tk("--m2")],
      up: tk("--up"), dn: tk("--dn"), pan: tk("--ev-pan"), hot: tk("--ev-hot"), evb: tk("--ev-edge"),
      // 图里的颜色单独一组（--c-*），和界面的文字、按钮颜色分开：改图不用动界面
      plot: tk("--c-plot"), grid: tk("--c-grid"), axis: tk("--c-axis"), split: tk("--c-split"),
      wa: tk("--c-wa"), ew: tk("--c-ew"), erp: tk("--c-erp"), tr: tk("--c-tr"), te: tk("--c-te"), hp: tk("--c-hp"), pn: tk("--c-pn"),
      tm: [tk("--tm0"), tk("--tm1"), tk("--tm2")],   // 图底细柱（区间长时）：面积大，比 --t* 浅一档
      zt: [tk("--zt0"), tk("--zt1"), tk("--zt2")], zm: [tk("--zm0"), tk("--zm1"), tk("--zm2")], ov: [null, tk("--ov1"), tk("--ov2"), tk("--ov3")], lv: tk("--ev-pan"), bar: tk("--c-bar"),
      cf: tk("--c-cf"), nc: tk("--c-nc"), ink: tk("--ink")
    });
    // 线粗也是令牌；写成数字给图表库
    Object.assign(LW, { wa: +tk("--w-wa") || 2, ew: +tk("--w-ew") || 1.5, erp: +tk("--w-erp") || 1.5, sub: +tk("--w-sub") || 1.5, casing: +tk("--w-case") || 0 });
    C.casing = tk("--c-case");   // 线外描一圈图底色，压在背景色和别的线上也看得清（同地图上的路）
    Object.assign(FX, { glow: +tk("--c-glow") || 0, fill: +tk("--c-fill") || 0,   // 主线的外晕和线下面积（0 = 不画）
      back3: +tk("--a-erp3") || 1, back: +tk("--a-erp") || 1,   // 区间长时股债性价比放淡到几成
      under: [+tk("--c-un0") || 0, +tk("--c-un1") || 0, +tk("--c-un2") || 0] });   // 趋势档铺在线下的浓度
    TXT.color = C.ink2;
  }
  readTokens();
  var FONT = tk("--font");
  var reduce = !!(window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches);
  var fmt = U.fmt, N = D.date.length, T = M.tl;
  var say = U.say || function () {};   // 读屏播报（app.js 里的 status 区）
  TXT.fontFamily = FONT;
  function narrow() { return window.innerWidth <= 700; }
  function $(id) { return document.getElementById(id); }
  // 重活（整张图重画、新建图表）放到浏览器先把这一下的反馈画出来之后：按钮状态、摘要马上变，图随后跟上
  // 页面在后台标签页里时浏览器不触发 requestAnimationFrame，所以另设 200 ms 的定时器兜底，保证一定会执行且只执行一次
  function soon(f) {
    var done = false, run = function () { if (!done) { done = true; f(); } };
    if (document.hidden) { setTimeout(run, 0); return; }
    requestAnimationFrame(function () { setTimeout(run, 0); });
    setTimeout(run, 200);
  }
  function nb(t) { return t.replace(/(\d%?) (?=[\u4e00-\u9fff])/g, "$1\u00a0"); }   // 数字与中文单位不拆行（与生成器的 _typeset 相同）
  function el(tag, cls, text) { var e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; }
  function mk(box) {
    return E.init(box, null, { renderer: "canvas" });
  }

  // ================================================================= 主图（01 市场总览、02 历史时间线、超跌分级共用；用户 12-10 要求）
  // 中证全指是底图；各维指标可勾选「叠加」（画在走势图上）和「副图」（走势图下面单独一格），两个都能勾。
  // 勾选框由生成器写进页面（mstate/site/mainchart.py）：页面上有哪几项、默认勾了哪些，这里照着画。
  // 叠加：背景色给一个档位（市场状态各页 = 趋势档，超跌分级页 = 超跌分级），其余档位是走势图下沿的细色带；
  //       恐慌 / 过热是触发那天（连续几天只标第一天）标在指数线上的三角（▲ 恐慌在线下、▼ 过热在线上，各有颜色；用户 12-10 定）；股债性价比按右轴 0–100%；等权全A 按区间起点对齐。
  //       （12-10 第二版：趋势档、超跌分级叠加时都是走势图的背景色，温度档给指数线上色；不再在走势图下面另放色带。勾了哪些，图上方的图例就列哪些）
  // 副图：趋势分、温度分、情绪与事件、③ / ⑨（02）、超跌分级（进入极端分位的指标个数，底色是级别）、股债性价比。
  // 档位底色、色带、行和竖条画在图表画布下面的一层自己的画布上：按连续区段画矩形，比逐日画几千个小方块快一个量级。
  var SUBS = ["trend", "temp", "evt", "cell", "ovs", "erp"];   // 副图从上到下的顺序
  var KEYS = ["ew", "trend", "temp", "evt", "ovs", "erp", "cell"];
  var OVN = ["未到一级", "一级", "二级", "三级"];
  function dec(s, b) { var a = []; for (var i = 0; i < (s || "").length; i++) { var ch = s.charAt(i); a.push(ch === "-" ? null : parseInt(ch, b)); } return a; }
  // 市场状态各页的逐日数据：与 hover-data 同一条日期轴（2007 年起）
  function v31Data() {
    var o = M.ovs || {};
    return { date: D.date, wa: D.wa, ew: D.ew, trend: D.trend, temp: D.temp, tl: T.tl, ml: T.ml, ov: T.ov, rp: T.rp, cf: T.cf, c: T.c,
      heat: T.heat, panic: T.panic, lv: dec(o.lv, 10), ne: dec(o.ne, 36), erp: M.erp || [] };
  }
  // 超跌分级页的日期轴更长（2004 年起）：方案 v3.1 的列按日期对上，之前的日子为空
  function alignV31(dates) {
    var ix = Object.create(null);
    D.date.forEach(function (d, i) { ix[d] = i; });
    var pick = function (a) { return dates.map(function (d) { var i = ix[d]; return i == null ? null : a[i]; }); };
    return { trend: pick(D.trend), temp: pick(D.temp), tl: pick(T.tl), ml: pick(T.ml), ov: pick(T.ov), rp: pick(T.rp), cf: pick(T.cf), c: pick(T.c),
      heat: pick(T.heat), panic: pick(T.panic) };
  }
  // 触发点：连续几天只算第一天（同 mstate/site/mainchart.trigger_days）
  function starts(a, v) { var r = []; for (var i = 0; i < a.length; i++) if (a[i] === v && (i === 0 || a[i - 1] !== v)) r.push(i); return r; }
  // 对数刻度的整数刻度：跨度大时取 1 / 2 / 5 × 10ⁿ（在对数轴上间隔均匀）；放不下 3 个时按 200 / 500 / 1000 / 2000 / 5000 点取不超过 5 个（同超跌分级页的静态图）
  function niceTicks(lo, hi) {
    var t125 = [], e, v, j, m = [1, 2, 5];
    for (e = Math.floor(Math.log(lo) / Math.LN10); e <= Math.ceil(Math.log(hi) / Math.LN10); e++)
      for (j = 0; j < 3; j++) { v = m[j] * Math.pow(10, e); if (v >= lo && v <= hi) t125.push(v); }
    if (t125.length >= 3) return t125;
    var st = [200, 500, 1000, 2000, 5000];
    for (var k = 0; k < st.length; k++) {
      var s = st[k], t = [];
      for (var v = Math.ceil(lo / s) * s; v <= Math.floor(hi); v += s) t.push(v);
      if (t.length <= 5) return t;
    }
    return [];
  }
  function LOG(v) { return v == null || !(v > 0) ? null : Math.log(v); }
  // 超跌分级的底色 --ov1..3（半透明，可以盖在趋势档上）和图例小样用同一组令牌；趋势档用实色 --tb0..2；没有数据的日子不画
  var MCS = [];   // 已建的主图（窗口尺寸变化时重排）

  function mainChart(cfg) {
    var box = cfg.box, view = cfg.view, S = cfg.S, N = S.date.length, F = cfg.feat || {};
    if (!box || !N) return null;
    var stage = el("div", "tlx-stage"), cv = el("canvas", "tlx-bands");
    cv.setAttribute("aria-hidden", "true");
    box.parentNode.insertBefore(stage, box);
    stage.appendChild(cv); stage.appendChild(box);

    var chart = mk(box), read = cfg.read, sum = cfg.sum, cellNote = cfg.cellNote, bar = cfg.bar;
    var win = [0, N - 1], pin = -1, hover = -1, cur = N - 1, hl = 0, layerHp = false, boxMode = false, G = null, zt = 0;
    var om = cfg.ovs || { nmax: 1, x: 0, ext: "" };
    var WAL = S.wa.map(LOG);
    var trig = { pan: starts(S.ov, 1), hot: starts(S.ov, 2), rep: starts(S.rp, 1) };
    var tk1 = cfg.ranges || ["all", "10y", "5y", "3y", "1y", "ytd"];   // 时间段按钮（用户 12-10：今年以来、近 1 / 3 / 5 / 10 年，另可自定义起止）
    var cu = cfg.cu && cfg.cu[0] && cfg.cu[1] ? cfg.cu : null;         // 自定义时间段的起止日期框

    // ---- 勾选：sel[k] = { o: 叠加, s: 副图 }；页面上没有的项两样都不画
    var cks = cfg.ly ? Array.prototype.slice.call(cfg.ly.querySelectorAll("input[data-k]")) : [];
    var sel = {};
    function readSel() {
      KEYS.forEach(function (k) { sel[k] = { o: false, s: false }; });
      cks.forEach(function (b) { sel[b.getAttribute("data-k")][b.getAttribute("data-m")] = b.checked; });
    }
    readSel();

    // 年初、月初、周初：时间轴刻度随可见区间长短换疏密
    var yStart = [], mStart = [], wStart = [];
    for (var i = 0; i < N; i++) {
      var d = S.date[i], p = i ? S.date[i - 1] : "";
      yStart.push(!i || d.slice(0, 4) !== p.slice(0, 4));
      mStart.push(!i || d.slice(0, 7) !== p.slice(0, 7));
      wStart.push(!i || new Date(d).getDay() < new Date(p).getDay());
    }
    var idxOf = Object.create(null);   // 不带原型：地址栏里的 ?d=constructor 之类查不到东西，不会被当成日期
    S.date.forEach(function (d, i) { idxOf[d] = i; });
    // 事件（02 的「上一个 / 下一个事件」）：override 当天、底部修复开始、经二次确认（不含 override）的每段第一天、评估里列出的关键时点
    var evs = [], evName = {};
    (function () {
      function add(i, name) {
        if (i < 0) return;
        if (!evName[i]) { evName[i] = name; evs.push(i); } else if (evName[i].indexOf(name) < 0) evName[i] += "；" + name;
      }
      for (var i = 0; i < N; i++) {
        if (S.ov[i]) add(i, S.ov[i] === 1 ? "恐慌 override" : "过热 override");
        if (S.rp[i] && !(i && S.rp[i - 1])) add(i, "底部修复开始");
        var cf = S.cf[i] === 1 && !S.ov[i], pc = i && S.cf[i - 1] === 1 && !S.ov[i - 1];
        if (cf && !pc) add(i, "经二次确认（不含 override）的一段的第一天");
      }
      if (F.events) (M.keys || []).forEach(function (k) { if (idxOf[k.date] != null) add(idxOf[k.date], "关键时点 · " + k.note); });
      evs.sort(function (a, b) { return a - b; });
    })();

    // ---- 版面：走势图（主图）在上；勾了副图的项依次往下排；最下面是区间滑块。
    // 叠加的都画在走势图里（用户 12-10：不要在下面另放色带）：趋势档、超跌分级是背景色，温度档给指数线上色
    function geom() {
      var nw = narrow(), L = nw ? 46 : 58;
      // 右边留白只在有东西要写时才留（线尾的名字、右轴、副图的档名）
      var need = sel.ew.o || sel.erp.o || sel.trend.o || SUBS.some(function (k) { return sel[k].s; }), R = need ? (nw ? 40 : 76) : (nw ? 10 : 18);
      var y = 26, h0 = nw ? 190 : cfg.wide && window.innerWidth > 1100 ? cfg.wideH || 450 : 260, P = [{ k: "main", top: y, h: h0 }], SP = [];
      y += h0;
      SUBS.forEach(function (k) {
        if (!sel[k].s) return;
        var rows = k === "evt" ? ["情绪", "事件"] : k === "cell" ? [nw ? "③ / ⑨" : "在 ③ / ⑨"].concat(hl ? ["所选格"] : []) : null;
        y += 34;
        var h = rows ? rows.length * 16 : (nw ? 78 : 96);
        P.push({ k: k, top: y, h: h, rows: rows });
        y += h;
      });
      // 02：整张图的高度由 cfg.fill 定（占满首屏），走势图吃掉副图剩下的；勾掉副图时走势图变高，整张图不缩
      if (cfg.fill && !nw) {
        var d = Math.max(240 - h0, cfg.fill() - (y + 60));
        y += d; P.forEach(function (p, i) { if (i) p.top += d; else p.h += d; });
      }
      var sl = F.zoom ? 24 : 0, slTop = y + 26;
      return { nw: nw, L: L, R: R, P: P, SP: SP, sl: sl, slTop: slTop, H: F.zoom ? slTop + sl + 10 : y + 30 };
    }
    function drawBands() {
      var dpr = window.devicePixelRatio || 1, W = box.clientWidth, H = G.H;
      if (cv.width !== Math.round(W * dpr) || cv.height !== Math.round(H * dpr)) {
        cv.width = Math.round(W * dpr); cv.height = Math.round(H * dpr);
        cv.style.width = W + "px"; cv.style.height = H + "px";
      }
      var g = cv.getContext("2d"), s = win[0], e = win[1], bw = (W - G.L - G.R) / (e - s + 1);
      g.setTransform(dpr, 0, 0, dpr, 0, 0);
      g.clearRect(0, 0, W, H);
      var snap = function (x) { return Math.round(x * dpr) / dpr; };
      // key(i) 相同的连续交易日合成一段；key 为 null 的日子不画。段画在 y 起、高 rowH 的一行里：height(k) 给段高（默认 12），top(k) 给行内上边距（默认居中）
      function runs(key, y, rowH, color, height, top) {
        var i = s;
        while (i <= e) {
          var k = key(i), j = i;
          while (j < e && key(j + 1) === k) j++;
          if (k != null) {
            var h = height ? height(k) : 12, x0 = snap(G.L + (i - s) * bw), x1 = snap(G.L + (j - s + 1) * bw);
            g.fillStyle = color(k);
            g.fillRect(x0, y + (top ? top(k) : (rowH - h) / 2), Math.max(x1 - x0, 1 / dpr), h);
          }
          i = j + 1;
        }
      }
      // 分数副图：只把线越过档界的那一块填上色，中间留白；到没到、到了多久一眼看得出
      function over(p, d, lo, hi, a, b, col) {
        var Y = function (v) { return p.top + p.h * (hi - v) / (hi - lo); }, X = function (i) { return G.L + (i - s + 0.5) * bw; };
        [[a, 0], [b, 2]].forEach(function (q) {
          var y0 = Y(q[0]);
          g.beginPath(); g.moveTo(X(s), y0);
          for (var i = s; i <= e; i++) { var v = d[i]; g.lineTo(X(i), v == null || (q[1] ? v < q[0] : v > q[0]) ? y0 : Y(v)); }
          g.lineTo(X(e), y0); g.closePath(); g.fillStyle = col[q[1]]; g.fill();
        });
      }
      // 拖动中点位可能暂时超出纵轴：画在格子以外的部分裁掉
      function clip(p, f) { g.save(); g.beginPath(); g.rect(G.L, p.top, W - G.L - G.R, p.h); g.clip(); f(); g.restore(); }
      var full = function (h) { return function () { return h; }; }, zero = function () { return 0; };
      var lvKey = function (i) { return S.lv[i] ? S.lv[i] : null; };
      var ovCol = function (k) { return C.ov[k]; };
      var m = G.P[0];
      if (C.plot && C.plot !== "transparent") { g.fillStyle = C.plot; G.P.forEach(function (p) { g.fillRect(G.L, p.top, W - G.L - G.R, p.h); }); }   // 每一格的图底
      // 走势图的背景色（用户 12-10：趋势档、超跌分级叠加时都直接画进走势图的背景，同超跌分级页）。
      // 趋势档：颜色只铺在中证全指这条线的下面，一档一个颜色平涂，线以上留白（12-23 三位评委各自提的画法；验收时去掉了由浓到淡的过渡，免得把深浅读成趋势强弱）：色块面积少一半，别的线多半走在白底上。
      // 底部留一行写档名和天数，再压一条实色认档位。区间长时改画图底细柱（见 lane）。
      // 超跌分级：单独勾时是整高的淡底（同超跌分级页）；和趋势档都勾时只画顶上那一条，免得两种颜色混出图例里没有的第三种。条高 4 / 8 / 12 像素 = 一 / 二 / 三级
      var lh = lane(), ft = foot(), mh = m.h - (ft ? ft + 1 : 0), tlKey = function (i) { return S.tl[i]; };
      if (lh) drawLane(g, G.L, m.top + m.h - lh, W - G.L - G.R, snap);
      else if (sel.trend.o) {
        clip(m, function () { under(g, bw, m, m.top + m.h - ft); });
        runs(tlKey, m.top + m.h - 6, 6, function (k) { return C.t[k]; }, full(6), zero);
        if (ft > 6) names(g, bw, m.top + m.h - 12, W);
      }
      var lvBar = function (y) { runs(lvKey, y, 12, function () { return C.lv; }, function (k) { return 4 * k; }, zero); };
      if (sel.ovs.o) { if (!sel.trend.o) runs(lvKey, m.top, mh, ovCol, full(mh), zero); lvBar(m.top); }
      if (sel.evt.o) clip(m, function () { stems(g, bw, m); });
      ruler(g, W, bw, snap);
      // 副图里画在这一层的：情绪行、③ / ⑨ 行、超跌分级的级别底色和竖条
      G.P.forEach(function (p) {
        if (p.k === "evt") {
          // 情绪：情绪极端度取自哪一侧。热合成较高画在上半行，恐慌合成较高画在下半行（用位置区分，两侧同色）
          runs(function (i) { return S.heat[i] == null || S.panic[i] == null ? null : (S.heat[i] >= S.panic[i] ? 1 : 0); }, p.top, 16,
            function () { return C.ink2; }, function () { return 5; }, function (k) { return k ? 2 : 9; });
        } else if (p.k === "cell") {
          // 在 ③ / ⑨ 的日子：实块 = 经确认，细条 = 未确认
          runs(function (i) { return S.c[i] === 3 || S.c[i] === 9 ? (S.cf[i] === 1 ? 1 : 0) : null; }, p.top, 16,
            function (k) { return k ? C.cf : C.nc; }, function (k) { return k ? 12 : 4; });
          if (hl) runs(function (i) { return S.c[i] === hl ? 1 : null; }, p.top + 16, 16, function () { return C.ink2; });
          // 区间右端是截止日且截止日在 ③ / ⑨ 时，在右侧单独标出它确认与否（实心 = 经确认，空心 = 未确认）：
          // 全历史视图里一天不到半个像素，截止日前后的细条会被旁边的实块盖住
          if (e === N - 1 && (S.c[e] === 3 || S.c[e] === 9)) {
            var mx = W - G.R + 8, my = p.top + 8;
            g.beginPath(); g.arc(mx, my, 3.5, 0, Math.PI * 2);
            if (S.cf[e] === 1) { g.fillStyle = C.ink; g.fill(); }
            else { g.lineWidth = 1.5; g.strokeStyle = C.ink; g.setLineDash([2.2, 1.6]); g.stroke(); g.setLineDash([]); }   // 虚线空心 = 未确认
            // 圈旁写确认与否（「右端圆圈为截止日」见图例）；手机右边只有 40px，写在圈下面
            var cst = S.ov[e] ? "override" : S.cf[e] === 1 ? "经确认" : "未确认";
            g.textBaseline = "middle"; g.fillStyle = C.ink; g.font = "11px " + FONT;
            if (!G.nw) g.fillText(cst, mx + 8, my + 0.5);
            else if (!S.ov[e]) g.fillText(cst, W - G.R + 3, my + 16.5);
          }
        } else if (p.k === "trend") {
          over(p, S.trend, -1, 1, M.p.trend.enter.down, M.p.trend.enter.up, C.zt);
        } else if (p.k === "temp" && !layerHp) {
          over(p, S.temp, 0, 1, M.p.temp.enter.low, M.p.temp.enter.high, C.zm);
        } else if (p.k === "ovs") {
          runs(lvKey, p.top, p.h, ovCol, full(p.h), zero); lvBar(p.top);
          var bwd = Math.max(bw * 0.7, 1 / dpr), nm = Math.max(om.nmax, 1);
          g.fillStyle = C.bar;
          for (var i = s; i <= e; i++) {
            var v = S.ne[i];
            if (!v) continue;
            var hh = Math.min(v, nm) / nm * p.h;
            g.fillRect(snap(G.L + (i - s + 0.5) * bw - bwd / 2), p.top + p.h - hh, bwd, hh);
          }
          var ty = Math.round(p.top + p.h - Math.min(om.x, nm) / nm * p.h) + 0.5;
          g.strokeStyle = C.band; g.lineWidth = 1; g.setLineDash([4, 3]);
          g.beginPath(); g.moveTo(G.L, ty); g.lineTo(W - G.R, ty); g.stroke(); g.setLineDash([]);
          g.fillStyle = C.ink2; g.font = "11px " + FONT; g.textBaseline = "middle";
          g.fillText("x = " + om.x, W - G.R + 6, ty);
        }
      });
      g.strokeStyle = C.line2; g.lineWidth = 1;
      G.P.forEach(function (p) { g.strokeRect(G.L - 0.5, p.top - 0.5, W - G.L - G.R + 1, p.h + 1); });   // 每一格描一圈细框，图和页面的边界利落
      // 固定线也画在这一层：固定、解除、键盘移动固定线都不用让图表库重画
      if (pin >= s && pin <= e) {
        var px = Math.round(G.L + (pin - s + 0.5) * bw);
        g.globalAlpha = 0.9; g.fillStyle = C.ink;
        G.P.forEach(function (q) { g.fillRect(px, q.top, 1, q.h); });
        G.SP.forEach(function (q) { g.fillRect(px, q.top, 1, q.h); });
        g.globalAlpha = 1;
      }
    }
    function runLen(i) { var k = S.tl[i], a = i, b = i; while (a > 0 && S.tl[a - 1] === k) a--; while (b < N - 1 && S.tl[b + 1] === k) b++; return b - a + 1; }
    var TLN = ["下行", "走平", "上行"];
    // 段够宽就在实色条上方写档名和一共几个交易日（段的开头在区间外也算进去），写不下就整个不写；截止日所在的那一段写在图的右边：现在是哪一档、第几天
    function names(g, bw, y, W) {
      var i = win[0];
      g.textBaseline = "alphabetic"; g.font = "12px " + FONT;
      while (i <= win[1]) {
        var k = S.tl[i], j = i, s = k == null ? "" : TLN[k] + " " + runLen(i) + " 天";
        while (j < win[1] && S.tl[j + 1] === k) j++;
        if (s && j !== N - 1 && (j - i + 1) * bw >= g.measureText(s).width + 10) { g.fillStyle = C.ink2; g.fillText(s, G.L + (i - win[0]) * bw + 5, y); }
        i = j + 1;
      }
      if (win[1] === N - 1 && S.tl[N - 1] != null) { g.font = "600 12px " + FONT; g.fillStyle = C.ink; var nt = TLN[S.tl[N - 1]] + " 第 " + runLen(N - 1) + " 天"; if (g.measureText(nt).width > G.R - 5) nt = nt.replace(/ /g, ""); g.fillText(nt, W - G.R + 5, y + 6); }   // 满 100 天时去掉空格才放得下
    }
    // 走势图里某个对数点位画在第几个像素。用图表库这一刻正用着的纵轴（PA）：拖动时纵轴要等手停下来才换，
    // 自己另算一套的话，填色会离开指数线
    var PA = null;
    function yOf() { var pa = PA || priceAxis(win[0], win[1]), p = G.P[0]; return function (v) { return p.top + p.h * (pa.max - v) / (pa.max - pa.min); }; }
    function under(g, bw, m, bot) {
      var Y = yOf(), X = function (i) { return G.L + (i - win[0] + 0.5) * bw; }, i = win[0], e = win[1], R = G.L + (e - win[0] + 1) * bw;
      while (i <= e) {
        var k = S.tl[i], j = i, q;
        while (j < e && S.tl[j + 1] === k) j++;
        if (k != null) {
          var a = i > win[0] ? X(i) - bw / 2 : G.L, b = j < e ? X(j) + bw / 2 : R, mid = function (u, v) { return WAL[u] == null || WAL[v] == null ? null : Y((WAL[u] + WAL[v]) / 2); };
          g.beginPath(); g.moveTo(a, bot);
          var ya = i > win[0] ? mid(i - 1, i) : null, yb = j < e ? mid(j, j + 1) : null;
          if (ya == null && WAL[i] != null) ya = Y(WAL[i]);
          if (ya != null) g.lineTo(a, ya);
          for (q = i; q <= j; q++) if (WAL[q] != null) g.lineTo(X(q), Y(WAL[q]));
          if (yb == null && WAL[j] != null) yb = Y(WAL[j]);
          if (yb != null) g.lineTo(b, yb);
          g.lineTo(b, bot); g.closePath();
          g.fillStyle = alpha(C.t[k], FX.under[k]); g.fill();   // 一档一个颜色平涂：深浅不随点位变，免得读成趋势强弱
        }
        i = j + 1;
      }
    }
    // 三角让开等权全A 之后离中证全指远了：用一根细线连回那天的点位
    function stems(g, bw, m) {
      var Y = yOf();
      [[trig.pan, true, C.pan], [trig.hot, false, C.hot]].forEach(function (q) {
        g.strokeStyle = q[2]; g.lineWidth = 1; g.globalAlpha = 0.75;
        triData(q[0], q[1]).forEach(function (d) {
          var i = d.value[0]; if (i < win[0] || i > win[1]) return;
          var y0 = Y(d.value[1]) + (q[1] ? 13 : -13), y1 = Y(WAL[i]), x = Math.round(G.L + (i - win[0] + 0.5) * bw) + 0.5;
          if (Math.abs(y0 - y1) > 16) { g.beginPath(); g.moveTo(x, y0); g.lineTo(x, y1); g.stroke(); }
        });
        g.globalAlpha = 1;
      });
    }
    // 时间尺：最下面一格的底边是一条黑白相间的尺，一格 = 一年；区间不到约三年时一格 = 一个月，再短一格 = 一周。一段行情多长，数格子就知道。
    // 深浅按年份、月份的单双定，拖动区间时不跳
    var RULE = 4;
    function ruler(g, W, bw, snap) {
      var s = win[0], e = win[1], n = e - s + 1, st = n > 800 ? yStart : n > 70 ? mStart : wStart, p = G.P[G.P.length - 1], y = p.top + p.h + 6, x1 = W - G.R, i = s;
      g.fillStyle = C.plot; g.fillRect(G.L, y, x1 - G.L, RULE);
      while (i <= e) {
        var j = i, d = S.date[i];
        while (j < e && !st[j + 1]) j++;
        var odd = st === yStart ? +d.slice(0, 4) % 2 : st === mStart ? +d.slice(5, 7) % 2 : Math.floor((Date.parse(d) / 864e5 + 3) / 7) % 2;
        if (odd) { var a = snap(G.L + (i - s) * bw); g.fillStyle = C.axis; g.fillRect(a, y, snap(G.L + (j - s + 1) * bw) - a, RULE); }
        i = j + 1;
      }
      g.strokeStyle = C.axis; g.lineWidth = 1; g.strokeRect(G.L + 0.5, y + 0.5, x1 - G.L - 1, RULE - 1);
    }
    // 时间轴刻度：年初一定标（加粗），放得下再标月初，区间很短时标周初；相邻标签留够间距，不靠图表库自动丢标签
    // 趋势档：区间不超过约 5 年时画成走势图的背景；再长时一天不到一个像素，逐日的颜色只剩条形码，改在图底画细柱：每月一根（超过约 10 年时每季一根），
    // 柱子按这段时间里上行、走平、下行的天数占比从上到下分色（没有趋势档的日子不计），白线是一半。每天是哪一档看左侧读数
    var LANE = 32, lgKey = "";
    function lane() { return sel.trend.o && win[1] - win[0] + 1 > 1300 ? LANE : 0; }
    function lgState() { return [!!lane(), byQ(), erpStyle().type].join(); }   // 画法随区间长短变的几项：变了图例要跟着改
    function byQ() { return win[1] - win[0] + 1 > 2700; }
    function newBar(j) { return mStart[j] && (!byQ() || +S.date[j].slice(5, 7) % 3 === 1); }
    function drawLane(g, x, y, w, snap) {
      var s = win[0], e = win[1], bw = w / (e - s + 1), i = s;
      while (i <= e) {
        var j = i, n = [0, 0, 0];
        for (; j <= e && (j === i || !newBar(j)); j++) if (S.tl[j] != null) n[S.tl[j]]++;
        var all = n[0] + n[1] + n[2], x0 = snap(x + (i - s) * bw), x1 = snap(x + (j - s) * bw) - (j <= e ? 1 : 0), top = y;
        if (all) [2, 1, 0].forEach(function (k) { var h = n[k] / all * LANE; g.fillStyle = C.tm[k]; g.fillRect(x0, top, Math.max(x1 - x0, 0.5), h); top += h; });
        i = j;
      }
      g.fillStyle = C.plot; g.globalAlpha = 0.8; g.fillRect(x, y + LANE / 2 - 0.5, w, 1); g.globalAlpha = 1;
    }
    function foot() { return lane() || (sel.trend.o ? (G.nw ? 6 : 20) : 0); }   // 走势图底部让给趋势档的高度：图底细柱，或背景底部的档名和实色
    function rise(a, b, pad) { var f = foot() + (pad || 0); return f ? a - (b - a) * (f + 4) / (G.P[0].h - f - 4) : a; }   // 纵轴下限往下放一点，线不压到这一条上
    var ticks = {};
    function calcTicks() {
      ticks = {};
      var s = win[0], e = win[1], span = e - s + 1, bw = (box.clientWidth - G.L - G.R) / span;
      var gap = Math.ceil((G.nw ? 36 : 46) / bw), chosen = [], i;
      function add(i) { for (var k = 0; k < chosen.length; k++) if (Math.abs(chosen[k] - i) < gap) return; chosen.push(i); ticks[i] = 1; }
      for (i = s; i <= e; i++) if (yStart[i] && i > 0) add(i);
      if (span <= 800) for (i = s; i <= e; i++) if (mStart[i]) add(i);
      if (span <= 70) for (i = s; i <= e; i++) if (wStart[i]) add(i);
      if (!chosen.length) add(s);
    }
    function tickOn(i) { return !!ticks[i]; }
    function tickText(v) {
      var i = idxOf[v];   // 这里收到的第二个参数是第几个标签，不是第几个交易日
      if (yStart[i] && i > 0) return "{y|" + v.slice(0, 4) + "}";
      return mStart[i] && i > 0 ? (+v.slice(5, 7)) + "月" : v.slice(5);
    }
    function xAxis(gi, last) {
      return {
        id: "x" + gi, type: "category", gridIndex: gi, data: S.date, boundaryGap: true,
        axisLine: { show: !!gi, lineStyle: { color: C.line2 } }, axisTick: { show: false },
        axisLabel: last ? { show: true, margin: 15, color: C.axis, fontSize: 11, interval: function (i) { return tickOn(i); }, formatter: tickText,
          rich: { y: { color: C.ink2, fontWeight: 600, fontSize: 11 } } } : { show: false },
        splitLine: { show: true, interval: function (i) { return yStart[i] && i > 0; }, lineStyle: { color: C.grid } },
        axisPointer: { label: { show: !!last } }
      };
    }
    // 前段 / 后段的分界（02）：评估里后段起始日（可能是休市日）之后的第一个交易日
    var splitIdx = -1;
    if (F.split) for (var si = 0; si < N; si++) if (S.date[si] >= M.p.split) { splitIdx = si; break; }
    function splitLine() {
      return splitIdx > 0 && splitIdx >= win[0] && splitIdx <= win[1] ? [{ xAxis: splitIdx, lineStyle: { color: C.split, type: [6, 4], width: 1 },
        label: { show: true, formatter: "前段 | 后段", position: "end", distance: 3, color: C.ink2, fontSize: 11, fontFamily: FONT } }] : [];
    }
    // 走势图的纵轴：对数刻度，按区间内（含勾上的等权全A）的高低定上下限和整数刻度
    function ewK(s) {
      for (var i = s; i <= win[1]; i++) if (S.wa[i] > 0 && S.ew[i] > 0) return S.wa[i] / S.ew[i];
      return 0;
    }
    function priceAxis(s, e) {
      var lo = Infinity, hi = -Infinity, k = sel.ew.o ? ewK(s) : 0, i, v;
      for (i = s; i <= e; i++) {
        v = S.wa[i]; if (v > 0) { if (v < lo) lo = v; if (v > hi) hi = v; }
        if (k) { v = S.ew[i] * k; if (v > 0) { if (v < lo) lo = v; if (v > hi) hi = v; } }
      }
      if (!(lo < hi)) { lo = lo > 0 && lo < Infinity ? lo : 1000; hi = lo * 1.2; lo /= 1.2; }
      lo *= 0.97; hi *= 1.03;
      var a = Math.log(lo), b = Math.log(hi), up = sel.evt.o ? 32 : sel.ovs.o ? 14 : 0;   // 上下各留出三角和次数的位置
      var ft = foot() + (sel.evt.o ? 32 : 0);
      b += (b - a) * up / (G.P[0].h - up - (ft ? ft + 4 : 0));   // 按让出图底以后剩下的高度算，图顶才真的留够这么多像素
      return { min: rise(a, b, sel.evt.o ? 32 : 0), max: b, ticks: niceTicks(lo, hi).map(Math.log) };
    }
    function gridLines(pa) {
      return pa.ticks.map(function (t) { return { yAxis: t, lineStyle: { color: C.grid, type: "solid", width: 1 }, label: { show: false } }; });
    }
    // 图表库抽稀（lttb）时遇到没有数据的日子会取错点，画出一条横穿全图的斜线（12-23 查出：股债性价比 2015 年才有、超跌分级页 2007 年以前没有温度分）。
    // 两头没有数据的日子不给它，每个点带上自己是第几天；中间有缺口的这条线不抽稀
    function feed(a) {
      var i = 0, j = a.length - 1, no = function (v) { return v == null || v !== v; }, out = [], q;
      while (i <= j && no(a[i])) i++;
      while (j >= i && no(a[j])) j--;
      for (q = i; q <= j; q++) { if (no(a[q])) return { data: a, sampling: "none" }; out.push([q, a[q]]); }
      return { data: out.length === a.length ? a : out, sampling: "lttb" };
    }
    function ewData(s) { var k = ewK(s); return S.ew.map(function (v) { return k && v > 0 ? Math.log(v * k) : null; }); }
    // 中证全指是图上的主线：最粗，最上层。外晕和线下的渐隐面积由 --c-glow、--c-fill 定，0 = 不画。
    // 区间超过一年（约 260 个交易日）时外晕和面积都不画：十字线每动一下整张图都要重画，全区间时单帧已在 50 ms 上下（12-08 实测）
    function triSize() { return win[1] - win[0] > 1300 ? 12 : 14; }
    function outer(i, pan, ew, near) {   // 三角贴着哪个点位：两条指数线挨得近时让开更外侧的那条；离得远时不会压到，仍贴着中证全指
      var a = WAL[i], b = ew && ew[i] != null && Math.abs(ew[i] - a) < near ? ew[i] : a;
      return Math[pan ? "min" : "max"](a, b);
    }
    // 同类触发点横着挨得太近（不到一个三角宽）时合成一个，画在最低（恐慌）或最高（过热）的那天，旁边写次数；放大以后自动分开。
    // 标记离它代表的每一天不超过约一个三角宽：两个三角还会压住时，先把其中一个挪到自己那几天里的另一天，挪不开才合并，不一路连着并
    // （12-23 验收：连着并会把 2015 年的恐慌并到 2016 年）。次数压到旁边的三角或次数时换到左边、右边写。
    // 只合并区间里的：区间外的照样逐个给图表库（拖动时会露出来），但不并、不计数
    function triData(idx, pan) {
      var ew = sel.ew.o ? ewData(win[0]) : null, pa = priceAxis(win[0], win[1]), near = 34 * (pa.max - pa.min) / G.P[0].h, sz = triSize(), pw = box.clientWidth - G.L - G.R,
        bw = pw / (win[1] - win[0] + 1), ph = G.P[0].h / (pa.max - pa.min), out = [], off = [];
      var X = function (i) { return (i - win[0] + 0.5) * bw; }, Y = function (i) { return outer(i, pan, ew, near); }, T = function (i) { return -Y(i) * ph; };   // T：往下为正的像素
      var best = function (ds, lo, hi) {   // 这几天里最低（最高）的一天；给了 lo、hi 时只在这段横坐标里找，找不到是 -1
        var r = -1; ds.forEach(function (i) { if (X(i) >= lo && X(i) <= hi && (r < 0 || (pan ? Y(i) < Y(r) : Y(i) > Y(r)))) r = i; }); return r;
      };
      var hit = function (i, j) { return Math.abs(X(i) - X(j)) < sz && Math.abs(T(i) - T(j)) < sz; };
      idx.forEach(function (i) {
        if (WAL[i] == null) return;
        var g = out[out.length - 1];
        if (i < win[0] || i > win[1]) off.push({ value: [i, Y(i)], n: 1, a: i, b: i });
        else if (g && (i - g.ds[0]) * bw < sz + 2) g.ds.push(i);
        else out.push({ ds: [i] });
      });
      out.forEach(function (g) { g.r = best(g.ds, -1e9, 1e9); });
      for (var j = 1; j < out.length; j++) {
        var a = out[j - 1], b = out[j];
        if (!hit(a.r, b.r)) continue;
        var br = best(b.ds, X(a.r) + sz, 1e9), ar = best(a.ds, -1e9, X(b.r) - sz), aOk = ar >= 0 && (j < 2 || !hit(out[j - 2].r, ar));
        if (br >= 0 && (!aOk || (pan ? Y(a.r) <= Y(b.r) : Y(a.r) >= Y(b.r)))) b.r = br;
        else if (aOk) a.r = ar;
        else { a.ds = a.ds.concat(b.ds); a.r = best(a.ds, X(b.ds[b.ds.length - 1]) - sz - 2, X(a.ds[0]) + sz + 2); if (a.r < 0) a.r = best(a.ds, -1e9, 1e9); out.splice(j, 1); j = Math.max(0, j - 2); }
      }
      // 次数写在哪一边：先试尖的反面，再右、左，再往外一行；都压住时用第一种
      var dir = pan ? 1 : -1, boxes = out.map(function (g) { var x = X(g.r), y = T(g.r) + 13 * dir; return [x - sz / 2, y - sz / 2, x + sz / 2, y + sz / 2]; }), put = [];
      var clash = function (q) { var f = function (o) { return q[0] < o[2] && q[2] > o[0] && q[1] < o[3] && q[3] > o[1]; }; return q[0] < 0 || q[2] > pw || q[1] < -pa.max * ph || q[3] > -pa.min * ph - foot() || boxes.some(f) || put.some(f); };
      return out.map(function (g) {
        var n = g.ds.length, d = { value: [g.r, Y(g.r)], n: n, a: g.ds[0], b: g.ds[n - 1] };
        if (n < 2) return d;
        var w = n > 9 ? 21 : 15, x = X(g.r), y = T(g.r) + 13 * dir, h = sz / 2 + 1, v = function (k) { return [x - w / 2, y + dir * (h + 6 + k) - 6, x + w / 2, y + dir * (h + 6 + k) + 6]; },
          c = [[pan ? "bottom" : "top", 0, v(0)], ["right", 0, [x + h, y - 6, x + h + w, y + 6]], ["left", 0, [x - h - w, y - 6, x - h, y + 6]], [pan ? "bottom" : "top", 13 * dir, v(13)]],
          t = c.filter(function (q) { return !clash(q[2]); })[0] || c[0];
        put.push(t[2]);
        d.label = { show: true, formatter: "×" + n, position: t[0], offset: [0, t[1]], distance: 1, color: pan ? C.pan : C.hot, fontSize: 12, fontWeight: 600, fontFamily: FONT, textBorderColor: C.evb, textBorderWidth: 3 };
        return d;
      }).concat(off);
    }
    // 股债性价比的数据早于截止日就停了：线尾画个空心圈，写明数据到哪天，不让线断得不明不白
    var erpLast = -1; for (var ei = N - 1; ei >= 0 && erpLast < 0; ei--) if (S.erp && S.erp[ei] != null) erpLast = ei;
    function erpEnd() {
      var on = erpLast >= win[0] && erpLast < win[1], room = (win[1] - erpLast) * (box.clientWidth - G.L - G.R) / (win[1] - win[0] + 1) > 84;   // 离右边太近写不下字时只画圈，日期看图例和读数
      return { silent: true, animation: false, symbol: "circle", symbolSize: 6, itemStyle: { color: C.plot, borderColor: C.erp, borderWidth: 1.5 },
        label: { show: true, position: "right", distance: 5, formatter: on && room ? "数据到 " + S.date[erpLast].slice(5) : "", color: C.erp, fontSize: 12, fontFamily: FONT, textBorderColor: C.plot, textBorderWidth: 3 },
        data: on ? [{ coord: [erpLast, S.erp[erpLast]] }] : [] };
    }
    // 股债性价比走右轴：约 3 年以内画虚线，颜色之外多一种区分；再长时来回太密，虚线会碎，改细实线并放淡，不盖两条指数线（副图里那条不淡）；约 3 ~ 5 年时线下还有填色，少淡一点才看得清
    function erpStyle() { var n = win[1] - win[0] + 1; return { color: C.erp, width: n > 1300 ? 1 : LW.erp, type: n > 800 ? "solid" : [6, 3], opacity: n > 1300 ? FX.back : n > 800 ? FX.back3 : 1 }; }
    function erpLn() { return erpStyle().type === "solid" ? "erp" : "erp erp-d"; }
    function erpCase() { var n = win[1] - win[0] + 1; return { color: C.casing, width: n > 800 && n <= 1300 ? LW.erp + 2 * LW.casing : 0 }; }
    function thin(w) { return win[1] - win[0] > 1300 ? Math.max(1.1, w * 0.72) : w; }   // 一天不到一个像素时线细一档，免得糊成一团
    function waLine(s, e) {
      var on = e - s <= 260;
      return { color: C.wa, width: thin(LW.wa), shadowBlur: on && FX.glow ? 8 : 0, shadowColor: on && FX.glow ? alpha(C.wa, FX.glow) : "transparent" };
    }
    function waArea(s, e) {   // 透明度 0 时图表库整块跳过不画
      return { origin: "start", opacity: FX.fill && e - s <= 260 ? 1 : 0,
        color: new E.graphic.LinearGradient(0, 0, 0, 1, [{ offset: 0, color: alpha(C.wa, FX.fill) }, { offset: 1, color: alpha(C.wa, 0) }]) };
    }
    function zone(lo, hi, name, color, op) {
      return [{ yAxis: lo, name: name, itemStyle: { color: color || C.ink3, opacity: op || 0 } }, { yAxis: hi }];
    }
    // 温度分副图右侧的档名（越界部分的填色在 drawBands 里）
    function tempZones() {
      var mp = M.p.temp.enter;
      return [zone(mp.high, 1, "高温"), zone(mp.low, mp.high, "常温"), zone(0, mp.low, "低温")];
    }
    function title(t, u, y) {
      return { text: "{t|" + t + "}" + (u ? "{u|  " + u + "}" : ""), left: G.L, top: y - 21, padding: 0,
        textStyle: { rich: { t: { color: C.ink, fontWeight: 600, fontSize: 12, fontFamily: FONT }, u: { color: C.ink3, fontSize: 12, fontFamily: FONT } } } };
    }
    // 图题后面的说明在图例里都有，写不下就少写几项；「前段 | 后段」的标签也在这一行，不让两边的字碰上。
    // 股债性价比没到区间右端时，「只到哪天」一定写出来
    function mainTitle() {
      var name = cfg.title0 || "中证全指", bars = lane() ? "图底细柱 = 每" + (byQ() ? "季" : "月") + "各档天数占比，中线 50%" : "", en = cfg.erpName || "股债性价比",
        late = sel.erp.o && erpLast >= 0 && erpLast < win[1] ? "只到 " + S.date[erpLast].slice(5) : "", log = "对数刻度", tc = sel.temp.o ? "线色 = 温度档" : "", ax = sel.erp.o ? "右轴 " + en : "", U;
      if (late) U = (G.nw ? [] : [[bars, log, tc, ax + "（" + late + "）"], [bars, log, ax + "（" + late + "）"]]).concat([[bars, en + late], [en + late], [en.replace("股债", "") + late]]);
      else U = G.nw ? [[bars], []] : [[bars, log, tc, ax], [bars, log, tc], [bars, log], [bars || log]];
      U = U.map(function (u) { return u.filter(Boolean).join(" · "); });
      // 三种摆法：全写在分界线左边；名字在左、说明在右；连名字都放不下，一起挪到右边
      var pw = box.clientWidth - G.L - G.R, end = pw + (G.nw || sel.erp.o ? 0 : 60), sx = splitIdx > win[0] && splitIdx <= win[1] ? (splitIdx - win[0]) / (win[1] - win[0]) * pw : -1, nm = wide(name);
      var fit = function (room) { return U.filter(function (u) { return (u ? wide("  " + u) : 0) <= room; })[0]; };
      var u = fit((sx < 0 ? end : sx - 40) - nm), x = 0, gap = 0;
      if (sx >= 0 && (u == null || nm > sx - 31)) {
        if (nm > sx - 31) { x = sx + 34; u = fit(end - x - nm); }
        else { gap = sx + 28 - nm; u = fit(end - sx - 28); }
      }
      if (u == null) u = U[U.length - 1];
      var t = title(name, u, G.P[0].top);
      t.left = G.L + x;
      t.textStyle.rich.s = { width: gap };
      if (gap) t.text = "{t|" + name + "}{s| }{u|  " + u + "}";
      return t;
    }
    function wide(s) { return s.replace(/[^\x00-\xff]/g, "aa").length * 6; }   // 12px 字的大致宽度：汉字 12，其余 6
    function tempLine() { return layerHp ? { color: C.ink3, width: 1 } : { color: C.te, width: LW.sub }; }
    function option() {
      G = geom();
      calcTicks();
      var s = win[0], e = win[1], P = G.P, n = P.length;
      var tp = M.p.trend.enter, mp = M.p.temp.enter;
      var line = function (id, name, xi, yi, data, st) {
        var f = feed(data);
        return { id: id, name: name, type: "line", xAxisIndex: xi, yAxisIndex: yi, data: f.data, symbol: "none", showSymbol: false, sampling: f.sampling,
          animation: false, connectNulls: false, lineStyle: st, itemStyle: { color: st.color },
          emphasis: { focus: "series", lineStyle: { width: st.width } }, blur: { lineStyle: { opacity: 0.3 } } };
      };
      var caseOf = function (id, xi, yi, data, w, z) {
        var o = line(id, "", xi, yi, data, { color: C.casing, width: thin(w) + 2 * LW.casing });
        o.silent = true; o.z = z; o.emphasis = { disabled: true };
        return o;
      };
      var ml = function (extra) { return { z: 1, silent: true, symbol: "none", animation: false, label: { show: false }, data: extra }; };
      var bl = function (v) { return { yAxis: v, lineStyle: { color: C.band, type: [3, 3], width: 1 } }; };
      var ma = function (zs) { return { silent: true, animation: false, data: zs,
        label: { show: true, position: "right", distance: 6, color: C.ink3, fontSize: 11, fontFamily: FONT } }; };
      var yv = function (gi, min, max, tks, f) {
        return { id: "y" + (gi + 1), type: "value", gridIndex: gi, min: min, max: max, axisLine: { show: false }, axisTick: { show: false }, splitLine: { show: false },
          axisLabel: { color: C.axis, fontSize: 11, fontFamily: FONT, customValues: tks, formatter: f } };
      };
      var yc = function (gi, rows) {
        return { id: "y" + (gi + 1), type: "category", gridIndex: gi, data: rows, inverse: true, axisLine: { show: false }, axisTick: { show: false }, splitLine: { show: false },
          axisLabel: { color: C.axis, fontSize: 11, fontFamily: FONT, interval: 0 } };
      };
      var num = function (sign) { return function (v) { return fmt(v, v % 1 ? 2 : 0, sign); }; };
      var pc = function (v) { return Math.round(v * 100) + "%"; };
      var dummy = function (gi) { return { id: "d" + gi, type: "line", xAxisIndex: gi, yAxisIndex: gi + 1, data: [], silent: true, animation: false }; };
      var pick = function (idx, row) { return idx.map(function (i) { return [i, row]; }); };
      var titles = [], series = [], yAxes = [], grids = [], xAxes = [];
      P.forEach(function (p, gi) {
        grids.push({ left: G.L, right: G.R, top: p.top, height: p.h, containLabel: false });
        xAxes.push(xAxis(gi, gi === n - 1));
      });
      // ---- 走势图
      var pa = PA = priceAxis(s, e);
      yAxes.push({ id: "y0", type: "value", gridIndex: 0, min: pa.min, max: pa.max, axisLine: { show: false }, axisTick: { show: false }, splitLine: { show: false },
        axisLabel: { color: C.axis, fontSize: 11, fontFamily: FONT, customValues: pa.ticks, formatter: function (v) { return fmt(Math.exp(v), 0); } } });
      yAxes.push({ id: "y1", type: "value", gridIndex: 0, position: "right", min: rise(0, 1), max: 1, axisLine: { show: false }, axisTick: { show: false }, splitLine: { show: false },
        name: sel.erp.o && !G.nw ? cfg.erpName || "股债性价比" : "", nameGap: 9, nameTextStyle: { color: C.erp, fontSize: 12, fontWeight: 600, fontFamily: FONT, align: "left", padding: [0, 0, 0, 6] },
        axisLabel: { show: sel.erp.o, color: C.erp, fontSize: 11, fontFamily: FONT, customValues: [0, 0.5, 1], formatter: pc } });
      titles.push(mainTitle());
      var wa = line("wa", cfg.waName || "中证全指", 0, 0, WAL, waLine(s, e));
      wa.areaStyle = waArea(s, e);
      // 温度档叠加：指数线按当天的温度档上色（低温 / 常温 / 高温，温度档的三个色）。画法：本色线收起，按温度档切成三条线，
      // 每段多带下一天的点，三条线首尾相接看起来是一条；没有温度档的日子（超跌分级页 2007 年以前）仍是本色线。图表库的 common 包没有分段上色的 visualMap
      var tempLines = [];
      if (sel.temp.o) {
        var noT = WAL.map(function (v, i) { return S.ml[i] == null || (i && S.ml[i - 1] == null) ? v : null; });
        wa.data = S.ml.some(function (x) { return x == null; }) ? noT : WAL.map(function () { return null; });
        var fw = feed(wa.data); wa.data = fw.data; wa.sampling = fw.sampling;
        [0, 1, 2].forEach(function (k) {
          var d = WAL.map(function (v, i) { return S.ml[i] === k || (i && S.ml[i - 1] === k) ? v : null; });
          var t = line("wt" + k, "温度档 · " + ["低温", "常温", "高温"][k], 0, 0, d, { color: k === 1 ? C.wa : C.m[k], width: thin(LW.wa) });   // 常温用主线本来的墨色：只有低温、高温才上色
          delete t.sampling;
          t.z = 3;
          tempLines.push(t);
        });
      }
      wa.markLine = { z: 1, silent: true, symbol: "none", animation: false, label: { show: false }, data: gridLines(pa).concat(splitLine()) };
      wa.z = 3;
      if (LW.casing) series.push(caseOf("wa0", 0, 0, WAL, LW.wa, 3));
      series.push(wa);
      tempLines.forEach(function (t) { series.push(t); });
      if (sel.ew.o) {
        var ew = line("ew", "等权全A", 0, 0, ewData(s), { color: C.ew, width: thin(LW.ew) });
        // 两条线的名字写在右端（窄屏放不下，线型看图例）
        [wa, ew].forEach(function (x) { x.endLabel = { show: !G.nw, formatter: "{a}", color: x.lineStyle.color, fontSize: 12, fontWeight: 600, fontFamily: FONT, distance: 6 }; x.labelLayout = { moveOverlap: "shiftY" }; });
        if (LW.casing) series.push(caseOf("ew0", 0, 0, ew.data, LW.ew, 2));
        series.push(ew);
      }
      // 指数线按温度档上色时，本色线的数据大多是空的，线尾名字会落到别处：不写（看图例）
      if (sel.temp.o) wa.endLabel = { show: false };
      // 股债性价比来回最密：排在两条指数线下面，区间长时收细，不盖主线
      if (sel.erp.o && LW.casing) { var ec = caseOf("erp0", 0, 1, S.erp, LW.erp, 1.4); ec.lineStyle = erpCase(); series.push(ec); }
      if (sel.erp.o) { var er = line("erp", cfg.erpName || "股债性价比", 0, 1, S.erp, erpStyle()); er.z = 1.5; er.markPoint = erpEnd(); series.push(er); }
      if (sel.evt.o) {
        // 触发点标在指数线上（用户 12-10）：恐慌 ▲ 在线下、尖朝上指着低点（--ev-pan，同「需要注意」），过热 ▼ 在线上、尖朝下指着高点（--ev-hot，同「高温」）；
        // 放大到 14px（区间超过约 5 年时 11px）、描一圈图底色，压在背景色和线上也看得清；同时画着等权全A 时让开两条线里更外侧的那条，不压线。形状同事件行和图例
        var tri = function (id, idx, pan) {
          return { id: id, type: "scatter", xAxisIndex: 0, yAxisIndex: 0, silent: true, animation: false, symbol: "triangle", symbolRotate: pan ? 0 : 180, symbolSize: triSize(),
            symbolOffset: [0, pan ? 13 : -13], itemStyle: { color: pan ? C.pan : C.hot, borderColor: C.evb, borderWidth: 1.5, opacity: 1 }, z: 6,
            data: triData(idx, pan) };
        };
        series.push(tri("tp", trig.pan, true), tri("th", trig.hot, false));
      }
      // ---- 副图
      P.forEach(function (p, gi) {
        if (!gi) return;
        var yi = gi + 1;
        if (p.k === "trend") {
          yAxes.push(yv(gi, -1, 1, [-1, tp.down, tp.up, 1], num(true)));
          titles.push(title("趋势分", G.nw ? "" : "−1 ~ +1，±" + fmt(tp.up, 2) + " 分档", p.top));
          var tr = line("trend", "趋势分", gi, yi, S.trend, { color: C.tr, width: LW.sub });
          tr.markLine = ml([bl(tp.up), bl(tp.down)]);
          tr.markArea = ma([zone(tp.up, 1, "上行"), zone(tp.down, tp.up, "走平"), zone(-1, tp.down, "下行")]);
          series.push(tr);
        } else if (p.k === "temp") {
          yAxes.push(yv(gi, 0, 1, [0, mp.low, mp.high, 1], num(false)));
          titles.push(title("温度分", G.nw ? "" : "0 ~ 1，" + fmt(mp.low, 2) + " / " + fmt(mp.high, 2) + " 分档", p.top));
          var te = line("temp", "温度分", gi, yi, S.temp, tempLine());
          te.markLine = ml([bl(mp.low), bl(mp.high)]);
          te.markArea = ma(tempZones());
          te.markArea.label.show = !layerHp;
          series.push(te);
          if (F.layerHp) {
            // 热合成、恐慌合成（02 的「热 / 恐慌合成」按钮）：叠加时温度分的线淡下去、分档底色收起，这两条线不按 0.33 / 0.66 分档
            var h = line("heat", "热合成", gi, yi, S.heat, { color: C.hp, width: LW.sub });
            var pn = line("panic", "恐慌合成", gi, yi, S.panic, { color: C.pn, width: LW.sub, type: [4, 3] });
            [h, pn].forEach(function (x) {
              x.endLabel = { show: true, formatter: function (q) { return q.seriesName.slice(0, -2); }, color: C.ink2, fontSize: 11, fontFamily: FONT, distance: 6 };
              x.labelLayout = { moveOverlap: "shiftY" };
            });
            series.push(h, pn);
          }
        } else if (p.k === "evt") {
          yAxes.push(yc(gi, p.rows));
          titles.push(title("恐慌 / 过热与底部修复", G.nw ? "" : "连续几天只标第一天", p.top));
          series.push(
            { id: "ep", type: "scatter", xAxisIndex: gi, yAxisIndex: yi, silent: true, animation: false, symbol: "triangle", symbolSize: 11,
              itemStyle: { color: C.pan, borderColor: C.evb, borderWidth: 1, opacity: 1 }, z: 3, data: pick(trig.pan, 1) },
            { id: "eh", type: "scatter", xAxisIndex: gi, yAxisIndex: yi, silent: true, animation: false, symbol: "triangle", symbolRotate: 180, symbolSize: 11,
              itemStyle: { color: C.hot, borderColor: C.evb, borderWidth: 1, opacity: 1 }, z: 3, data: pick(trig.hot, 1) },
            { id: "er", type: "scatter", xAxisIndex: gi, yAxisIndex: yi, silent: true, animation: false, symbol: "emptyCircle", symbolSize: 7,
              itemStyle: { color: C.ink, borderWidth: 1.5 }, z: 3, data: pick(trig.rep, 1) });
        } else if (p.k === "cell") {
          yAxes.push(yc(gi, p.rows));
          titles.push(title("③ / ⑨", G.nw ? "" : "实块 = 经确认，细条 = 未确认" + (hl ? "；下一行是所选格" : ""), p.top));
          series.push(dummy(gi));
        } else if (p.k === "ovs") {
          yAxes.push(yv(gi, 0, Math.max(om.nmax, 1), [0, om.nmax], num(false)));
          titles.push(title("超跌分级", G.nw ? "" : "进入 " + om.ext + " 分位的指标个数，底色是级别", p.top));
          series.push(dummy(gi));
        } else if (p.k === "erp") {
          yAxes.push(yv(gi, 0, 1, [0, 0.5, 1], pc));
          titles.push(title(cfg.erpName || "股债性价比", G.nw ? "" : "0 ~ 100%，越高越偏多", p.top));
          var r2 = line("erp2", cfg.erpName || "股债性价比", gi, yi, S.erp, erpStyle());
          r2.markLine = ml([bl(0.5)]);
          series.push(r2);
        }
      });
      var ids = P.map(function (p, gi) { return gi; });
      var o = {
        animation: false, backgroundColor: "transparent", textStyle: TXT, title: titles,
        legend: { show: false, data: ["热合成", "恐慌合成"], selected: { "热合成": layerHp, "恐慌合成": layerHp } },
        grid: grids, series: series, xAxis: xAxes, yAxis: yAxes,
        // 类目轴的十字线本来就落在交易日上（图表库对类目轴不做 snap），和点选用的是同一个「像素 → 第几个交易日」的换算
        tooltip: { trigger: "axis", showContent: false, axisPointer: { type: "line", animation: false, lineStyle: { color: C.main, width: 1, type: "solid" } } },
        axisPointer: { link: [{ xAxisIndex: "all" }], label: { backgroundColor: C.raised, color: C.ink, borderColor: alpha(C.main, 0.45), borderWidth: 1, fontSize: 11, fontFamily: FONT, padding: [3, 6] } },
        dataZoom: [{ id: "dzi", type: "inside", xAxisIndex: ids, startValue: s, endValue: e, minValueSpan: 20, zoomOnMouseWheel: F.zoom ? "ctrl" : false,
          moveOnMouseMove: !!F.zoom, moveOnMouseWheel: false, preventDefaultMouseMove: false, zoomLock: !F.zoom }]
      };
      if (F.box) o.toolbox = { show: true, top: -60, feature: { dataZoom: { xAxisIndex: ids, yAxisIndex: false } } };
      if (F.zoom) o.dataZoom.push({ id: "dzs", type: "slider", xAxisIndex: ids, startValue: s, endValue: e, minValueSpan: 20, left: G.L, right: G.R, top: G.slTop, height: G.sl,
        borderColor: C.line2, backgroundColor: C.sunken, fillerColor: alpha(C.main, 0.08), brushSelect: true, showDetail: true, moveHandleSize: 6,
        dataBackground: { lineStyle: { color: C.ink3, width: 0.6, opacity: 0.8 }, areaStyle: { color: C.ink3, opacity: 0.14 } },
        selectedDataBackground: { lineStyle: { color: C.ink2, width: 0.8 }, areaStyle: { color: C.ink2, opacity: 0.2 } },
        handleStyle: { color: C.raised, borderColor: C.ink3 }, moveHandleStyle: { color: C.ink3, opacity: 0.5 },
        emphasis: { handleStyle: { borderColor: C.main }, moveHandleStyle: { color: C.main, opacity: 0.8 } },
        textStyle: { color: C.ink2, fontSize: 11, fontFamily: FONT } });
      return o;
    }

    // ---- 图例（用户 12-10：勾了哪些就列哪些，每种颜色、线型、符号都写明是什么）。走势图上的在前，副图的按从上到下的顺序在后；
    // 小样的颜色与图上相同（style.css 的 .mch-*，同一组令牌）
    function legend() {
      lgKey = lgState();
      if (!cfg.lg) return;
      var tp = M.p.trend.enter, mp = M.p.temp.enter, wn = cfg.waName || "中证全指", en = cfg.erpName || "股债性价比";
      var lvn = cfg.ovsNames || { 1: "一级", 2: "二级", 3: "三级" };
      var ln = function (c) { return '<i class="ln ' + (c || "") + '"></i>'; };
      var sw = function (c) { return '<i class="sw ' + c + '"></i>'; };
      var tri = function (pan) { return '<svg class="ic" viewBox="0 0 10 10" aria-hidden="true"><path class="' + (pan ? "ev-pan" : "ev-hot") + '" d="' + (pan ? "M1 8h8l-4-7z" : "M1 2h8l-4 7z") + '"/></svg>'; };   // ▲ 恐慌、▼ 过热
      var rep = '<svg class="ic" viewBox="0 0 10 10" aria-hidden="true"><circle class="ev-rep" cx="5" cy="5" r="3"/></svg>';
      var g = [];   // [组名, [[小样, 文字], …]]
      var main = sel.temp.o ? [[ln("mch-lm0"), "低温"], [ln(), "常温（本色）"], [ln("mch-lm2"), "高温"]] : [[ln(), wn + "（对数刻度）"]];
      g.push([sel.temp.o ? "走势图 · " + wn + "（线色 = 温度档）" : "走势图", main]);
      if (sel.ew.o) g[0][1].push([ln("ew"), "等权全A（与" + wn + "同起点）"]);
      if (sel.erp.o) g[0][1].push([ln(erpLn()), en + "（按右轴 0–100% 读" + (erpLast < N - 1 ? "，数据到 " + S.date[erpLast].slice(5) : "") + "）"]);
      if (sel.trend.o) g.push([lane() ? "图底细柱 · 趋势档每" + (byQ() ? "季" : "月") + "天数占比（中线 50%）" : "线下的颜色 · 趋势档", [2, 1, 0].map(function (k) { return [sw((lane() ? "mch-tm" : "mch-bt") + k), ["下行", "走平", "上行"][k]]; })]);
      if (sel.ovs.o) g.push([(sel.trend.o ? "图顶短条" : "背景") + " · 超跌分级", [1, 2, 3].map(function (k) { return [sw("mch-bo" + k + (sel.trend.o ? " mch-bo top" : "")), lvn[k]]; })]);
      if (sel.evt.o) g.push(["触发点（连续几天只标第一天）", [[tri(true), "恐慌 override（线下，尖朝上）"], [tri(false), "过热 override（线上，尖朝下）"]]]);
      SUBS.forEach(function (k) {
        if (!sel[k].s) return;
        if (k === "trend") g.push(["副图 · 趋势分", [[ln(), "趋势分（−1 ~ +1）"], [sw("mch-zt2"), "上行区"], [sw("mch-zt0"), "下行区"], [ln("mch-dash"), "档界 ±" + fmt(tp.up, 2)]]]);
        else if (k === "temp") g.push(["副图 · 温度分", [[ln(layerHp ? "mch-dim" : ""), "温度分（0 ~ 1）"], [sw("mch-zm2"), "高温区"], [sw("mch-zm0"), "低温区"],
          [ln("mch-dash"), "档界 " + fmt(mp.low, 2) + " / " + fmt(mp.high, 2)]].concat(layerHp ? [[ln(), "热合成"], [ln("mch-dsh"), "恐慌合成"]] : [])]);
        else if (k === "evt") g.push(["副图 · 恐慌 / 过热与底部修复", [[tri(true), "恐慌 override"], [tri(false), "过热 override"], [rep, "底部修复开始"],
          ['<i class="sk-d h"></i>', "情绪行：热合成较高"], ['<i class="sk-d p"></i>', "恐慌合成较高"]]]);
        else if (k === "cell") g.push(["副图 · ③ / ⑨", [['<i class="lgb on"></i>', "经二次确认（含 override）"], ['<i class="lgb off"></i>', "未确认"],
          ['<svg class="ic cf-end" viewBox="0 0 10 10" aria-hidden="true"><circle class="off" cx="5" cy="5" r="3.5"/></svg>', "右端圆圈 = 截止日（虚线空心 = 未确认）"]]
          .concat(hl ? [[sw("mch-hl"), "所选格的日子"]] : [])]);
        else if (k === "ovs") g.push(["副图 · 超跌分级", [[sw("mch-bar-n"), "竖条 = 进入 " + om.ext + " 分位的指标个数（满格 " + om.nmax + "）"]]
          .concat([1, 2, 3].map(function (q) { return [sw("mch-bo" + q), "底色 " + lvn[q]]; })).concat([[ln("mch-dash"), "三级门槛 x = " + om.x]])]);
        else if (k === "erp") g.push(["副图 · " + en, [[ln(erpLn()), en + "（0 ~ 100%，越高越偏多）"], [ln("mch-dash"), "50%"]]]);
      });
      cfg.lg.innerHTML = g.map(function (x) {
        return '<span class="lg-g"><span class="lg-k">' + x[0] + "</span>" + x[1].map(function (y) { return '<span class="lg">' + y[0] + y[1] + "</span>"; }).join("") + "</span>";
      }).join("");
    }

    function build() {
      var o = option();
      box.style.height = G.H + "px";
      chart.resize();
      chart.setOption(o, true);
      legend();
      drawBands();
      if (boxMode) chart.dispatchAction({ type: "takeGlobalCursor", key: "dataZoomSelect", dataZoomSelectActive: true });
      after();
    }
    // 区间变了要跟着改的东西：纵轴上下限和刻度、等权全A 的起点、时间轴刻度、前后段分界线。
    // 一次 setOption 写完，图表库只重画一遍；zoom 为真时连区间本身一起写（预设、键盘、跳转）
    function windowPatch(zoom) {
      calcTicks();
      var s = win[0], e = win[1], pa = PA = priceAxis(s, e);
      var ser = [{ id: "wa", lineStyle: waLine(s, e), areaStyle: waArea(s, e), markLine: { data: gridLines(pa).concat(splitLine()) } }];
      // 线粗随区间长短变：细带出现或消失时，图上每条线（连同线外的描边）一起换
      var wid = function (id, w) { var x = { id: id, lineStyle: { width: thin(w) } }, y = { id: id + "0", lineStyle: { width: thin(w) + 2 * LW.casing } }; ser.push(x); if (LW.casing) ser.push(y); return [x, y]; };
      if (LW.casing) ser.push({ id: "wa0", lineStyle: { width: thin(LW.wa) + 2 * LW.casing } });
      if (sel.ew.o) wid("ew", LW.ew).forEach(function (x) { var f = feed(ewData(s)); x.data = f.data; x.sampling = f.sampling; });
      if (sel.erp.o) { ser.push({ id: "erp", lineStyle: erpStyle(), markPoint: erpEnd() }); if (LW.casing) ser.push({ id: "erp0", lineStyle: erpCase() }); }
      if (sel.erp.s) ser.push({ id: "erp2", lineStyle: erpStyle() });
      if (sel.evt.o) ser.push({ id: "tp", symbolSize: triSize(), data: triData(trig.pan, true) }, { id: "th", symbolSize: triSize(), data: triData(trig.hot, false) });
      if (sel.temp.o) [0, 1, 2].forEach(function (k) { ser.push({ id: "wt" + k, lineStyle: { width: thin(LW.wa) } }); });
      var o = { series: ser, title: [mainTitle()], yAxis: [{ id: "y0", min: pa.min, max: pa.max, axisLabel: { customValues: pa.ticks } }, { id: "y1", min: rise(0, 1) }],
        xAxis: G.P.map(function (p, gi) { return xAxis(gi, gi === G.P.length - 1); }) };
      if (zoom) o.dataZoom = [{ id: "dzi", startValue: s, endValue: e }].concat(F.zoom ? [{ id: "dzs", startValue: s, endValue: e }] : []);
      return o;
    }
    function shownDay() { return pin >= 0 ? pin : hover >= 0 ? hover : Math.min(cur, win[1]); }
    function after() { summary(); presets(); readout(shownDay()); url(); }
    // 预设、键盘、跳转改区间：按钮状态、摘要和地址栏马上更新；整张图的重画放到浏览器把这一下反馈画出来之后
    var wPend = false;
    function setWindow(s, e, quiet) {
      var mn = Math.min(20, N - 1);
      s = Math.max(0, Math.min(N - 1 - mn, Math.round(s))); e = Math.max(s + mn, Math.min(N - 1, Math.round(e)));
      win = [s, e];
      summary(); presets(); url();
      if (!quiet) say("区间 " + S.date[s] + " 至 " + S.date[e] + "，共 " + (e - s + 1) + " 个交易日");
      if (wPend) return;
      wPend = true;
      soon(function () {
        wPend = false;
        chart.setOption(windowPatch(true));
        if (lgKey !== lgState()) legend();   // 趋势档从背景换成图底细带（或换回）时，图例跟着改
        drawBands();
        readout(shownDay());
        if (pin < 0 && document.activeElement === box) point(Math.max(win[0], Math.min(win[1], cur)));   // 键盘操作时十字线跟到当前这一天
      });
    }
    function ensure(i) {
      if (i >= win[0] && i <= win[1]) return;
      var span = Math.max(win[1] - win[0], 120), s = Math.max(0, Math.min(N - 1 - span, i - Math.round(span / 2)));
      setWindow(s, s + span);
    }

    // ---- 读数行：市场状态各页写当天的格、语义和各维读数；超跌分级页交给页面自己的读数（cfg.onDay）
    function readout(i) {
      if (i < 0 || i >= N) return;
      var vt;
      if (cfg.onDay) vt = cfg.onDay(i);
      else if (read) {
        var o = U.readout(i, win[0]);
        read.textContent = "";
        // 中性名不写两遍：语义以中性名开头时（如「下行·高温（未确认）」）把后缀接在格名后面，否则另起一段写语义名
        var nm = D.cell[i].slice(2), sm = D.sem[i], pre = sm.indexOf(nm) === 0;
        var rest = (pre ? "" : sm) + (D.dir[i] ? "（过渡方向 " + D.dir[i] + "）" : "");
        var h = el("div", "rd-h");
        h.appendChild(el("b", "", o.head + (pre ? sm.slice(nm.length) : "")));
        if (rest) h.appendChild(el("span", "rd-s", rest));
        if (pin === i) {
          h.appendChild(el("span", "tag-pin", "已固定"));   // 界面状态，不用「已确认」的实心白底
          var a = el("a", "lk", "在状态矩阵看这一格");
          a.href = "#grid-c" + S.c[i];
          h.appendChild(a);
        } else if (i !== N - 1 && hover < 0) {
          h.appendChild(el("span", "tag-q", "区间最后一天，不是截止日"));   // 区间不含截止日、鼠标和键盘又都没指着某一天时（不看焦点在不在图上）
        }
        read.appendChild(h);
        if (pin === i && evName[i]) read.appendChild(el("p", "rd-e", "事件：" + evName[i]));
        var dl = el("dl", "rd-l");
        var rows = o.rows.slice(0, 3).concat([["热 / 恐慌合成", fmt(S.heat[i], 2) + " / " + fmt(S.panic[i], 2)]]);
        o.rows.slice(3).forEach(function (r) { rows.push([r[0], r[1].replace("起点 = 100", "区间起点 = 100")]); });
        // 勾了超跌分级、股债性价比（叠加或副图）时，读数行也写它们
        if (sel.ovs.o || sel.ovs.s) rows.push(["超跌分级", S.lv[i] == null ? "—" : OVN[S.lv[i]] + " · 进入 " + om.ext + "：" + S.ne[i] + " 个"]);
        if (sel.erp.o || sel.erp.s) rows.push([cfg.erpName || "股债性价比", S.erp[i] == null ? (i > erpLast ? "数据到 " + S.date[erpLast].slice(5) : "—") : fmt(S.erp[i] * 100, 1) + "%"]);
        rows.forEach(function (r) { var d = el("div"); d.appendChild(el("dt", "", r[0])); var q = /^(.*?)(（区间起点.*）)$/.exec(r[1]), dd = el("dd", "", q ? q[1] : r[1]); if (q) dd.appendChild(el("small", "", q[2])); d.appendChild(dd); dl.appendChild(d); });
        read.appendChild(dl);
        vt = U.valueText(i) + (pin === i ? "，已固定" : "");
      }
      // 能缩放的图（01、02）滑块覆盖全部历史；超跌分级页的图只在区间里移动，滑块的值从区间第一天算起（同改版前那张图）
      if (F.zoom) box.setAttribute("aria-valuenow", String(i + 1));
      else { box.setAttribute("aria-valuemax", String(win[1] - win[0] + 1)); box.setAttribute("aria-valuenow", String(i - win[0] + 1)); }
      if (vt) box.setAttribute("aria-valuetext", vt);
      // 指着、固定着图上某一天时，01 的状态平面、02 的年历把那天标出来（app.js 听 ms:day；没有指着时 i = −1）
      if (F.zoom) window.dispatchEvent(new CustomEvent("ms:day", { detail: { view: view.id, i: pin >= 0 || hover >= 0 || document.activeElement === box ? i : -1 } }));
    }
    function count(f) { var k = 0; for (var i = win[0]; i <= win[1]; i++) if (f(i)) k++; return k; }
    function summary() {
      if (!sum) return;
      var s = win[0], e = win[1];
      var lv = function (a, k) { return count(function (i) { return a[i] === k; }); };
      sum.textContent = nb("当前区间：" + S.date[s] + " ~ " + S.date[e] + " 共 " + (e - s + 1) + " 个交易日。以区间起点 = 100 计，中证全指到 "
        + fmt(S.wa[e] / S.wa[s] * 100, 1) + "，等权全A 到 " + fmt(S.ew[e] / S.ew[s] * 100, 1) + "。恐慌 override "
        + count(function (i) { return S.ov[i] === 1; }) + " 天，过热 override " + count(function (i) { return S.ov[i] === 2; })
        + " 天，③ / ⑨ 经二次确认（不含 override）" + count(function (i) { return S.cf[i] === 1 && !S.ov[i] && (S.c[i] === 3 || S.c[i] === 9); })
        + " 天，底部修复 " + count(function (i) { return S.rp[i] === 1; }) + " 天。趋势 上行 " + lv(S.tl, 2) + " / 走平 " + lv(S.tl, 1) + " / 下行 " + lv(S.tl, 0)
        + " 天，温度 低温 " + lv(S.ml, 0) + " / 常温 " + lv(S.ml, 1) + " / 高温 " + lv(S.ml, 2) + " 天。");
      if (cellNote) {
        if (hl) {
          var name = "", tot = 0;
          for (var i = 0; i < N; i++) if (S.c[i] === hl) { tot++; if (!name) name = D.cell[i]; }
          cellNote.textContent = nb("已在「③ / ⑨」副图的「所选格」一行标出 " + name + " 的日子：全部历史 " + tot + " 天，当前区间 " + count(function (i) { return S.c[i] === hl; }) + " 天。");
          var b = el("button", "lk-b", "清除");
          b.type = "button";
          b.addEventListener("click", function () { setCell(0); });
          cellNote.appendChild(b);
          cellNote.hidden = false;
        } else cellNote.hidden = true;
      }
    }
    // ---- 区间预设：近 N 年 = 截止日往前推 N 个日历年（同月同日）之后的交易日；今年以来 = 截止日所在年份的交易日（同超跌分级页的 winStart）。
    // 旧链接里的 ?r=750 / 250 / 60（改版前按交易日数的预设）仍按交易日数打开
    function range(r) {
      var last = S.date[N - 1], m = /^(\d+)y$/.exec(r || ""), i = 0, cut;
      if (r === "ytd") { cut = last.slice(0, 4) + "-01-01"; while (i < N - 1 && S.date[i] < cut) i++; return [i, N - 1]; }
      if (m) { cut = String(+last.slice(0, 4) - +m[1]) + last.slice(4); while (i < N - 1 && S.date[i] <= cut) i++; return [i, N - 1]; }
      if (/^\d+$/.test(r || "")) return [Math.max(0, N - (+r)), N - 1];
      return [0, N - 1];
    }
    // 自定义时间段：起止日期框改了就换成这一段（休市日落到最近的交易日：起取之后、止取之前；少于 21 个交易日时放宽到 21 个，同缩放的最小区间）；框里始终写着当前区间
    function syncCu() { if (cu) { cu[0].value = S.date[win[0]]; cu[1].value = S.date[win[1]]; } }
    if (cu) {
      cu.forEach(function (x) { x.min = S.date[0]; x.max = S.date[N - 1]; });
      var onCu = function () {
        var a = cu[0].value, z = cu[1].value, s = 0, e = N - 1;
        if (!/^\d{4}-\d\d-\d\d$/.test(a) || !/^\d{4}-\d\d-\d\d$/.test(z)) return;
        if (a > z) { var t = a; a = z; z = t; }
        while (s < N - 1 && S.date[s] < a) s++;
        while (e > 0 && S.date[e] > z) e--;
        if (e - s < 20) { e = Math.min(N - 1, s + 20); s = Math.max(0, e - 20); }
        if (boxMode) setBox(false);
        setWindow(s, e);
      };
      cu.forEach(function (x) { x.addEventListener("change", onCu); });
    }
    function which() {
      var r = null;
      tk1.forEach(function (k) { var q = range(k); if (!r && q[0] === win[0] && q[1] === win[1]) r = k; });
      return r;
    }
    function presets() {
      syncCu();
      if (!bar) return;
      var r = which();
      Array.prototype.forEach.call(bar.querySelectorAll("[data-r]"), function (b) { b.setAttribute("aria-pressed", b.getAttribute("data-r") === r ? "true" : "false"); });
      window.dispatchEvent(new CustomEvent("ms:win", { detail: { view: view.id, s: win[0], e: win[1] } }));   // 02 的年历：正好是某一年时那一年的按钮亮起
    }
    function defRange() { return cfg.def ? cfg.def() : (narrow() ? "1y" : "all"); }
    // ---- 地址栏（02）：区间、固定的日期、标出的格（不新增历史记录）
    function url() {
      if (!F.url || !history.replaceState || !window.URLSearchParams) return;
      var q = new URLSearchParams(location.search), r = which();
      ["r", "from", "to", "d", "cell"].forEach(function (k) { q.delete(k); });
      if (r && r !== defRange()) q.set("r", r);
      else if (!r) { q.set("from", S.date[win[0]]); q.set("to", S.date[win[1]]); }
      if (pin >= 0) q.set("d", S.date[pin]);
      if (hl) q.set("cell", String(hl));
      var st = q.toString(), next = location.pathname + (st ? "?" + st : "") + location.hash;
      if (next !== location.pathname + location.search + location.hash) history.replaceState(history.state, "", next);
    }
    function fromUrl() {
      if (!F.url || !window.URLSearchParams) return;
      var q = new URLSearchParams(location.search), r = q.get("r"), a = idxOf[q.get("from")], b = idxOf[q.get("to")];
      if (r && (tk1.indexOf(r) >= 0 || /^\d+$/.test(r))) win = range(r);
      else if (a != null && b != null && b - a >= 20) win = [a, b];
      if (idxOf[q.get("d")] != null) { pin = cur = idxOf[q.get("d")]; }
      var c = +q.get("cell");
      if (c >= 1 && c <= 9) { hl = c; showCellPanel(); cellEvent(); }
    }
    // ---- 固定某天、标出某一格
    // 没有固定、鼠标和键盘也都没指着某一天时，读数回到截止日（区间不含截止日时是区间最后一天，并标明），十字线收起。
    var mute = false;   // 收起十字线时图表库会再报一次「指着哪天」，这一次不算
    function home() {
      mute = true;
      chart.dispatchAction({ type: "updateAxisPointer", currTrigger: "leave" });
      mute = false;
      hover = -1; cur = N - 1;
      readout(shownDay());
    }
    // keep：解除固定后鼠标或键盘还指着这一天（鼠标点一下解除、Enter 解除），读数继续跟着它；否则回到截止日
    function setPin(i, quiet, keep) {
      if (!F.pin) return;
      pin = i;
      if (i >= 0) { cur = i; ensure(i); }
      if (!wPend) drawBands();   // 固定线画在色带那层画布上；区间正要变时，等图表重画时一起画
      if (i < 0 && !keep) home(); else readout(pin >= 0 ? pin : shownDay());
      url();
      if (!quiet) say(pin >= 0 ? "已固定 " + U.valueText(pin) + (evName[pin] ? "。事件：" + evName[pin] : "") : "已解除固定");
    }
    // 上一个 / 下一个事件：从固定的那天（没固定就从读数行写着的那天）往前或往后找
    function jump(dir) {
      var from = pin >= 0 ? pin : Math.min(cur, win[1]), k = -1, i;
      if (dir > 0) { for (i = 0; i < evs.length; i++) if (evs[i] > from) { k = evs[i]; break; } }
      else { for (i = evs.length - 1; i >= 0; i--) if (evs[i] < from) { k = evs[i]; break; } }
      if (k >= 0) setPin(k); else say(dir > 0 ? "后面没有事件了" : "前面没有事件了");
    }
    function resetWindow() { if (boxMode) setBox(false); var z = range(defRange()); setWindow(z[0], z[1]); }
    // 标出某一格要用「③ / ⑨」副图的「所选格」一行：没勾这个副图时替用户勾上
    function showCellPanel() {
      cks.forEach(function (b) { if (b.getAttribute("data-k") === "cell" && b.getAttribute("data-m") === "s" && !b.checked) b.checked = true; });
      readSel();
    }
    function setCell(c) {
      hl = c;
      if (c) showCellPanel();
      cellEvent();
      build();
      say(c ? "已在时间线的「所选格」一行标出 " + "①②③④⑤⑥⑦⑧⑨".charAt(c - 1) + " 的日子" : "已清除所选格");
    }
    function cellEvent() { window.dispatchEvent(new CustomEvent("ms:cell", { detail: { c: hl } })); }   // 02 的年历：所选格以外的日子变淡
    function point(i) {
      // 键盘移动时让十字线跟到那一天
      var x = chart.convertToPixel({ xAxisIndex: 0 }, i);
      if (x == null || isNaN(x)) return;
      chart.dispatchAction({ type: "updateAxisPointer", currTrigger: "mousemove", x: x, y: G.P[0].top + 10 });
    }

    // ---- 勾选框：改了就整张图重排（多一格、少一格副图，版面高度会变）
    cks.forEach(function (b) {
      b.addEventListener("change", function () {
        readSel();
        var it = b.closest(".mc-it"), nm = it && it.querySelector(".mc-n");
        say((b.checked ? "已" : "已取消") + (b.getAttribute("data-m") === "o" ? "叠加" : "副图") + "：" + (nm ? nm.textContent : ""));
        soon(build);
      });
    });

    // ---- 事件接线
    chart.on("datazoom", function () {
      var ext = chart.getModel().getComponent("xAxis", 0).axis.scale.getExtent();
      win = [Math.round(ext[0]), Math.round(ext[1])];
      drawBands();   // 色带跟着图表一起动
      if (boxMode) setBox(false);
      // 其余（纵轴、等权全A 的起点、刻度、摘要、地址栏）等手停下来再做一次：连续拖动或缩放时图表库每一步只画一遍
      clearTimeout(zt);
      zt = setTimeout(function () { chart.setOption(windowPatch(false)); drawBands(); if (lgKey !== lgState()) legend(); after(); }, 90);
    });
    chart.on("updateAxisPointer", function (ev) {
      var a = ev.axesInfo && ev.axesInfo[0];
      if (mute || ev.currTrigger === "leave" || !a || a.value == null) return;
      hover = a.value;
      if (pin < 0) { cur = hover; readout(hover); }
    });
    // 鼠标移出：没有固定时，读数回到截止日（区间不含截止日时是区间最后一天）
    chart.on("globalout", function () {
      hover = -1;
      if (pin < 0) cur = N - 1;
      readout(shownDay());
    });
    box.addEventListener("blur", function () { if (pin < 0) home(); });
    // 触屏：手指离开后图表库不会报「移出」。没有固定时，等图表库处理完这一下，读数回到截止日
    function touchDone() { setTimeout(function () { if (pin < 0) home(); }, 40); }
    box.addEventListener("touchend", touchDone, { passive: true });
    box.addEventListener("touchcancel", touchDone, { passive: true });
    // 点选固定：用浏览器原生的指针事件判断「按下和抬起在同一处」，鼠标、触屏、触控笔一致
    var pd = null;
    box.addEventListener("pointerdown", function (ev) {
      pd = ev.isPrimary && (ev.pointerType !== "mouse" || ev.button === 0) ? { id: ev.pointerId, x: ev.clientX, y: ev.clientY } : null;
    });
    box.addEventListener("pointercancel", function () { pd = null; });   // 浏览器接管成页面滚动
    box.addEventListener("pointerup", function (ev) {
      var p = pd; pd = null;
      if (!F.pin || !p || p.id !== ev.pointerId || boxMode) return;
      if (Math.abs(ev.clientX - p.x) + Math.abs(ev.clientY - p.y) > 6) return;   // 这是拖动平移，不是点选
      var r = box.getBoundingClientRect(), pt = [ev.clientX - r.left, ev.clientY - r.top];
      if (!chart.containPixel({ gridIndex: G.P.map(function (q, gi) { return gi; }) }, pt)) return;
      var i = Math.round(chart.convertFromPixel({ xAxisIndex: 0 }, pt[0]));
      if (i < win[0] || i > win[1]) return;
      setPin(pin === i ? -1 : i, false, ev.pointerType === "mouse");   // 鼠标解除后还停在这一天上，读数继续跟着鼠标；触屏解除后回到截止日
    });
    function setBox(on) {
      boxMode = on;
      chart.dispatchAction({ type: "takeGlobalCursor", key: "dataZoomSelect", dataZoomSelectActive: on });
      var b = bar && bar.querySelector('[data-act="box"]');
      if (b) b.setAttribute("aria-pressed", on ? "true" : "false");
    }
    if (bar) bar.addEventListener("click", function (ev) {
      var b = ev.target.closest && ev.target.closest("button");
      if (!b) return;
      var r = b.getAttribute("data-r"), d = b.getAttribute("data-ev"), act = b.getAttribute("data-act");
      if (r) { var q = range(r); setWindow(q[0], q[1]); }
      else if (d) jump(+d);
      else if (b.hasAttribute("data-layer")) {
        layerHp = !layerHp;
        b.setAttribute("aria-pressed", layerHp ? "true" : "false");
        legend();
        say(layerHp ? "已在温度分副图叠加热合成（实线）和恐慌合成（虚线）" + (sel.temp.s ? "" : "；温度档的副图没勾，勾上后才看得到") : "已收起热合成和恐慌合成");
        if (sel.temp.s) soon(function () {
          chart.setOption({ legend: { selected: { "热合成": layerHp, "恐慌合成": layerHp } }, series: [{ id: "temp", lineStyle: tempLine(),
            markArea: { label: { show: !layerHp }, data: tempZones() } }] });
          drawBands();
        });
      } else if (act === "box") setBox(!boxMode);
      else if (act === "reset") resetWindow();
    });
    // 按日期直达（02）：选一天就固定到那天（休市日落到之后的第一个交易日），区间不含它时跟着移过去
    var dateIn = cfg.dateIn;
    if (dateIn) {
      dateIn.min = S.date[0]; dateIn.max = S.date[N - 1];
      dateIn.addEventListener("change", function () {
        var v = dateIn.value, i;
        if (!/^\d{4}-\d\d-\d\d$/.test(v) || (dateIn.validity && !dateIn.validity.valid) || v < S.date[0] || v > S.date[N - 1]) return;
        if (idxOf[v] != null) i = idxOf[v];
        else { for (i = 0; i < N - 1 && S.date[i] < v; i++);   // 第一个不早于所选日期的交易日
        }
        setPin(i);
      });
    }
    box.setAttribute("tabindex", "0");
    box.setAttribute("role", "slider");
    box.setAttribute("aria-label", cfg.label || "走势图，逐日读数");
    box.setAttribute("aria-valuemin", "1");
    box.setAttribute("aria-valuemax", String(N));
    if (cfg.desc) box.setAttribute("aria-describedby", cfg.desc);
    box.addEventListener("keydown", function (ev) {
      if (ev.ctrlKey || ev.metaKey || ev.altKey) return;
      // 没固定时从当前区间里的位置起步。不能缩放的图（超跌分级页：区间由页面上的区间按钮定）只在区间里移动
      var k = ev.key, step = ev.shiftKey ? 20 : 1, i = pin >= 0 ? pin : Math.max(win[0], Math.min(win[1], cur)), span = win[1] - win[0] + 1, moved = true;
      var lo = F.zoom ? 0 : win[0], hi = F.zoom ? N - 1 : win[1];
      if (k === "ArrowLeft" || k === "ArrowDown") i = Math.max(lo, i - step);
      else if (k === "ArrowRight" || k === "ArrowUp") i = Math.min(hi, i + step);
      else if (k === "PageDown") i = Math.max(lo, i - 20);
      else if (k === "PageUp") i = Math.min(hi, i + 20);
      else if (k === "Home") i = lo;
      else if (k === "End") i = hi;
      else moved = false;
      if (moved) {
        ev.preventDefault();
        if (pin >= 0) setPin(i, true); else { cur = i; ensure(i); readout(i); point(i); }   // 滑块自己会朗读新的读数，不另外播报
        return;
      }
      if (F.zoom && (k === "+" || k === "=")) { ev.preventDefault(); var h = Math.max(10, Math.round(span / 4)); setWindow(Math.max(win[0], i - h), Math.min(win[1], i + h)); }
      else if (F.zoom && (k === "-" || k === "_")) { ev.preventDefault(); setWindow(Math.max(0, win[0] - Math.round(span / 2)), Math.min(N - 1, win[1] + Math.round(span / 2))); }
      else if (F.zoom && k === "0") { ev.preventDefault(); resetWindow(); }   // 与「重置」按钮相同
      else if (F.events && (k === "[" || k === "]")) { ev.preventDefault(); jump(k === "]" ? 1 : -1); }   // 上一个 / 下一个事件
      else if (F.pin && (k === "Enter" || k === " ")) { ev.preventDefault(); setPin(pin >= 0 ? -1 : i, false, true); if (pin < 0) point(i); }   // Enter 解除后键盘还停在这一天
      else if (k === "Escape") { if (boxMode) setBox(false); if (pin >= 0) setPin(-1); }
    });
    box.addEventListener("focus", function () { if (pin < 0) point(Math.max(win[0], Math.min(win[1], cur))); });

    win = cfg.win ? cfg.win.slice() : range(defRange());
    fromUrl();
    // 地址栏带了固定的日期、默认区间又不含它（如桌面上分享的链接在手机上打开）：把区间移过去，图上要看得到这一天
    if (pin >= 0 && (pin < win[0] || pin > win[1])) {
      var sp0 = Math.max(win[1] - win[0], 120), s0 = Math.max(0, Math.min(N - 1 - sp0, pin - Math.round(sp0 / 2)));
      win = [s0, Math.min(N - 1, s0 + sp0)];
    }
    build();
    var api = { chart: chart, build: build, view: view, url: url,   // url：回到这一页时把地址里的区间写成图上正在看的
      go: function (g) {
        if (!g) return;
        if (g.cell && +g.cell >= 1 && +g.cell <= 9) setCell(+g.cell);
        if (g.date && idxOf[g.date] != null) setPin(idxOf[g.date]);
      },
      cell: setCell,
      span: function (s, e, d) { if (d >= 0) setPin(d); else if (pin >= 0 && (pin < s || pin > e)) setPin(-1, true); setWindow(s, e, true); },   // 固定的那天不在新区间里就解除
      // 超跌分级页：区间按钮换区间、试算器换门槛后重画
      setWindow: function (s, e) { setWindow(s, e, true); },
      setOvs: function (lv, ne, x, ext) {
        S.lv = lv; S.ne = ne; om.x = x; om.ext = ext;
        legend();
        if (sel.ovs.s) soon(build); else { drawBands(); readout(shownDay()); }
      },
      // 给验收脚本看的状态（不改任何东西）
      state: function () {
        return { win: win.slice(), sel: JSON.parse(JSON.stringify(sel)), panels: G.P.map(function (q) { return q.k; }), strips: [],
          bgs: ["trend", "ovs"].filter(function (k) { return sel[k].o; }), H: G.H, geo: { L: G.L, R: G.R, P: G.P, SP: G.SP },
          legend: cfg.lg ? Array.prototype.map.call(cfg.lg.querySelectorAll(".lg-k"), function (x) { return x.textContent; }) : null,
          legendText: cfg.lg ? cfg.lg.textContent : "",
          ovsDay: (function () { for (var i = win[1]; i >= win[0]; i--) if (S.lv[i] >= 2) return i; return -1; })(), trig: { pan: trig.pan.filter(function (i) { return i >= win[0] && i <= win[1]; }).length, hot: trig.hot.filter(function (i) { return i >= win[0] && i <= win[1]; }).length },
          series: chart.getOption().series.map(function (x) { return x.id; }) };
      } };
    box.__mc = api;
    MCS.push(api);
    return api;
  }

  // ---- 三个页面各自的主图
  var TL = null, OVM = null, OVSC = null;
  function initTimeline() {
    if (TL || !$("tlx-chart")) return TL;
    TL = mainChart({ box: $("tlx-chart"), view: $("timeline"), read: $("tlx-read"), sum: $("tl-sum-x"), bar: $("tlx-bar"), ly: $("tlx-ly"),
      cellNote: $("tlx-cell"), dateIn: $("tlx-date"), cu: [$("tlx-d0"), $("tlx-d1")], lg: $("tlx-lg"), ovsNames: M.ovs && M.ovs.names, S: v31Data(),
      ovs: M.ovs ? { nmax: M.ovs.nmax, x: M.ovs.x, ext: Math.round(M.ovs.ext * 100) + "%" } : null,
      feat: { zoom: true, pin: true, url: true, split: true, box: true, layerHp: true, events: true },
      fill: function () { return window.innerWidth > 960 ? Math.max(566, Math.min(826, window.innerHeight - (window.innerWidth > 1420 ? 204 : 250))) : 566; },   // 与 style.css 的 #tlx-chart 同一条式子
      label: "历史时间线，逐日读数", desc: "tl-sum-x tlx-help", title0: "中证全指", waName: "中证全指", erpName: M.erpName });
    return TL;
  }
  function initToday() {
    if (OVM || !$("ovm-chart")) return OVM;
    OVM = mainChart({ box: $("ovm-chart"), view: $("today"), read: $("ovm-read"), bar: $("ovm-bar"), ly: $("ovm-ly"), cu: [$("ovm-d0"), $("ovm-d1")],
      lg: $("ovm-lg"), ovsNames: M.ovs && M.ovs.names, S: v31Data(),
      ovs: M.ovs ? { nmax: M.ovs.nmax, x: M.ovs.x, ext: Math.round(M.ovs.ext * 100) + "%" } : null, feat: { zoom: true, pin: true },
      wide: true, def: function () { return narrow() ? "1y" : "3y"; }, label: "中证全指与各维指标，逐日读数", desc: "ovm-help", title0: "中证全指", waName: "中证全指", erpName: M.erpName });
    return OVM;
  }

  // ================================================================= 几张图共用：带号的整数、提示框的样子
  function sgn(v) { return v > 0 ? "+" + v : v < 0 ? "−" + (-v) : "0"; }
  function tipStyle() {
    // 实色白底加细边和淡投影（同页面上的 .tip），不用模糊滤镜
    return { backgroundColor: C.raised, borderColor: alpha(C.main, 0.45), borderWidth: 1, padding: [6, 10], textStyle: { color: C.ink, fontSize: 12, fontFamily: FONT },
      extraCssText: "box-shadow: 0 6px 18px rgba(0,0,0,.25); border-radius: 3px;" };
  }

  // ================================================================= 对外
  var rs = 0;
  window.addEventListener("resize", function () {
    clearTimeout(rs);
    rs = setTimeout(function () {
      MCS.forEach(function (m) { if (m.view && m.view.classList.contains("is-active")) m.build(); });
    }, 150);
  }, { passive: true });

  // 换了亮色 / 黑夜：正在看的图马上重画，没在看的记一笔，下次进去再画
  window.addEventListener("ms:theme", function () {
    readTokens();
    MCS.forEach(function (m) { if (m.view && m.view.classList.contains("is-active")) m.build(); else m.stale = true; });
  });
  function fresh(m, box) { if (m.stale || m.chart.getWidth() !== box.clientWidth) { m.stale = false; m.build(); } }

  window.MSCharts = {
    // 进到有图的视图：视图先切过去，图随后画（新建图表是重活）
    enter: function (view, go) {
      soon(function () {
        if (!$(view).classList.contains("is-active")) return;   // 这一会儿又切走了
        if (view === "timeline") { var t = initTimeline(); if (t) { fresh(t, $("tlx-chart")); t.go(go); t.url(); } }
        else if (view === "today") { var o = initToday(); if (o) fresh(o, $("ovm-chart")); }
      });
    },
    // 02 的年历：主图切到第 s 天至第 e 天（某一年）；d ≥ 0 时顺带固定那一天
    span: function (s, e, d) { var t = initTimeline(); if (t) t.span(s, e, d); },
    // 超跌分级页的主图：docs/oversold.js 在试算器的数据加载好之后调用。日期轴是超跌分级页自己的（2004 年起），方案 v3.1 的列按日期对上
    ovs: function (o) {
      if (OVSC) return OVSC;
      if (!$("ovs-mc") || !o || !o.date || !o.date.length) return null;
      var S = alignV31(o.date);
      S.date = o.date; S.wa = o.wa; S.ew = o.ew || []; S.erp = o.erp || []; S.lv = o.lv; S.ne = o.ne;
      OVSC = mainChart({ box: $("ovs-mc"), view: $("oversold"), ly: $("ovs-ly"), lg: $("ovs-lg"), ovsNames: o.names, S: S, feat: {}, win: [o.i0, o.e != null ? o.e : o.date.length - 1],
        ovs: { nmax: o.nmax, x: o.x, ext: o.ext }, wide: true, wideH: 350, onDay: o.onDay, label: "超跌级别走势：选中的交易日", desc: o.desc, title0: "中证全指", waName: "中证全指",
        erpName: o.erpName });
      return OVSC;
    }
  };
})();
