/* 交互图（Apache ECharts 6.1.0 common 包，放在 vendor/ 同源加载）。
   静态 SVG 一直是底：这段脚本和图表库都就绪后，才把时间线等换成可缩放、可联动的图。
   颜色和字体全部读 style.css 的令牌；数字格式、每日读数复用 app.js（window.__MSU）；数据来自页面内嵌的 hover-data 和 chart-data.js。 */
(function () {
  "use strict";
  var E = window.echarts, M = window.__MS, D = window.__MSD, U = window.__MSU;
  if (!E || !M || !D || !U) return;

  var cs = getComputedStyle(document.documentElement);
  function tk(n) { return cs.getPropertyValue(n).trim(); }
  // 令牌色加透明度：Canvas 不认 color-mix()，所以把 #rgb / #rrggbb 换成 rgba()；不是十六进制的原样返回
  function alpha(hex, a) {
    var h = (hex || "").replace("#", "");
    if (h.length === 3) h = h.replace(/./g, "$&$&");
    if (!/^[0-9a-f]{6}$/i.test(h)) return hex;
    return "rgba(" + parseInt(h.slice(0, 2), 16) + "," + parseInt(h.slice(2, 4), 16) + "," + parseInt(h.slice(4, 6), 16) + "," + a + ")";
  }
  var C = {
    ink: tk("--ink"), ink2: tk("--ink-2"), ink3: tk("--ink-3"), line: tk("--line"), line2: tk("--line-2"),
    bg: tk("--bg"), main: tk("--main"),
    surface: tk("--surface"), sunken: tk("--sunken"), raised: tk("--raised"), band: tk("--band"),
    t: [tk("--t0"), tk("--t1"), tk("--t2")], m: [tk("--m0"), tk("--m1"), tk("--m2")],
    up: tk("--up"), dn: tk("--dn"), warn: tk("--warn"), pan: tk("--ev-pan"), hot: tk("--ev-hot")
  };
  var FONT = tk("--font");
  var reduce = !!(window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches);
  var fmt = U.fmt, N = D.date.length, T = M.tl;
  var say = U.say || function () {};   // 读屏播报（app.js 里的 status 区）
  var TXT = { fontFamily: FONT, color: C.ink2, fontSize: 12 };
  var all = [];   // 所有已建的图，窗口尺寸变化时一起重排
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
    var c = E.init(box, null, { renderer: "canvas" });
    all.push(c);
    return c;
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
  // 走势图背景色的透明度：趋势档（下行 / 走平 / 上行），超跌分级（0 级不画 / 一级 / 二级 / 三级，同超跌分级页的 --ov1..3）。图例的小样按同样的浓度画（style.css 的 .mch-bt*）
  var TB = [0.2, 0.08, 0.2], OB = [0, 0.16, 0.38, 0.72];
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
      var nw = narrow(), L = nw ? 46 : 58, R = nw ? 40 : 76;
      var y = 26, h0 = nw ? 190 : 260, P = [{ k: "main", top: y, h: h0 }], SP = [];
      y += h0;
      SUBS.forEach(function (k) {
        if (!sel[k].s) return;
        var rows = k === "evt" ? ["情绪", "事件"] : k === "cell" ? [nw ? "③ / ⑨" : "在 ③ / ⑨"].concat(hl ? ["所选格"] : []) : null;
        y += 34;
        var h = rows ? rows.length * 16 : (nw ? 78 : 96);
        P.push({ k: k, top: y, h: h, rows: rows });
        y += h;
      });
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
      var full = function (h) { return function () { return h; }; }, zero = function () { return 0; };
      var lvKey = function (i) { return S.lv[i] ? S.lv[i] : null; };
      var ovCol = function (a) { return function (k) { return alpha(C.warn, a[k]); }; };
      var m = G.P[0];
      // 走势图的背景色（用户 12-10：趋势档、超跌分级叠加时都直接画进走势图的背景，同超跌分级页）。
      // 趋势档：上行、下行 20%，走平 8% 的档位色；超跌分级：琥珀 16% / 38% / 72%（同超跌分级页）。两个都勾时超跌分级盖在趋势档上面
      if (sel.trend.o) runs(function (i) { return S.tl[i]; }, m.top, m.h, function (k) { return alpha(C.t[k], TB[k]); }, full(m.h), zero);
      if (sel.ovs.o) runs(lvKey, m.top, m.h, ovCol(OB), full(m.h), zero);
      // 副图里画在这一层的：情绪行、③ / ⑨ 行、超跌分级的级别底色和竖条
      G.P.forEach(function (p) {
        if (p.k === "evt") {
          // 情绪：情绪极端度取自哪一侧。热合成较高画在上半行，恐慌合成较高画在下半行（用位置区分，两侧同色）
          runs(function (i) { return S.heat[i] == null || S.panic[i] == null ? null : (S.heat[i] >= S.panic[i] ? 1 : 0); }, p.top, 16,
            function () { return C.ink2; }, function () { return 5; }, function (k) { return k ? 2 : 9; });
        } else if (p.k === "cell") {
          // 在 ③ / ⑨ 的日子：实块 = 经确认，细条 = 未确认
          runs(function (i) { return S.c[i] === 3 || S.c[i] === 9 ? (S.cf[i] === 1 ? 1 : 0) : null; }, p.top, 16,
            function (k) { return k ? C.ink : C.ink3; }, function (k) { return k ? 12 : 3; });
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
        } else if (p.k === "ovs") {
          runs(lvKey, p.top, p.h, ovCol(OB), full(p.h), zero);
          var bwd = Math.max(bw * 0.7, 1 / dpr), nm = Math.max(om.nmax, 1);
          g.fillStyle = C.ink2;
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
      // 固定线也画在这一层：固定、解除、键盘移动固定线都不用让图表库重画
      if (pin >= s && pin <= e) {
        var px = Math.round(G.L + (pin - s + 0.5) * bw);
        g.globalAlpha = 0.9; g.fillStyle = C.ink;
        G.P.forEach(function (q) { g.fillRect(px, q.top, 1, q.h); });
        G.SP.forEach(function (q) { g.fillRect(px, q.top, 1, q.h); });
        g.globalAlpha = 1;
      }
    }
    // 时间轴刻度：年初一定标（加粗），放得下再标月初，区间很短时标周初；相邻标签留够间距，不靠图表库自动丢标签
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
        axisLine: { lineStyle: { color: C.line2 } }, axisTick: { show: false },
        axisLabel: last ? { show: true, color: C.ink3, fontSize: 11, interval: function (i) { return tickOn(i); }, formatter: tickText,
          rich: { y: { color: C.ink2, fontWeight: 600, fontSize: 11 } } } : { show: false },
        splitLine: { show: true, interval: function (i) { return yStart[i] && i > 0; }, lineStyle: { color: C.line } },
        axisPointer: { label: { show: !!last } }
      };
    }
    // 前段 / 后段的分界（02）：评估里后段起始日（可能是休市日）之后的第一个交易日
    var splitIdx = -1;
    if (F.split) for (var si = 0; si < N; si++) if (S.date[si] >= M.p.split) { splitIdx = si; break; }
    function splitLine() {
      return splitIdx > 0 && splitIdx >= win[0] && splitIdx <= win[1] ? [{ xAxis: splitIdx, lineStyle: { color: C.ink3, type: [6, 4], width: 1 },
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
      return { min: Math.log(lo), max: Math.log(hi), ticks: niceTicks(lo, hi).map(Math.log) };
    }
    function gridLines(pa) {
      return pa.ticks.map(function (t) { return { yAxis: t, lineStyle: { color: C.line, type: "solid", width: 1 }, label: { show: false } }; });
    }
    function ewData(s) { var k = ewK(s); return S.ew.map(function (v) { return k && v > 0 ? Math.log(v * k) : null; }); }
    // 中证全指是图上的主线：浅色线芯加一圈冰蓝外晕，线下一块从 18% 渐隐到 0 的冰蓝面积（用户 12-08 定的荧光风格）。
    // 区间超过一年（约 260 个交易日）时外晕和面积都不画：十字线每动一下整张图都要重画，全区间时单帧已在 50 ms 上下（12-08 实测）
    function waLine(s, e) {
      var on = e - s <= 260;
      return { color: C.ink, width: 1.5, shadowBlur: on ? 8 : 0, shadowColor: on ? alpha(C.main, 0.6) : "transparent" };
    }
    function waArea(s, e) {   // 透明度 0 时图表库整块跳过不画
      return { origin: "start", opacity: e - s <= 260 ? 1 : 0,
        color: new E.graphic.LinearGradient(0, 0, 0, 1, [{ offset: 0, color: alpha(C.main, 0.18) }, { offset: 1, color: alpha(C.main, 0) }]) };
    }
    function zone(lo, hi, name, color, op) {
      return [{ yAxis: lo, name: name, itemStyle: { color: color || C.ink3, opacity: op || 0 } }, { yAxis: hi }];
    }
    // 温度分副图的分档底色；tint 为假时只留档名的位置、不上色（叠加热 / 恐慌合成时用）
    function tempZones(tint) {
      var mp = M.p.temp.enter;
      return [zone(mp.high, 1, "高温", C.m[2], tint ? 0.09 : 0), zone(mp.low, mp.high, "常温"), zone(0, mp.low, "低温", C.m[0], tint ? 0.12 : 0)];
    }
    var TEMP_LINE = { color: C.ink, width: 1.3 }, TEMP_DIM = { color: C.ink3, width: 1 };
    function option() {
      G = geom();
      calcTicks();
      var s = win[0], e = win[1], P = G.P, n = P.length;
      var tp = M.p.trend.enter, mp = M.p.temp.enter;
      var title = function (t, u, y) {
        return { text: "{t|" + t + "}" + (u ? "{u|  " + u + "}" : ""), left: G.L, top: y - 21, padding: 0,
          textStyle: { rich: { t: { color: C.ink, fontWeight: 600, fontSize: 12, fontFamily: FONT }, u: { color: C.ink3, fontSize: 11, fontFamily: FONT } } } };
      };
      var line = function (id, name, xi, yi, data, st) {
        return { id: id, name: name, type: "line", xAxisIndex: xi, yAxisIndex: yi, data: data, symbol: "none", showSymbol: false, sampling: "lttb",
          animation: false, connectNulls: false, lineStyle: st, itemStyle: { color: st.color },
          emphasis: { focus: "series", lineStyle: { width: st.width } }, blur: { lineStyle: { opacity: 0.3 } } };
      };
      var ml = function (extra) { return { silent: true, symbol: "none", animation: false, label: { show: false }, data: extra }; };
      var bl = function (v) { return { yAxis: v, lineStyle: { color: C.band, type: [3, 3], width: 1 } }; };
      var ma = function (zs) { return { silent: true, animation: false, data: zs,
        label: { show: true, position: "right", distance: 6, color: C.ink3, fontSize: 11, fontFamily: FONT } }; };
      var yv = function (gi, min, max, tks, f) {
        return { id: "y" + (gi + 1), type: "value", gridIndex: gi, min: min, max: max, axisLine: { show: false }, axisTick: { show: false }, splitLine: { show: false },
          axisLabel: { color: C.ink3, fontSize: 11, fontFamily: FONT, customValues: tks, formatter: f } };
      };
      var yc = function (gi, rows) {
        return { id: "y" + (gi + 1), type: "category", gridIndex: gi, data: rows, inverse: true, axisLine: { show: false }, axisTick: { show: false }, splitLine: { show: false },
          axisLabel: { color: C.ink3, fontSize: 11, fontFamily: FONT, interval: 0 } };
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
      var pa = priceAxis(s, e);
      yAxes.push({ id: "y0", type: "value", gridIndex: 0, min: pa.min, max: pa.max, axisLine: { show: false }, axisTick: { show: false }, splitLine: { show: false },
        axisLabel: { color: C.ink3, fontSize: 11, fontFamily: FONT, customValues: pa.ticks, formatter: function (v) { return fmt(Math.exp(v), 0); } } });
      yAxes.push({ id: "y1", type: "value", gridIndex: 0, position: "right", min: 0, max: 1, axisLine: { show: false }, axisTick: { show: false }, splitLine: { show: false },
        axisLabel: { show: sel.erp.o, color: C.ink3, fontSize: 11, fontFamily: FONT, customValues: [0, 0.5, 1], formatter: pc } });
      titles.push(title(cfg.title0 || "中证全指", G.nw ? "" : "对数刻度" + (sel.temp.o ? " · 线色 = 温度档" : "") + (sel.erp.o ? " · 右轴 " + (cfg.erpName || "股债性价比") : ""), P[0].top));
      var wa = line("wa", cfg.waName || "中证全指", 0, 0, WAL, waLine(s, e));
      wa.areaStyle = waArea(s, e);
      // 温度档叠加：指数线按当天的温度档上色（低温 / 常温 / 高温，温度档的三个色）。画法：白线收起，按温度档切成三条线，
      // 每段多带下一天的点，三条线首尾相接看起来是一条；没有温度档的日子（超跌分级页 2007 年以前）仍是白线。图表库的 common 包没有分段上色的 visualMap
      var tempLines = [];
      if (sel.temp.o) {
        var noT = WAL.map(function (v, i) { return S.ml[i] == null || (i && S.ml[i - 1] == null) ? v : null; });
        wa.data = S.ml.some(function (x) { return x == null; }) ? noT : WAL.map(function () { return null; });
        [0, 1, 2].forEach(function (k) {
          var d = WAL.map(function (v, i) { return S.ml[i] === k || (i && S.ml[i - 1] === k) ? v : null; });
          var t = line("wt" + k, "温度档 · " + ["低温", "常温", "高温"][k], 0, 0, d, { color: C.m[k], width: 1.6 });
          delete t.sampling;
          t.z = 3;
          tempLines.push(t);
        });
      }
      wa.markLine = { silent: true, symbol: "none", animation: false, label: { show: false }, data: gridLines(pa).concat(splitLine()) };
      wa.z = 3;
      series.push(wa);
      tempLines.forEach(function (t) { series.push(t); });
      if (sel.ew.o) {
        var ew = line("ew", "等权全A", 0, 0, ewData(s), { color: C.ink2, width: 1.2, type: [5, 3] });
        // 两条线的名字写在右端（窄屏放不下，线型看图例）
        [wa, ew].forEach(function (x) { x.endLabel = { show: !G.nw, formatter: "{a}", color: x.lineStyle.color, fontSize: 11, fontFamily: FONT, distance: 6 }; x.labelLayout = { moveOverlap: "shiftY" }; });
        series.push(ew);
      }
      // 指数线按温度档上色时，白线的数据大多是空的，线尾名字会落到别处：不写（看图例）
      if (sel.temp.o) wa.endLabel = { show: false };
      if (sel.erp.o) series.push(line("erp", cfg.erpName || "股债性价比", 0, 1, S.erp, { color: C.main, width: 1.2 }));
      if (sel.evt.o) {
        // 触发点标在指数线上（用户 12-10）：恐慌 ▲ 在线下、尖朝上指着低点（荧光黄 --ev-pan），过热 ▼ 在线上、尖朝下指着高点（红 --ev-hot）；
        // 放大到 14px、描一圈台面色，压在背景色和线上也看得清。形状同事件行和图例
        var tri = function (id, idx, pan) {
          return { id: id, type: "scatter", xAxisIndex: 0, yAxisIndex: 0, silent: true, animation: false, symbol: "triangle", symbolRotate: pan ? 0 : 180, symbolSize: 14,
            symbolOffset: [0, pan ? 13 : -13], itemStyle: { color: pan ? C.pan : C.hot, borderColor: C.bg, borderWidth: 1.5 }, z: 6,
            data: idx.filter(function (i) { return WAL[i] != null; }).map(function (i) { return [i, WAL[i]]; }) };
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
          var tr = line("trend", "趋势分", gi, yi, S.trend, { color: C.ink, width: 1.3 });
          tr.markLine = ml([bl(tp.up), bl(tp.down)]);
          tr.markArea = ma([zone(tp.up, 1, "上行", C.t[2], 0.10), zone(tp.down, tp.up, "走平"), zone(-1, tp.down, "下行", C.t[0], 0.10)]);
          series.push(tr);
        } else if (p.k === "temp") {
          yAxes.push(yv(gi, 0, 1, [0, mp.low, mp.high, 1], num(false)));
          titles.push(title("温度分", G.nw ? "" : "0 ~ 1，" + fmt(mp.low, 2) + " / " + fmt(mp.high, 2) + " 分档", p.top));
          var te = line("temp", "温度分", gi, yi, S.temp, layerHp ? TEMP_DIM : TEMP_LINE);
          te.markLine = ml([bl(mp.low), bl(mp.high)]);
          te.markArea = ma(tempZones(!layerHp));
          te.markArea.label.show = !layerHp;
          series.push(te);
          if (F.layerHp) {
            // 热合成、恐慌合成（02 的「热 / 恐慌合成」按钮）：叠加时温度分的线淡下去、分档底色收起，这两条线不按 0.33 / 0.66 分档
            var h = line("heat", "热合成", gi, yi, S.heat, { color: C.ink, width: 1.2 });
            var pn = line("panic", "恐慌合成", gi, yi, S.panic, { color: C.ink, width: 1.2, type: [4, 3] });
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
              itemStyle: { color: C.pan, borderColor: C.bg, borderWidth: 1 }, z: 3, data: pick(trig.pan, 1) },
            { id: "eh", type: "scatter", xAxisIndex: gi, yAxisIndex: yi, silent: true, animation: false, symbol: "triangle", symbolRotate: 180, symbolSize: 11,
              itemStyle: { color: C.hot, borderColor: C.bg, borderWidth: 1 }, z: 3, data: pick(trig.hot, 1) },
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
          var r2 = line("erp2", cfg.erpName || "股债性价比", gi, yi, S.erp, { color: C.main, width: 1.2 });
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
    // 小样的颜色、浓度与图上相同（style.css 的 .mch-* 与上面的 TB / OB 对应）
    function legend() {
      if (!cfg.lg) return;
      var tp = M.p.trend.enter, mp = M.p.temp.enter, wn = cfg.waName || "中证全指", en = cfg.erpName || "股债性价比";
      var lvn = cfg.ovsNames || { 1: "一级", 2: "二级", 3: "三级" };
      var ln = function (c) { return '<i class="ln ' + (c || "") + '"></i>'; };
      var sw = function (c) { return '<i class="sw ' + c + '"></i>'; };
      var tri = function (pan) { return '<svg class="ic" viewBox="0 0 10 10" aria-hidden="true"><path class="' + (pan ? "ev-pan" : "ev-hot") + '" d="' + (pan ? "M1 8h8l-4-7z" : "M1 2h8l-4 7z") + '"/></svg>'; };   // ▲ 恐慌、▼ 过热
      var rep = '<svg class="ic" viewBox="0 0 10 10" aria-hidden="true"><circle class="ev-rep" cx="5" cy="5" r="3"/></svg>';
      var g = [];   // [组名, [[小样, 文字], …]]
      var main = sel.temp.o ? [[ln("mch-lm0"), "低温"], [ln("mch-lm1"), "常温"], [ln("mch-lm2"), "高温"]] : [[ln(), wn + "（对数刻度）"]];
      g.push([sel.temp.o ? "走势图 · " + wn + "（线色 = 温度档）" : "走势图", main]);
      if (sel.ew.o) g[0][1].push([ln("ew"), "等权全A（与" + wn + "同起点）"]);
      if (sel.erp.o) g[0][1].push([ln("erp"), en + "（按右轴 0–100% 读）"]);
      if (sel.trend.o) g.push(["背景 · 趋势档", [[sw("mch-bt2"), "上行"], [sw("mch-bt1"), "走平"], [sw("mch-bt0"), "下行"]]]);
      if (sel.ovs.o) g.push(["背景 · 超跌分级" + (sel.trend.o ? "（盖在趋势档上）" : ""), [1, 2, 3].map(function (k) { return [sw("mch-bo" + k), lvn[k]]; })]);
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
        else if (k === "erp") g.push(["副图 · " + en, [[ln("erp"), en + "（0 ~ 100%，越高越偏多）"], [ln("mch-dash"), "50%"]]]);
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
      var s = win[0], e = win[1], pa = priceAxis(s, e);
      var ser = [{ id: "wa", lineStyle: waLine(s, e), areaStyle: waArea(s, e), markLine: { data: gridLines(pa).concat(splitLine()) } }];
      if (sel.ew.o) ser.push({ id: "ew", data: ewData(s) });
      var o = { series: ser, yAxis: [{ id: "y0", min: pa.min, max: pa.max, axisLabel: { customValues: pa.ticks } }],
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
        // 指数那一行用这张图上的名字（01 叫中证全指，02 沿用方案的加权全A；是同一个指数）
        o.rows.slice(3).forEach(function (r) { rows.push([r[0] === "加权全A" && cfg.waName ? cfg.waName : r[0], r[1].replace("起点 = 100", "区间起点 = 100")]); });
        // 勾了超跌分级、股债性价比（叠加或副图）时，读数行也写它们
        if (sel.ovs.o || sel.ovs.s) rows.push(["超跌分级", S.lv[i] == null ? "—" : OVN[S.lv[i]] + " · 进入 " + om.ext + "：" + S.ne[i] + " 个"]);
        if (sel.erp.o || sel.erp.s) rows.push([cfg.erpName || "股债性价比", S.erp[i] == null ? "—" : fmt(S.erp[i] * 100, 1) + "%"]);
        rows.forEach(function (r) { var d = el("div"); d.appendChild(el("dt", "", r[0])); d.appendChild(el("dd", "", r[1])); dl.appendChild(d); });
        read.appendChild(dl);
        vt = U.valueText(i) + (pin === i ? "，已固定" : "");
      }
      // 能缩放的图（01、02）滑块覆盖全部历史；超跌分级页的图只在区间里移动，滑块的值从区间第一天算起（同改版前那张图）
      if (F.zoom) box.setAttribute("aria-valuenow", String(i + 1));
      else { box.setAttribute("aria-valuemax", String(win[1] - win[0] + 1)); box.setAttribute("aria-valuenow", String(i - win[0] + 1)); }
      if (vt) box.setAttribute("aria-valuetext", vt);
    }
    function count(f) { var k = 0; for (var i = win[0]; i <= win[1]; i++) if (f(i)) k++; return k; }
    function summary() {
      if (!sum) return;
      var s = win[0], e = win[1];
      var lv = function (a, k) { return count(function (i) { return a[i] === k; }); };
      sum.textContent = nb("当前区间：" + S.date[s] + " ~ " + S.date[e] + " 共 " + (e - s + 1) + " 个交易日。以区间起点 = 100 计，加权全A 到 "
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
      if (c >= 1 && c <= 9) { hl = c; showCellPanel(); }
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
    // 上一个 / 下一个事件：从固定的那天（没固定就从正在看的那天）往前或往后找
    function jump(dir) {
      var from = pin >= 0 ? pin : cur, k = -1, i;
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
      build();
      say(c ? "已在时间线的「所选格」一行标出 " + "①②③④⑤⑥⑦⑧⑨".charAt(c - 1) + " 的日子" : "已清除所选格");
    }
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
      zt = setTimeout(function () { chart.setOption(windowPatch(false)); after(); }, 90);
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
          chart.setOption({ legend: { selected: { "热合成": layerHp, "恐慌合成": layerHp } }, series: [{ id: "temp", lineStyle: layerHp ? TEMP_DIM : TEMP_LINE,
            markArea: { label: { show: !layerHp }, data: tempZones(!layerHp) } }] });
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
    var api = { chart: chart, build: build, view: view,
      go: function (g) {
        if (!g) return;
        if (g.cell && +g.cell >= 1 && +g.cell <= 9) setCell(+g.cell);
        if (g.date && idxOf[g.date] != null) setPin(idxOf[g.date]);
      },
      cell: setCell,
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
      label: "历史时间线，逐日读数", desc: "tl-sum-x tlx-help", title0: "指数", waName: "加权全A", erpName: M.erpName });
    return TL;
  }
  function initToday() {
    if (OVM || !$("ovm-chart")) return OVM;
    OVM = mainChart({ box: $("ovm-chart"), view: $("today"), read: $("ovm-read"), bar: $("ovm-bar"), ly: $("ovm-ly"), cu: [$("ovm-d0"), $("ovm-d1")],
      lg: $("ovm-lg"), ovsNames: M.ovs && M.ovs.names, S: v31Data(),
      ovs: M.ovs ? { nmax: M.ovs.nmax, x: M.ovs.x, ext: Math.round(M.ovs.ext * 100) + "%" } : null, feat: { zoom: true, pin: true },
      def: function () { return narrow() ? "1y" : "3y"; }, label: "中证全指与各维指标，逐日读数", desc: "ovm-help", title0: "中证全指", waName: "中证全指", erpName: M.erpName });
    return OVM;
  }

  // ================================================================= 状态矩阵（03 依据与验证）：所选格 20 日后收益的分布（直方图）
  function sgn(v) { return v > 0 ? "+" + v : v < 0 ? "−" + (-v) : "0"; }
  function tipStyle() {
    // 实色底、冰蓝细边加一圈淡外晕（同页面上的 .tip），不用模糊滤镜
    return { backgroundColor: C.raised, borderColor: alpha(C.main, 0.45), borderWidth: 1, padding: [6, 10], textStyle: { color: C.ink, fontSize: 12, fontFamily: FONT },
      extraCssText: "box-shadow: 0 0 12px " + alpha(C.main, 0.18) + ", 0 6px 18px " + alpha(C.bg, 0.55) + "; border-radius: 6px;" };
  }
  var dist = {};
  // 上下两个小图共用横轴：上面是空心的一组（前段 / 未确认），下面是实心的一组（后段 / 经确认）。
  // 纵轴是「占本组天数的百分比」，两组各自归一：两组天数差很多时（如 56 天对 227 天）比的是分布形状，不是样本量；天数写在各自的小标题里
  // fewH / fewS：这一组样本少（与表里的「样本少」同一套标记）。各自归一后，几天的一组每根柱都很高，
  // 画成淡色虚线框并在小标题里写明，不让它成为图上最重的一块（与 05 分组收益图的画法一致）
  function drawDist(box, hollow, solid, nameH, nameS, fewH, fewS) {
    if (!box || !box.offsetParent) return;   // 这一格的详情没显示
    var d = M.dist, lo = Math.round(d.lo * 100), st = Math.round(d.step * 100), hi = lo + d.n * st;
    var sum = function (a) { return a.reduce(function (p, q) { return p + q; }, 0); }, nH = sum(hollow), nS = sum(solid);
    var share = function (v, n) { return n ? v / n * 100 : 0; };
    var pts = function (a, n) { return a.map(function (v, i) { return { value: [lo + i * st + st / 2, share(v, n)], days: v }; }); };
    var c = dist[box.id];
    if (!c) c = dist[box.id] = mk(box); else c.resize();
    var x0 = Math.floor(lo / 10) * 10, x1 = Math.ceil(hi / 10) * 10;   // 横轴取整十，刻度正好落在 −20%、−10%、0…
    var bw = Math.max(2, (box.clientWidth - 34 - 10) / ((x1 - x0) / st) * 0.84);
    // 两个小图默认共用同一个纵轴上限，形状可以直接比。只有一组样本少时，上限按样本充足的那组定，样本少的那组另用自己的上限
    // （几天的一组每根柱都很高，按它定上限会把另一组压扁）；各自的刻度都标在轴上
    var topOf = function (a, n) { return Math.max.apply(null, a.map(function (v) { return share(v, n); })); };
    var up = function (t) { return Math.max(10, Math.ceil(t / 10) * 10); };
    var tH = topOf(hollow, nH), tS = topOf(solid, nS), shared = up(!fewH === !fewS ? Math.max(tH, tS) : fewH ? tS : tH);
    var ymH = fewH && !fewS ? up(tH) : shared, ymS = fewS && !fewH ? up(tS) : shared;
    var ph = Math.floor((box.clientHeight - 22 - 2 * 16 - 8) / 2), t1 = 16, t2 = t1 + ph + 8 + 16;
    var grid = function (t) { return { left: 34, right: 10, top: t, height: ph }; };
    var xa = function (gi, lab) {
      return { type: "value", gridIndex: gi, min: x0, max: x1, interval: 10, axisLine: { lineStyle: { color: C.line2 } }, axisTick: { show: false }, splitLine: { show: false },
        axisLabel: { show: lab, color: C.ink3, fontSize: 11, fontFamily: FONT, formatter: function (v) { return sgn(v) + "%"; } } };
    };
    var ya = function (gi, ymax) {
      return { type: "value", gridIndex: gi, min: 0, max: ymax, interval: ymax, splitLine: { lineStyle: { color: C.line } },
        axisLabel: { color: C.ink3, fontSize: 11, fontFamily: FONT, formatter: function (v) { return v + "%"; } } };
    };
    var FEW = { color: "transparent", borderColor: C.ink3, borderWidth: 1, borderType: "dashed" };
    var ttl = function (t, n, y, few) {
      return { text: "{t|" + t + "}{u|  " + n + " 天" + (few ? "（样本少）" : "") + "，纵轴为占这 " + n + " 天的比例}", left: 34, top: y, padding: 0,
        textStyle: { rich: { t: { color: C.ink2, fontWeight: 600, fontSize: 11, fontFamily: FONT }, u: { color: C.ink3, fontSize: 11, fontFamily: FONT } } } };
    };
    var zero = { silent: true, symbol: "none", animation: false, label: { show: false }, lineStyle: { color: C.ink3, type: "solid", width: 1 }, data: [{ xAxis: 0 }] };
    c.setOption({
      animation: false, backgroundColor: "transparent", textStyle: TXT,
      title: [ttl(nameH, nH, 0, fewH), ttl(nameS, nS, t2 - 16, fewS)],
      grid: [grid(t1), grid(t2)],
      tooltip: Object.assign({ trigger: "item", formatter: function (q) {
        var a = Math.round(q.value[0] - st / 2);
        return q.seriesName + "：" + sgn(a) + "% ~ " + sgn(a + st) + "%<br>" + q.data.days + " 天，占 " + fmt(q.value[1], 1) + "%";
      } }, tipStyle()),
      xAxis: [xa(0, false), xa(1, true)], yAxis: [ya(0, ymH), ya(1, ymS)],
      series: [
        { name: nameS, type: "bar", xAxisIndex: 1, yAxisIndex: 1, data: pts(solid, nS), barWidth: bw, itemStyle: fewS ? FEW : { color: C.ink2 }, emphasis: { disabled: true }, markLine: zero },
        { name: nameH, type: "bar", xAxisIndex: 0, yAxisIndex: 0, data: pts(hollow, nH), barWidth: bw, itemStyle: fewH ? FEW : { color: "transparent", borderColor: C.ink, borderWidth: 1 }, emphasis: { disabled: true }, markLine: zero }
      ]
    }, true);
  }
  function cellDist(n) {
    var d = M.dist;
    if (!d.cells[n]) return;
    drawDist($("dist-" + n), d.cells[n]["前段"], d.cells[n]["后段"], "前段", "后段");
    if (d.groups[n]) {
      // 样本少的判断沿用评估那一套（chart-data 里的 x.small 是组名清单，如「③ 经确认（含过热 override）」）
      var pre = "①②③④⑤⑥⑦⑧⑨".charAt(n - 1) + " ", sm = (M.x && M.x.small) || [];
      var few = function (name) { return sm.some(function (g) { return g.indexOf(pre + name) === 0; }); };
      drawDist($("distg-" + n), d.groups[n]["未确认"], d.groups[n]["经确认"], "未确认", "经确认", few("未确认"), few("经确认"));
    }
  }
  function selectedCell() { var m = document.querySelector('.mx .mc[aria-checked="true"]'); return m ? +m.getAttribute("data-cell") : 0; }

  // ================================================================= 模型验证（03 依据与验证）：把下面几张表画成图（数值都取自评估结果，表格仍在图下面）
  var evalDone = false, semChart = null, semNarrow = null, semDraw = null;
  // 05 的图重新量宽度；分组收益图的宽窄版式变了就整张重画（手机横竖屏切换、在别的视图里改过窗口大小之后回来）
  function evalResize() {
    all.forEach(function (c) { var d = c.getDom(); if (d && d.id && d.id.indexOf("ch-") === 0 && d.offsetParent) c.resize(); });
    var sb = $("ch-sem");
    if (semDraw && sb && sb.offsetParent && (sb.clientWidth < 560) !== semNarrow) semDraw();
  }
  function pctS(v, d) { return fmt(v * 100, d == null ? 1 : d, true) + "%"; }
  function axisV(extra) {
    return Object.assign({ type: "value", axisLine: { show: false }, axisTick: { show: false }, splitLine: { lineStyle: { color: C.line } },
      axisLabel: { color: C.ink3, fontSize: 11, fontFamily: FONT } }, extra || {});
  }
  function axisC(data, extra) {
    return Object.assign({ type: "category", data: data, axisLine: { lineStyle: { color: C.line2 } }, axisTick: { show: false },
      axisLabel: { color: C.ink2, fontSize: 11, fontFamily: FONT, interval: 0 } }, extra || {});
  }
  function legendS(data) {
    return { show: true, top: 0, right: 0, itemWidth: 10, itemHeight: 10, itemGap: 12, selectedMode: false, textStyle: { color: C.ink2, fontSize: 11, fontFamily: FONT }, data: data };
  }
  var HOLLOW = function (c) { return { color: "rgba(0,0,0,0)", borderColor: c || C.ink, borderWidth: 1 }; };
  var HATCH = { dashArrayX: [1, 0], dashArrayY: [2, 3], rotation: -Math.PI / 4, color: alpha(C.ink, 0.55) };
  function bar(name, data, style, extra) {
    return Object.assign({ name: name, type: "bar", data: data, itemStyle: style, emphasis: { disabled: true }, barGap: "12%", barCategoryGap: "32%" }, extra || {});
  }
  function base(o) { return Object.assign({ animation: false, backgroundColor: "transparent", textStyle: TXT }, o); }
  function tipAxis(f) { return Object.assign({ trigger: "axis", axisPointer: { type: "shadow", shadowStyle: { color: alpha(C.main, 0.07) } }, formatter: f }, tipStyle()); }
  function initEval() {
    if (evalDone) return;
    var ev = M.ev, X = M.x || {};
    var small = {}; (X.small || []).forEach(function (g) { small[g] = 1; });
    var c, box;

    // ---- 分组收益：③ / ⑨ 确认与否、底部修复（全样本），旁边放「单用 60 日线」基准（分前段、后段）
    // 这张图的版式（左右留白、组名长短）按容器宽窄分两套：窗口从宽变窄或反过来时要整张重画，所以写成可以重复调用的函数
    semDraw = function () {
      var box = $("ch-sem");
      if (!box || !box.offsetParent) return;
      var tg = X.today_group || "";
      var rows = ev.semantic.map(function (g) { return { name: g.group, v: g.mean20, win: g.win20, n: g.days + " 天 / " + g.episodes + " 段", few: !!small[g.group], kind: "g",
        mine: !!tg && g.group.indexOf(tg) === 0 }; });
      ["前段", "后段"].forEach(function (seg) {
        (ev.base[seg] || []).forEach(function (b) { rows.push({ name: "基准 " + b.state + "（" + seg + "）", v: b.mean20, win: b.win20, n: b.days + " 天", kind: "b" }); });
      });
      var narrowBox = box.clientWidth < 560;
      // 窄屏：组名用短写，条的右边只标收益，胜率和天数点一下看提示（下面的表里也有）
      var shortName = function (r) { return r.kind === "b" ? r.name.replace("基准 60日", "").replace("（", "·").replace("）", "").replace("段", "") : r.name.split("（")[0].replace("期间", ""); };
      // 横轴只按样本充足的组定范围：样本少的组（几天到二十几天）均值往往最大，按它们定范围会把样本多的组压成短桩，第一眼也落在它们身上。
      // 样本少的条画成淡色虚线框；超出横轴的截到边上，加一个小三角，数值照写。
      var ok = rows.filter(function (r) { return !r.few && r.v != null; }), ref = ok.length ? ok : rows;
      var vmax = Math.max.apply(null, ref.map(function (r) { return r.v || 0; })) * 100, vmin = Math.min.apply(null, ref.map(function (r) { return r.v || 0; })) * 100;
      var x0 = Math.min(-3, Math.floor(vmin / 3) * 3), x1 = Math.max(3, Math.ceil(vmax * (narrowBox ? 1.4 : 1) / 3) * 3);
      var pv = function (r) { return r.v == null ? null : Math.round(r.v * 10000) / 100; };
      var cut = function (r) { var v = pv(r); return v != null && (v > x1 || v < x0); };
      var yName = function (r) { return narrowBox ? shortName(r) : r.name; };
      semNarrow = narrowBox;
      if (!semChart) semChart = mk(box);
      semChart.setOption(base({
        grid: { left: narrowBox ? 76 : 236, right: narrowBox ? 8 : 214, top: 6, bottom: 24, containLabel: false },
        tooltip: Object.assign({ trigger: "item", formatter: function (q) { var r = rows[q.dataIndex];
          return r.name + (r.mine ? "（截止日属此组）" : "") + "<br>20 日后 " + pctS(r.v, 2) + "，胜率 " + fmt(r.win * 100, 0) + "%，" + r.n + (r.few ? "（样本少" + (cut(r) ? "，条已截断" : "") + "）" : ""); } }, tipStyle()),
        xAxis: axisV({ min: x0, max: x1,
          axisLabel: { color: C.ink3, fontSize: 11, fontFamily: FONT, formatter: function (v) { return sgn(v) + "%"; } } }),
        yAxis: axisC(rows.map(yName), { inverse: true, axisLine: { show: false },
          axisLabel: { color: C.ink2, fontSize: 11, fontFamily: FONT, interval: 0, width: narrowBox ? 70 : 224, overflow: "truncate",
            // 截止日所属的组：行名加粗，宽屏另写「截止日属此组」
            formatter: function (v, i) { var r = rows[i]; return r && r.mine ? "{b|" + v + (narrowBox ? "" : " · 截止日属此组") + "}" : v; },
            rich: { b: { color: C.ink, fontWeight: 600, fontSize: 11, fontFamily: FONT } } } }),
        series: [{
          type: "bar", barWidth: 12, emphasis: { disabled: true },
          data: rows.map(function (r) {
            var col = r.kind === "b" ? C.ink3 : r.v >= 0 ? C.up : C.dn, v = pv(r);
            return { value: v == null ? null : Math.max(x0, Math.min(x1, v)),
              itemStyle: r.few ? { color: "transparent", borderColor: C.ink3, borderWidth: 1, borderType: "dashed" } : { color: col },
              // 数值一律写在 0 线右侧（负值的条向左伸，右边正好空着），不和左边的组名挤在一起
              // 样本少的组不在图上写胜率（几天的胜率没有参考意义，表里有），只写收益、样本量和「样本少」
              // 窄屏右边没有留白：截断到右边缘的条，数值写在条里面（靠右，让开小三角）
              label: { show: true, position: narrowBox && cut(r) && v > 0 ? "insideRight" : "right", color: r.few ? C.ink3 : C.ink2, fontSize: 11, fontFamily: FONT,
                distance: narrowBox && cut(r) && v > 0 ? 16 : 6,
                formatter: function () { return pctS(r.v, 1) + (narrowBox ? "" : (r.few ? "" : " · 胜率 " + fmt(r.win * 100, 0) + "%") + " · " + r.n) + (r.few ? " · 样本少" : ""); } } };
          }),
          markLine: { silent: true, symbol: "none", animation: false, label: { show: false }, lineStyle: { color: C.ink3, type: "solid", width: 1 }, data: [{ xAxis: 0 }] }
        }, {
          // 截断记号：条超出横轴时，在条的末端里面画一个朝外的小三角（画在里面，不压住左边的组名和右边的数值）
          type: "scatter", silent: true, symbol: "triangle", symbolSize: 7, itemStyle: { color: C.ink2 }, emphasis: { disabled: true }, clip: false, z: 5,
          data: rows.filter(cut).map(function (r) { var hi = pv(r) > 0; return { value: [hi ? x1 : x0, yName(r)], symbolRotate: hi ? -90 : 90, symbolOffset: [hi ? -7 : 7, 0] }; })
        }]
      }), true);
    };
    semDraw();

    // ---- η²：九格 vs 基准，以及在 60 日线同一侧内部九格还能解释多少
    if ((box = $("ch-info")) && box.offsetParent) {
      var cats = [], s1 = [], s2 = [], s3 = [], s4 = [];
      ["前段", "后段"].forEach(function (seg) { ["5", "20"].forEach(function (h) {
        var d = ev.info[seg][h];
        cats.push(seg + " · " + h + " 日"); s1.push(d.eta2_model); s2.push(d.eta2_base);
        s3.push(d.within_base["60日线上"].eta2); s4.push(d.within_base["60日线下"].eta2);
      }); });
      var names = ["九格", "基准：60 日线", "九格｜60 日线上", "九格｜60 日线下"];
      c = mk(box);
      c.setOption(base({
        grid: { left: 40, right: 8, top: 44, bottom: 24 },
        legend: Object.assign(legendS(names), { left: 0, right: "auto", itemGap: 10 }),
        tooltip: tipAxis(function (ps) { return ps[0].axisValue + "<br>" + ps.map(function (q) { return q.seriesName + " " + fmt(q.value, 3); }).join("<br>"); }),
        xAxis: axisC(cats), yAxis: axisV({ min: 0, axisLabel: { color: C.ink3, fontSize: 11, fontFamily: FONT, formatter: function (v) { return fmt(v, 2); } } }),
        series: [bar(names[0], s1, { color: C.ink }), bar(names[1], s2, HOLLOW(C.ink2)),
          bar(names[2], s3, { color: C.ink3 }), bar(names[3], s4, { color: C.ink3, decal: HATCH })]
      }));
    }
    if ((box = $("ch-ic")) && box.offsetParent) {
      var hs = Object.keys(ev.oos_ic);
      // 数值标在柱的外端：正值在上，负值在下
      var icPts = function (k) { return hs.map(function (h) { var v = ev.oos_ic[h][k];
        return { value: v, label: { show: true, position: v >= 0 ? "top" : "bottom", color: C.ink2, fontSize: 11, fontFamily: FONT, formatter: function (q) { return fmt(q.value, 3, true); } } }; }); };
      c = mk(box);
      c.setOption(base({
        grid: { left: 48, right: 8, top: 30, bottom: 24 },
        legend: legendS(["九格", "基准：60 日线"]),
        tooltip: tipAxis(function (ps) { var h = hs[ps[0].dataIndex]; return ps[0].axisValue + "（后段 " + ev.oos_ic[h].n + " 天）<br>" + ps.map(function (q) { return q.seriesName + " " + fmt(q.value, 3, true); }).join("<br>"); }),
        xAxis: axisC(hs.map(function (h) { return h + " 日"; })),
        yAxis: axisV({ axisLabel: { color: C.ink3, fontSize: 11, fontFamily: FONT, formatter: function (v) { return fmt(v, 2, true); } } }),
        series: [bar("九格", icPts("ic_model"), { color: C.ink }, { barWidth: 22,
            markLine: { silent: true, symbol: "none", animation: false, label: { show: false }, lineStyle: { color: C.ink3, type: "solid", width: 1 }, data: [{ yAxis: 0 }] } }),
          bar("基准：60 日线", icPts("ic_base"), HOLLOW(C.ink2), { barWidth: 22 })]
      }));
    }

    // ---- 切换稳定性：四种做法 × 前段 / 后段 / 全段
    var meth = Object.keys(ev.stability), mshort = meth.map(function (k) { return k.split("（")[0]; });
    var segs = ["前段", "后段", "全段"], segStyle = [HOLLOW(C.ink2), { color: C.ink3 }, { color: C.ink }];
    // 「5 日内切回次数」是区间累计数：只画前段、后段（副标题写明两段各多长），不画「全段」——它只是两段相加，摆在一起会被当成第三个可比的量
    [["ch-sw", "per_year", 1, segs], ["ch-fb", "flip_back_5d", 0, segs.slice(0, 2)]].forEach(function (cfg) {
      if (!(box = $(cfg[0])) || !box.offsetParent) return;
      c = mk(box);
      c.setOption(base({
        grid: { left: 36, right: 8, top: 30, bottom: 24 },
        legend: legendS(cfg[3]),
        tooltip: tipAxis(function (ps) { return meth[ps[0].dataIndex] + "<br>" + ps.map(function (q) { return q.seriesName + " " + fmt(q.value, cfg[2]) + (cfg[2] ? "" : " 次"); }).join("<br>"); }),
        xAxis: axisC(mshort), yAxis: axisV({ min: 0, minInterval: 1 }),
        series: cfg[3].map(function (sg, i) { return bar(sg, meth.map(function (k) { return ev.stability[k][sg][cfg[1]]; }), segStyle[i]); })
      }));
    });

    // ---- 参数敏感性：保存下来的各组（前段）每年切换次数与 η²；原参数与前段最优从前段到后段
    var sn = ev.sensitivity;
    if (sn && (box = $("ch-grid")) && box.offsetParent) {
      var best = sn.best, isBest = function (g) { return g.g === best.g && g.m === best.m && g.kt === best.kt && g.km === best.km; };
      var label = function (g) { return "阈值带 ×" + g.g + "，映射常数 ×" + g.m + "，K = " + g.kt + "/" + g.km; };
      c = mk(box);
      c.setOption(base({
        grid: { left: 46, right: 14, top: 46, bottom: 38 },
        legend: legendS(["保存的各组", "前段最优", "方案原参数"]),
        tooltip: Object.assign({ trigger: "item", formatter: function (q) { return (q.data.t || q.seriesName) + "<br>前段每年切换 " + fmt(q.value[0], 1) + " 次，前段 η² " + fmt(q.value[1], 3); } }, tipStyle()),
        xAxis: axisV({ name: "前段每年切换次数", nameLocation: "middle", nameGap: 24, nameTextStyle: { color: C.ink3, fontSize: 11, fontFamily: FONT }, scale: true }),
        yAxis: axisV({ name: box.clientWidth < 420 ? "" : "前段 η²（20 日）", nameTextStyle: { color: C.ink3, fontSize: 11, fontFamily: FONT, align: "left" }, min: 0,
          axisLabel: { color: C.ink3, fontSize: 11, fontFamily: FONT, formatter: function (v) { return fmt(v, 2); } } }),
        series: [
          { name: "保存的各组", type: "scatter", symbolSize: 8, itemStyle: { color: C.ink3 }, emphasis: { scale: 1.3 },
            data: sn.grid.filter(function (g) { return !isBest(g); }).map(function (g) { return { value: [g.sw_train, g.eta2_train], t: label(g) }; }),
            markLine: { silent: true, symbol: "none", animation: false, lineStyle: { color: C.ink3, type: [3, 3], width: 1 },
              label: { show: true, formatter: box.clientWidth < 420 ? "原参数" : "原参数的切换次数", position: "end", color: C.ink3, fontSize: 11, fontFamily: FONT, distance: 4 }, data: [{ xAxis: sn.orig_train.sw }] } },
          { name: "前段最优", type: "scatter", symbol: "diamond", symbolSize: 13, itemStyle: { color: C.ink },
            data: [{ value: [best.sw_train, best.eta2_train], t: "前段最优：" + label(best) }] },
          { name: "方案原参数", type: "scatter", symbol: "circle", symbolSize: 11, itemStyle: HOLLOW(C.ink),
            data: [{ value: [sn.orig_train.sw, sn.orig_train.eta2], t: "方案原参数" }] }]
      }));
    }
    if (sn && (box = $("ch-wf")) && box.offsetParent) {
      // 两条线的数值标在点的外侧：前段标左边，后段标右边；后段两个数很近时一上一下错开
      var close = Math.abs(sn.test.orig.eta2 - sn.test.best.eta2) < 0.02, up = sn.test.orig.eta2 >= sn.test.best.eta2 ? -1 : 1;
      var ln = function (name, a, b, st, sym, dir) {
        var lab = function (pos, off) { return { show: true, color: C.ink2, fontSize: 11, fontFamily: FONT, formatter: function (q) { return fmt(q.value, 3); }, position: pos, offset: off, distance: 8 }; };
        return { name: name, type: "line", symbol: sym, symbolSize: 9, lineStyle: st, itemStyle: { color: C.ink, borderColor: C.ink }, emphasis: { disabled: true },
          data: [{ value: a, label: lab("left", [0, 0]) }, { value: b, label: lab("right", [0, close ? dir * 7 : 0]) }] };
      };
      c = mk(box);
      c.setOption(base({
        grid: { left: 46, right: 46, top: 30, bottom: 24 },
        legend: legendS(["方案原参数", "前段最优参数"]),
        tooltip: tipAxis(function (ps) { return ps[0].axisValue + " η²（20 日）<br>" + ps.map(function (q) { return q.seriesName + " " + fmt(q.value, 3); }).join("<br>"); }),
        xAxis: axisC(["前段", "后段"], { boundaryGap: true }),
        yAxis: axisV({ min: 0, axisLabel: { color: C.ink3, fontSize: 11, fontFamily: FONT, formatter: function (v) { return fmt(v, 2); } } }),
        series: [ln("方案原参数", sn.orig_train.eta2, sn.test.orig.eta2, { color: C.ink, width: 1.5 }, "emptyCircle", up),
          ln("前段最优参数", sn.best.eta2_train, sn.test.best.eta2, { color: C.ink2, width: 1.5, type: [5, 3] }, "diamond", -up)]
      }));
    }
    evalDone = true;
  }

  // ================================================================= 对外
  var rs = 0;
  window.addEventListener("resize", function () {
    clearTimeout(rs);
    rs = setTimeout(function () {
      MCS.forEach(function (m) { if (m.view && m.view.classList.contains("is-active")) m.build(); });
      if ($("grid").classList.contains("is-active")) cellDist(selectedCell());
      evalResize();
    }, 150);
  }, { passive: true });

  window.MSCharts = {
    // 进到有图的视图、换一格：视图和详情先切过去，图随后画（新建图表是重活）
    enter: function (view, go) {
      soon(function () {
        if (!$(view).classList.contains("is-active")) return;   // 这一会儿又切走了
        if (view === "timeline") { var t = initTimeline(); if (t) { if (t.chart.getWidth() !== $("tlx-chart").clientWidth) t.build(); t.go(go); } }
        else if (view === "today") { var o = initToday(); if (o && o.chart.getWidth() !== $("ovm-chart").clientWidth) o.build(); }
        else if (view === "grid") cellDist(selectedCell());
        else if (view === "eval") { if (evalDone) evalResize(); else initEval(); }
      });
    },
    cell: function () { soon(function () { if ($("grid").classList.contains("is-active")) cellDist(selectedCell()); }); },
    // 超跌分级页的主图：docs/oversold.js 在试算器的数据加载好之后调用。日期轴是超跌分级页自己的（2004 年起），方案 v3.1 的列按日期对上
    ovs: function (o) {
      if (OVSC) return OVSC;
      if (!$("ovs-mc") || !o || !o.date || !o.date.length) return null;
      var S = alignV31(o.date);
      S.date = o.date; S.wa = o.wa; S.ew = o.ew || []; S.erp = o.erp || []; S.lv = o.lv; S.ne = o.ne;
      OVSC = mainChart({ box: $("ovs-mc"), view: $("oversold"), ly: $("ovs-ly"), lg: $("ovs-lg"), ovsNames: o.names, S: S, feat: {}, win: [o.i0, o.e != null ? o.e : o.date.length - 1],
        ovs: { nmax: o.nmax, x: o.x, ext: o.ext }, onDay: o.onDay, label: "超跌级别走势：选中的交易日", desc: o.desc, title0: "中证全指", waName: "中证全指",
        erpName: o.erpName });
      return OVSC;
    }
  };
})();
