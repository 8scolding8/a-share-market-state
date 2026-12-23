/* 超跌分级页：区间选择、图上逐日读数、试算器（按所选门槛重算各级的天数、段数、之后的涨跌和图上的底色）。
   进到本页时才加载 oversold-data.js；没有脚本、?static=1 或加载失败时，页面停在生成器写好的静态内容（现行门槛、默认区间）。
   区间（用户 12-09 要求可选近十年、五年、三年、一年、今年以来）：图、各级的表现、各段和 x 对照都只看所选区间。
   计算与 mstate/lib/oversold.py 一一对应，区间和图的几何与 mstate/site/oversold_view.py 相同；
   在 node 里 require 时只导出计算和画图的函数（tests/test_oversold.py 对账用）。
   ES2017，无依赖。 */
(function () {
  "use strict";

  // ---------------------------------------------------------------- 计算（与 oversold.py 相同）
  function decode(D) {   // 各门槛、各类每天进入分位的个数：一天一个 36 进制字符
    var K = {};
    Object.keys(D.k).forEach(function (t) {
      K[t] = D.k[t].map(function (s) {
        var a = new Uint8Array(s.length);
        for (var i = 0; i < s.length; i++) a[i] = parseInt(s.charAt(i), 36);
        return a;
      });
    });
    return K;
  }
  function paths(c, h) {   // evidence.target_paths：次日收盘进场；最大不利 = 之后 h 日（不含进场日）最低收盘相对进场价，不为正
    var n = c.length, f = new Float64Array(n).fill(NaN), m = new Float64Array(n).fill(NaN);
    for (var i = 0; i + 1 + h < n; i++) {
      var e = c[i + 1], x = c[i + 1 + h];
      if (c[i] == null || e == null || x == null) continue;   // 当天没有收盘价的日子没有路径（同 Python 先 dropna；加权全A 2004-12-31 才有）
      f[i] = x / e - 1;
      var lo = Infinity, bad = false;
      for (var j = i + 2; j <= i + 1 + h; j++) { if (c[j] == null) { bad = true; break; } if (c[j] < lo) lo = c[j]; }
      if (!bad) m[i] = Math.min(lo / e - 1, 0);
    }
    return { fwd: f, mae: m };
  }
  function levels(D, K, r) {   // r = {tail, ext, x}（tail、ext 是 D.k 的键）
    var n = D.dates.length, kt = K[r.tail], ke = K[r.ext], nc = D.cats.length, c;
    var l2 = D.cfg.l2cats.map(function (x) { return D.cats.indexOf(x); });
    var o = { l1: new Uint8Array(n), l2: new Uint8Array(n), l3: new Uint8Array(n), lv: new Uint8Array(n), ne: new Uint8Array(n) };
    for (var i = 0; i < n; i++) {
      var a = 0, b = 1, s = 0;
      for (c = 0; c < nc; c++) { if (kt[c][i] >= D.cfg.l1min) a = 1; s += ke[c][i]; }
      for (c = 0; c < l2.length; c++) if (kt[l2[c]][i] < 1) b = 0;
      o.l1[i] = a; o.l2[i] = b; o.ne[i] = s; o.l3[i] = s >= r.x ? 1 : 0;
      o.lv[i] = o.l3[i] ? 3 : b ? 2 : a ? 1 : 0;
    }
    return o;
  }
  function episodes(mask, gap) {
    var out = [];
    for (var i = 0; i < mask.length; i++) {
      if (!mask[i]) continue;
      var last = out[out.length - 1];
      if (last && i - last[1] <= gap) { last[1] = i; last[2]++; } else out.push([i, i, 1]);
    }
    return out;
  }
  function agg(f, m) {
    var n = 0, s = 0, w = 0, ms = 0, mn = 0;
    for (var i = 0; i < f.length; i++) {
      if (isNaN(f[i])) continue;
      n++; s += f[i]; if (f[i] > 0) w++;
      if (!isNaN(m[i])) { ms += m[i]; mn++; }
    }
    return n ? { n: n, mean: s / n, win: w / n, mae: mn ? ms / mn : null } : { n: 0, mean: null, win: null, mae: null };
  }
  function years(D, s0, e1) { return (Date.parse(D.dates[e1 == null ? D.dates.length - 1 : e1]) - Date.parse(D.dates[s0 || 0])) / 864e5 / 365.25; }
  // s0：区间第一天的下标（同 oversold.stats 的 start）。段仍按全部历史并，只留区间内开始的段；天数只数区间内的交易日；每年段数按区间长度算。
  // e1：区间最后一天的下标（用户 12-10 要求可以自定义时间段；不给 = 最后一天，与 Python 相同）。区间内开始的段照常看之后 20 / 60 日，可以越过 e1
  function stats(D, P, mask, s0, e1) {
    s0 = s0 || 0;
    if (e1 == null) e1 = mask.length - 1;
    var eps = episodes(mask, D.cfg.gap).filter(function (e) { return e[0] >= s0 && e[0] <= e1; }), st = eps.map(function (e) { return e[0]; });
    var early = st.map(function (i) { return D.dates[i] <= D.cfg.split; });
    var y = years(D, s0, e1), days = 0;
    for (var i = s0; i <= e1; i++) days += mask[i] ? 1 : 0;
    var out = { days: days, episodes: eps.length, per_year: y > 0 ? eps.length / y : null, by: {},
      eps: eps.map(function (e) { return { start: D.dates[e[0]], end: D.dates[e[1]], days: e[2] }; }) };
    Object.keys(P).forEach(function (k) {
      var f = st.map(function (i) { return P[k].fwd[i]; }), m = st.map(function (i) { return P[k].mae[i]; });
      var pick = function (want) { return [f.filter(function (_, j) { return early[j] === want; }), m.filter(function (_, j) { return early[j] === want; })]; };
      var e = pick(true), l = pick(false), a = agg(f, m);
      a.early = agg(e[0], e[1]); a.late = agg(l[0], l[1]);
      a.each = f.map(function (x) { return isNaN(x) ? null : x; }); a.each_mae = m.map(function (x) { return isNaN(x) ? null : x; });
      out.by[k] = a;
    });
    return out;
  }
  function baseline(D, P, s0, e1) {   // 平时：区间内（下标 s0 … e1）所有已满期的交易日
    s0 = s0 || 0;
    var out = {};
    Object.keys(P).forEach(function (k) {
      var end = e1 == null ? P[k].fwd.length : e1 + 1;
      var f = Array.prototype.slice.call(P[k].fwd, s0, end), m = Array.prototype.slice.call(P[k].mae, s0, end);
      var e = f.map(function (_, i) { return D.dates[i + s0] <= D.cfg.split; });
      var a = agg(f, m);
      a.early = agg(f.filter(function (_, i) { return e[i]; }), m.filter(function (_, i) { return e[i]; }));
      a.late = agg(f.filter(function (_, i) { return !e[i]; }), m.filter(function (_, i) { return !e[i]; }));
      out[k] = a;
    });
    return out;
  }
  function allPaths(D) {
    var P = {};
    Object.keys(D.cfg.targets).forEach(function (t) {
      D.cfg.horizons.forEach(function (h) { P[t + h] = paths(D.close[t], h); });
    });
    return P;
  }

  // ---------------------------------------------------------------- 区间（同 oversold_view.win_start、has_early）
  // 近 N 年：截止日往前推 N 个日历年（同月同日），取那天之后的交易日；今年以来：截止日所在年份的交易日；全部：0
  function winStart(D, r) {
    var d = D.dates, last = d[d.length - 1], m = /^(\d+)y$/.exec(r), i = 0, cut;
    if (r === "ytd") { cut = last.slice(0, 4) + "-01-01"; while (i < d.length && d[i] < cut) i++; return i; }
    if (!m) return 0;
    cut = String(+last.slice(0, 4) - +m[1]) + last.slice(4);   // 2 月 29 日推到没有这天的年份时，按字符串比较等于推到 2 月 28 日
    while (i < d.length && d[i] <= cut) i++;
    return i;
  }
  // 区间在前后分界前一年或更早开始时，才把统计分成前后两段列出
  function hasEarly(D, d0) { var s = D.cfg.split; return d0 <= String(+s.slice(0, 4) - 1) + s.slice(4); }

  // ---------------------------------------------------------------- 图的几何（同 oversold_view；g = {l, r, bt, pb, nt, nb, ax, nmax, i0, w}）
  function fix(v, d) {   // 同 Python 的 f"{v:.df}"：恰好在一半上时取偶（toFixed 取大的，5/8 会写成 63%，生成器写 62%）
    var a = Math.abs(v), p = Math.pow(10, d), q;
    if (a * Math.pow(2, d + 1) % 2 !== 1) return v.toFixed(d);
    q = Math.floor(a * p);
    return (v < 0 ? "-" : "") + ((q + q % 2) / p).toFixed(d);
  }
  function f1(v) { return fix(v, 1); }
  function X(g, i) { return g.l + (g.w > 1 ? (i - g.i0) / (g.w - 1) : 0) * (g.r - g.l); }   // i 是全部历史里的下标
  function Y1(g, v) { return g.nb - Math.min(v, g.nmax) / g.nmax * (g.nb - g.nt); }
  function bands(g, lv) {   // 同 oversold_view.bands：同一级别连续的日子画成一块；一天的宽度不足 1 个单位时按 1 个单位画
    var dx = (g.r - g.l) / Math.max(g.w - 1, 1), out = [], end = g.i0 + g.w, i = g.i0;
    while (i < end) {
      var v = lv[i];
      if (!v) { i++; continue; }
      var j = i;
      while (j + 1 < end && lv[j + 1] === v) j++;
      var x0 = X(g, i) - dx / 2, x1 = X(g, j) + dx / 2;
      out.push('<rect class="ovs-b' + v + '" x="' + f1(x0) + '" y="' + g.bt + '" width="' + f1(Math.max(x1 - x0, 1)) + '" height="' + (g.nb - g.bt) + '"/>');
      i = j + 1;
    }
    return out.join("");
  }
  function bars(g, ne) {   // 同 oversold_view.bars：每天进入极端分位的指标个数（竖线）
    var d = "";
    for (var i = g.i0; i < g.i0 + g.w; i++) if (ne[i] > 0) d += "M" + f1(X(g, i)) + " " + g.nb + "V" + f1(Y1(g, ne[i]));
    return d;
  }
  function priceTicks(lo, hi) {   // 同 oversold_view._price_ticks
    var steps = [200, 500, 1000, 2000, 5000];
    for (var k = 0; k < steps.length; k++) {
      var s = steps[k], t = [];
      for (var v = Math.ceil(lo / s) * s; v <= Math.floor(hi); v += s) t.push(v);
      if (t.length <= 5) return t;
    }
    return [];
  }
  function price(g, c) {   // 中证全指（对数刻度）：折线的点和纵轴刻度，按区间内的高低定刻度
    var lo = Infinity, hi = -Infinity, i, end = g.i0 + g.w;
    for (i = g.i0; i < end; i++) if (c[i] != null) { if (c[i] < lo) lo = c[i]; if (c[i] > hi) hi = c[i]; }
    lo *= 0.97; hi *= 1.03;
    var l0 = Math.log(lo), l1 = Math.log(hi);
    var py = function (v) { return g.bt + (1 - (Math.log(v) - l0) / (l1 - l0)) * (g.pb - g.bt); };
    var pts = [];
    for (i = g.i0; i < end; i++) if (c[i] != null) pts.push(f1(X(g, i)) + "," + f1(py(c[i])));
    var yt = priceTicks(lo, hi).map(function (t) {
      var y = f1(py(t));
      return '<line class="ovs-g" x1="' + g.l + '" x2="' + g.r + '" y1="' + y + '" y2="' + y + '"/><text class="ovs-yl" x="' + (g.l - 6) + '" y="' + f1(py(t) + 4) + '">' + t + "</text>";
    }).join("");
    return { pts: pts.join(" "), yt: yt };
  }
  // 横轴刻度（同 oversold_view.x_ticks）：区间超过 730 天按年，否则按月（1 月标年份，其余标「M月」）；只在换年（月）的那天标
  function xTicks(g, d) {
    var end = g.i0 + g.w, yearly = (Date.parse(d[end - 1]) - Date.parse(d[g.i0])) / 864e5 > 730, out = "";
    for (var i = g.i0; i < end; i++) {
      var a = d[i];
      var nw = i === 0 ? yearly && a.slice(5, 7) === "01" : yearly ? a.slice(0, 4) !== d[i - 1].slice(0, 4) : a.slice(0, 7) !== d[i - 1].slice(0, 7);
      if (!nw) continue;
      var mo = +a.slice(5, 7), x = f1(X(g, i));
      out += '<line class="ovs-g" x1="' + x + '" x2="' + x + '" y1="' + g.nb + '" y2="' + (g.nb + 5) + '"/><text class="ovs-xl" x="' + x + '" y="' + g.ax + '">' +
        (yearly || mo === 1 ? a.slice(0, 4) : mo + "月") + "</text>";
    }
    return out;
  }
  // 叠加曲线（同 oversold_view.ov_y / overlay；12-10 会议要求叠加股债性价比）：0–100% 对应价格图的下沿到上沿，没有值的日子断开
  function ovY(g, v) { return g.bt + (1 - Math.min(Math.max(v, 0), 1)) * (g.pb - g.bt); }
  function overlay(g, v) {
    var d = "", prev = false;
    for (var i = g.i0; i < g.i0 + g.w; i++) {
      if (v[i] == null) { prev = false; continue; }
      d += (prev ? "L" : "M") + f1(X(g, i)) + " " + f1(ovY(g, v[i]));
      prev = true;
    }
    return d;
  }
  // ---------------------------------------------------------------- 字和「之后表现」的图（同 oversold_page.nice / lolli / perf）
  function esc(s) { return String(s).replace(/[&<>"]/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]; }); }
  function pct(x, d, sign) {   // 同 fmt.pct：U+2212 负号，四舍五入为 0 的不带正负号
    if (x == null || isNaN(x)) return "—";
    if (Math.abs(x * 100) < 0.5 * Math.pow(10, -d)) { x = 0; sign = false; }
    var s = fix(x * 100, d);
    return ((sign && x > 0 ? "+" : "") + s).replace("-", "−") + "%";
  }
  function num(x, d) {
    if (x == null || isNaN(x)) return "—";
    if (Math.abs(x) < 0.5 * Math.pow(10, -d)) x = 0;
    return fix(x, d).replace("-", "−");
  }
  function cls(x) { return x == null || isNaN(x) ? "" : x > 5e-4 ? "up" : x < -5e-4 ? "dn" : ""; }
  function nice(vals) {   // 收益横轴的两头（整数百分点）：含 0，按 5（跨度大时 10）个百分点取整
    var lo = Math.min.apply(null, [0].concat(vals)) * 100, hi = Math.max.apply(null, [0].concat(vals)) * 100, s = hi - lo <= 40 ? 5 : 10;
    var a = Math.floor(lo / s + 1e-9) * s, b = Math.ceil(hi / s - 1e-9) * s;
    return [a, b > a ? b : a + s];
  }
  function lolli(v, ref, a, b, few) {   // 点在 v，横线拉到「平时」ref 那条竖线；few 画空心
    var p = function (q) { return (Math.min(Math.max(q, a), b) - a) / (b - a) * 100; };
    var z = "--z:" + f1(p(0)) + "%" + (ref == null ? "" : ";--m:" + f1(p(ref)) + "%");
    if (v == null) return '<span class="ovs-lt" style="' + z + '"></span>';
    var s = ref == null ? "" : '<i style="left:' + f1(Math.min(p(v), p(ref))) + "%;width:" + f1(Math.abs(p(v) - p(ref))) + '%"></i>';
    return '<span class="ovs-lt" style="' + z + '">' + s + "<b" + (few ? ' class="few"' : "") + ' style="left:' + f1(p(v)) + '%"></b></span>';
  }
  function perf(rows, base, hs, few) {   // rows：[[级别名, 条件, {持有期: {mean, win, n}}]]；base：{持有期: {mean, win, n}}
    var vals = [];
    rows.forEach(function (r) { hs.forEach(function (h) { if (r[2][h].n) vals.push(r[2][h].mean); }); });
    hs.forEach(function (h) { if (base[h].n) vals.push(base[h].mean); });
    var q = nice(vals), a = q[0], b = q[1], x0 = function (t) { return (t - a) / (b - a) * 100; };
    var top = function (t, x, v) {   // 格名，「平时」写在它那条竖线的正上方
      return '<div class="ovs-pc"><b>' + t + '</b><span class="ovs-pr">' + (x == null ? "" : '<span class="ovs-pb" style="left:' + f1(Math.min(Math.max(x, 14), 86)) + '%">平时 ' + v + "</span>") + "</span></div>";
    };
    var ax = function (ts) { return '<div class="ovs-pc"><span class="ovs-pr">' + ts.map(function (t) { return "<span" + (t[2] ? ' class="ovs-nr"' : "") + ' style="left:' + f1(t[0]) + '%">' + t[1] + "</span>"; }).join("") + "</span></div>"; };
    var out = hs.map(function (h) {
      var d0 = base[h], m0 = d0.n ? d0.mean * 100 : null, w0 = d0.n ? d0.win * 100 : null;
      var body = rows.map(function (r) {
        var d = r[2][h], ok = !!d.n, thin = d.n < few, c = ok ? cls(d.mean) : "";
        return '<div class="ovs-pw"><div class="ovs-pn0"><b>' + esc(r[0]) + "</b><small>" + esc(r[1]) + "</small></div>" +
          '<div class="ovs-pc">' + lolli(ok ? d.mean * 100 : null, m0, a, b, thin) + '<span class="ovs-pv' + (c ? " " + c : "") + '">' + (ok ? pct(d.mean, 1, true) : "—") + "</span></div>" +
          '<div class="ovs-pc">' + lolli(ok ? d.win * 100 : null, w0, 0, 100, thin) + '<span class="ovs-pv">' + (ok ? pct(d.win, 0) : "—") + "<small>" + d.n + " 段</small></span></div></div>";
      }).join("");
      return '<div class="ovs-ph"><div class="ovs-pw ovs-pt"><div class="ovs-pn0"></div>' + top("之后 " + h + " 日 · 平均", m0 == null ? null : x0(m0), pct(d0.mean, 1, true)) + top("上涨概率", w0, pct(d0.win, 0)) + "</div>" + body +
        '<div class="ovs-pw ovs-pa"><div class="ovs-pn0"></div>' + ax([a, 0, b].filter(function (t, i, l) { return l.indexOf(t) === i; }).map(function (t) { return [x0(t), pct(t / 100, 0, true), t !== 0 && Math.abs(x0(t) - x0(0)) < 30]; })) +
        ax([0, 50, 100].map(function (t) { return [t, t + "%"]; })) + "</div></div>";
    });
    return '<div class="ovs-pf" role="img" aria-label="各级之后 ' + hs.join(" 日、") + ' 日的平均涨跌和上涨概率，与平时对照，数字同下表">' + out.join("") + "</div>";
  }
  var M = { decode: decode, paths: paths, levels: levels, episodes: episodes, stats: stats, baseline: baseline, allPaths: allPaths,
    winStart: winStart, hasEarly: hasEarly, bands: bands, bars: bars, price: price, xTicks: xTicks, overlay: overlay, pct: pct, nice: nice, lolli: lolli, perf: perf };
  if (typeof module === "object" && module.exports) { module.exports = M; return; }

  // ---------------------------------------------------------------- 页面
  var me = document.currentScript;
  var sec = document.getElementById("oversold");
  if (!sec || !me || /[?&]static=1(&|$)/.test(location.search)) return;
  var svg = document.getElementById("ovs-svg"), fig = document.getElementById("ovs-fig"), read = document.getElementById("ovs-read");
  var ctl = document.getElementById("ovs-ctl"), sum = document.getElementById("ovs-sum"), rg = document.getElementById("ovs-rg");
  var statsEl = document.getElementById("ovs-stats"), epsEl = document.getElementById("ovs-eps"), xtab = document.getElementById("ovs-xtab"), perfEl = document.getElementById("ovs-perf");
  var from = document.getElementById("ovs-from");
  if (!svg || !ctl || !rg || !xtab || !perfEl) return;
  var D, K, P, NE0, cur = null, R = null, at = -1, state = 0, MCH = null;
  var da = function (k) { return +svg.getAttribute("data-" + k); };
  // N：全部历史的天数；i0、w：所画区间的第一天和天数
  var G = { l: da("l"), r: da("r"), bt: da("bt"), pb: da("pb"), nt: da("nt"), nb: da("nb"), ax: da("ax"), nmax: da("nmax"), N: da("n"), i0: da("i0") };
  G.w = G.N - G.i0; G.e = G.N - 1;   // G.e：区间最后一天（自定义时间段可以不到最后一天，用户 12-10）；G.w = G.e − G.i0 + 1
  var cu0 = document.getElementById("ovs-d0"), cu1 = document.getElementById("ovs-d1");

  function tp(k) { return (parseFloat(k) * 100).toFixed(0) + "%"; }
  function ret(a) {
    if (!a || !a.n) return "—";
    return [pct(a.mean, 1, true) + '<span class="ovs-w"> · ' + pct(a.win, 0) + "</span>", cls(a.mean)];
  }
  function one(v) { return v == null || isNaN(v) ? "—" : [pct(v, 1, true), cls(v)]; }
  function split(a) { return !a || !a.n ? "—" : a.n + " 段 · " + pct(a.mean, 1, true); }
  function seq(a, b) { var o = []; for (var i = a; i <= b; i++) o.push(i); return o; }
  function table(head, rows, k, numCols, label, region) {   // 同 fmt.table 的结构；region：滚动区的名称（默认取首列列名）
    var h = head.map(function (c, i) {
      var pre = Array.isArray(c) ? c[1] : "", p = (pre ? c[0] : c).split("\n"), t = esc(p[0]) + (p[1] ? '<span class="th-s">' + esc(p[1]) + "</span>" : "");   // [列名, 图题]：图题排在列名左边
      return '<th scope="col"' + (numCols.indexOf(i) >= 0 ? ' class="num"' : "") + ">" + (pre ? pre + '<span class="th-w">' + t + "</span>" : t) + "</th>";
    }).join("");
    var b = rows.map(function (r) {
      return "<tr>" + r.map(function (c, i) {
        var t = Array.isArray(c) ? c[0] : c, x = Array.isArray(c) ? c[1] : "";
        var cl = [numCols.indexOf(i) >= 0 ? "num" : "", x, t === "—" ? "nil" : ""].filter(Boolean).join(" ");
        var tag = i ? "td" : 'th scope="row"';
        return "<" + tag + (cl ? ' class="' + cl + '"' : "") + ">" + t + "</" + tag.split(" ")[0] + ">";
      }).join("") + "</tr>";
    }).join("");
    return '<div class="tw" tabindex="0" role="region" aria-label="' + esc(region || head[0].split("\n")[0]) + '"><table class="tbl sticky1 ' + k +
      '" aria-label="' + esc(label) + '"><thead><tr>' + h + "</tr></thead><tbody>" + b + "</tbody></table></div>";
  }
  function nm(n) { return D.cfg.names[n]; }
  function FEW() { return D.cfg.few || 10; }   // 不足几段画空心（oversold_page.FEW）
  function cond(n) {
    return n === 1 ? "任一类 ≥ " + D.cfg.l1min + " 个进 " + tp(R.tail) : n === 2 ? "三类各 ≥ 1 个进 " + tp(R.tail) : "≥ " + R.x + " 个进 " + tp(R.ext);
  }
  function rangeName(r) { if (r === "custom") return "自定义"; var b = rg.querySelector('button[data-r="' + r + '"]'); return b ? b.textContent : r; }

  // ---------------------------------------------------------------- 图
  function draw() {
    svg.querySelector(".ovs-bands").innerHTML = bands(G, cur.lv);
    svg.querySelector(".ovs-n1").setAttribute("d", bars(G, cur.ne));
    var p = price(G, D.close.WA);
    svg.querySelector(".ovs-px").setAttribute("points", p.pts);
    svg.querySelector(".ovs-ty").innerHTML = p.yt;
    svg.querySelector(".ovs-tx").innerHTML = xTicks(G, D.dates);
    var ov = svg.querySelector(".ovs-ov");
    if (ov && D.ov) ov.setAttribute("d", overlay(G, D.ov.v));
    var y = Y1(G, R.x).toFixed(1), t = svg.querySelector(".ovs-thr"), tt = svg.querySelector(".ovs-thr-t");
    t.setAttribute("y1", y); t.setAttribute("y2", y);
    tt.setAttribute("y", (Y1(G, R.x) - 4).toFixed(1)); tt.textContent = "x = " + R.x;
    // 下图画的是所选极端分位的个数：面板名和图例跟着改
    var pn = document.getElementById("ovs-pn2"), lg = document.getElementById("ovs-lg-ext");
    if (pn) pn.textContent = "进入 " + tp(R.ext) + " 分位的指标个数";
    if (lg) lg.textContent = tp(R.ext);
    // 图的文字说明（同 oversold_view.chart_aria），按所画的区间和门槛
    var n = [0, 0, 0, 0], lv = cur.lv[G.N - 1];
    for (var i = G.i0; i <= G.e; i++) { n[1] += cur.l1[i]; n[2] += cur.l2[i]; n[3] += cur.l3[i]; }
    svg.setAttribute("aria-label", D.dates[G.i0] + " 至 " + D.dates[G.e] + " 的中证全指（对数刻度）与超跌级别底色，下方是每天进入 " + tp(R.ext) +
      " 分位的指标个数。" + (D.ov ? "价格图上叠加" + D.ov.name + "（右侧刻度 0–100%）。" : "") +
      "满足一级 " + n[1] + " 天、二级 " + n[2] + " 天、三级 " + n[3] + " 天；今天" + (lv ? nm(lv) : "未到一级") + "。");
  }
  // 读数行里的叠加曲线（同 oversold_view._ov_read）：当天没有值时取之前最近一天的值并注明日期；OVJ[i] = 第 i 天及以前最近一个有值的下标
  var OVJ = null;
  function ovRead(i) {
    if (!D.ov) return [];
    if (!OVJ) { OVJ = []; var j = -1; for (var k = 0; k < D.ov.v.length; k++) { if (D.ov.v[k] != null) j = k; OVJ.push(j); } }
    var j2 = OVJ[i];
    if (j2 == null || j2 < 0) return [];
    return [[esc(D.ov.name), pct(D.ov.v[j2], 1) + (j2 === i ? "" : "<small>（截至 " + D.dates[j2] + "）</small>")]];
  }
  function readout(i) {
    var lv = cur.lv[i], kt = K[R.tail];
    var parts = D.cats.map(function (c, j) { return '<span class="nw">' + esc(D.catName[c]) + " " + kt[j][i] + "</span>"; }).join("、");
    // 日期和级别一行，其余一项一行（与 oversold_view._readout 同一写法）；读屏念时每项之间有一个逗号停顿
    var sep = '<span class="sr">，</span>', rows = [["中证全指", num(D.close.WA[i], 0)]].concat(ovRead(i), [["进入 " + tp(R.tail), parts], ["进入 " + tp(R.ext), cur.ne[i] + " 个"]]);
    return '<div class="rd-h"><b>' + D.dates[i] + "</b><b>" + esc(lv ? nm(lv) : "未到一级") + "</b>" + sep + '</div><dl class="rd-l">' +
      rows.map(function (r) { return "<div><dt>" + r[0] + "</dt> <dd>" + r[1] + sep + "</dd></div>"; }).join("") + "</dl>";
  }
  // 读数：图旁的那几行字和读屏念的滑块值（aria-valuetext）取同一份；i < 0 时收起竖线，读数停在最后一天。滑块的值从区间第一天算起
  function show(i) {
    var c = svg.querySelector(".ovs-cur"), j = i < 0 ? G.e : i;
    at = i;
    if (i < 0) c.setAttribute("visibility", "hidden");
    else { c.setAttribute("x1", f1(X(G, i))); c.setAttribute("x2", f1(X(G, i))); c.setAttribute("visibility", "visible"); }
    read.innerHTML = readout(j);
    fig.setAttribute("aria-valuenow", String(j - G.i0 + 1));
    fig.setAttribute("aria-valuetext", read.textContent);
  }
  // 指针位置换算成第几天：图的屏幕位置只在进入图、横滑、改窗口大小后重新量一次，移动时不再读布局
  var box = null;
  function idxAt(cx) {
    if (!box) { var r = svg.getBoundingClientRect(); box = { left: r.left, width: r.width, vw: svg.viewBox.baseVal.width }; }
    var x = (cx - box.left) / box.width * box.vw;
    return Math.max(G.i0, Math.min(G.e, G.i0 + Math.round((x - G.l) / (G.r - G.l) * (G.w - 1))));
  }
  // 窄屏上图要横滑：键盘移到的那一天滚进可见范围
  function keepIn(i) {
    if (fig.scrollWidth <= fig.clientWidth + 1) return;
    if (i === G.i0 || i === G.e) { fig.scrollLeft = i === G.e ? fig.scrollWidth : 0; return; }   // 到两头时连纵轴刻度一起露出来
    var s = svg.getBoundingClientRect(), f = fig.getBoundingClientRect(), px = s.left + X(G, i) / svg.viewBox.baseVal.width * s.width, pad = 24;
    if (px < f.left + pad) fig.scrollLeft -= f.left + pad - px;
    else if (px > f.right - pad) fig.scrollLeft += px - (f.right - pad);
  }

  // ---------------------------------------------------------------- 表
  // 三级取不同 x 在区间里的表现（同 oversold_view._x_table）：现行的极端分位，两个标的；不跟试算器的门槛走
  function xTable(s0, ea, BASE) {
    var h1 = D.cfg.horizons[0], h2 = D.cfg.horizons[D.cfg.horizons.length - 1], y = D.cfg.split.slice(0, 4);
    var ss = (D.cfg.xs || []).map(function (x) {
      var m = new Uint8Array(G.N);
      for (var i = 0; i < G.N; i++) m[i] = NE0[i] >= x ? 1 : 0;
      return [x, stats(D, P, m, s0, G.e)];
    });
    // 中证全指 60 日那一格左边一根：点 = 平均涨跌，竖线 = 平时，不足 few 段画空心（同 oversold_view._x_table）；现行、试算中选的 x 各标一下
    var ref = BASE["WA" + h2].mean, q = nice([ref].concat(ss.map(function (a) { return a[1].by["WA" + h2].mean; })).filter(function (v) { return v != null; }));
    var bar = function (d) { var t = ret(d), g = lolli(d.n ? d.mean * 100 : null, ref == null ? null : ref * 100, q[0], q[1], d.n < FEW()); var w = g + '<span class="ovs-xv">' + (Array.isArray(t) ? t[0] : t) + "</span>"; return Array.isArray(t) ? [w, t[1]] : w; };
    var rows = ss.map(function (a) {
      var x = a[0], s = a[1], b = s.by, now = x === D.cfg.x, sel = !now && x === R.x && +R.ext === D.cfg.ext;
      var r = [["≥ " + x + " 个" + (now ? '<span class="ovs-nowx"><svg class="ic" aria-hidden="true" focusable="false"><use href="#i-check"/></svg>现行</span>' : sel ? '<span class="ovs-selx">所选</span>' : ""), now ? "ovs-cur" : sel ? "ovs-sel" : ""],
        String(s.days), String(s.episodes), num(s.per_year, 1), ret(b["WA" + h1]), bar(b["WA" + h2]), ret(b["EW" + h2])];
      if (ea) r.push(split(b["WA" + h2].early), split(b["WA" + h2].late));
      return r;
    });
    var x0 = function (t) { return (t - q[0]) / (q[1] - q[0]) * 100; }, rb = ret(BASE["WA" + h2]);
    var axis = '<span class="ovs-lt ovs-xa" aria-hidden="true">' + [q[0], 0, q[1]].filter(function (t, i, l) { return l.indexOf(t) === i; }).filter(function (t) { return t === 0 || Math.abs(x0(t) - x0(0)) >= 15; }).map(function (t) { return '<em style="left:' + f1(x0(t)) + '%">' + pct(t / 100, 0, true) + "</em>"; }).join("") + '</span><span class="ovs-xv">';
    var base = [["平时", "base"], [String(G.w), "base"], ["—", "base"], ["—", "base"], ret(BASE["WA" + h1]), Array.isArray(rb) ? [axis + rb[0] + "</span>", rb[1]] : axis + rb + "</span>", ret(BASE["EW" + h2])];
    if (ea) base.push("", "");
    rows.push(base);
    var head = ["进入 " + tp(D.cfg.ext) + "\n分位的指标", "天数", "段数", "每年\n段数", "中证全指\n" + h1 + " 日", ["中证全指\n" + h2 + " 日", '<span class="ovs-xh" aria-hidden="true"><b>' + h2 + " 日平均</b>" + (ref == null ? "" : '<i style="left:' + f1(Math.min(Math.max(x0(ref * 100), 14), 86)) + '%">平时 ' + pct(ref, 1, true) + "</i>") + "</span>"], "等权全A\n" + h2 + " 日"];
    if (ea) head.push("中证全指 " + h2 + " 日\n" + y + " 年及以前", "中证全指 " + h2 + " 日\n" + (+y + 1) + " 年起");
    return table(head, rows, "ovs-xt", seq(1, ea ? 8 : 6), "三级取不同个数的历史表现");
  }
  function render() {
    var t = R.tgt, h1 = D.cfg.horizons[0], h2 = D.cfg.horizons[D.cfg.horizons.length - 1], y = D.cfg.split.slice(0, 4);
    var s0 = G.i0, ea = hasEarly(D, D.dates[s0]) && D.dates[G.e] > D.cfg.split, BASE = baseline(D, P, s0, G.e);   // 自定义时间段整段在分界前时不分前后两段
    var S = { 1: stats(D, P, cur.l1, s0, G.e), 2: stats(D, P, cur.l2, s0, G.e), 3: stats(D, P, cur.l3, s0, G.e) };
    var rows = [1, 2, 3].map(function (k) {
      var b = S[k].by;
      var r = [esc(nm(k)) + '<span class="ovs-d">' + esc(cond(k)) + "</span>", String(S[k].days), String(S[k].episodes), num(S[k].per_year, 1),
        ret(b[t + h1]), ret(b[t + h2]), one(b[t + h2].mae)];
      if (ea) r.push(split(b[t + h2].early), split(b[t + h2].late));
      return r;
    });
    var a2 = BASE[t + h2];
    var base = [['平时<span class="ovs-d">区间内所有交易日</span>', "base"], [String(G.w), "base"], ["—", "base"], ["—", "base"], ret(BASE[t + h1]), ret(a2), one(a2.mae)];
    if (ea) base.push(pct(a2.early.mean, 1, true), pct(a2.late.mean, 1, true));
    rows.push(base);
    var head = ["条件", "天数", "段数", "每年\n段数", "之后 " + h1 + " 日\n平均 · 上涨概率", "之后 " + h2 + " 日\n平均 · 上涨概率", h2 + " 日最大\n不利幅度"];
    if (ea) head.push(h2 + " 日 · " + y + " 年及以前\n段数 · 平均", h2 + " 日 · " + (+y + 1) + " 年起\n段数 · 平均");
    statsEl.innerHTML = table(head, rows, "ovs-st", seq(1, ea ? 8 : 6), "各级的历史表现");
    var pick = function (by) { var r = {}; r[h1] = by[t + h1]; r[h2] = by[t + h2]; return r; };
    perfEl.innerHTML = perf([1, 2, 3].map(function (k) { return [nm(k), cond(k), pick(S[k].by)]; }), pick(BASE), [h1, h2], FEW());
    epsEl.innerHTML = [3, 2].map(function (k) {
      var s = S[k], b1 = s.by[t + h1], b2 = s.by[t + h2], r = [];
      for (var i = s.eps.length - 1; i >= 0; i--) {
        var e = s.eps[i];
        r.push(['<span class="nw">' + e.start + "</span>", '<span class="nw">' + e.end + "</span>", String(e.days),
          b1.each[i] == null ? "未满期" : one(b1.each[i]), b2.each[i] == null ? "未满期" : one(b2.each[i]), b2.each_mae[i] == null ? "—" : one(b2.each_mae[i])]);
      }
      return '<div class="ovs-ep"><h4 class="ovs-h4">' + esc(nm(k)) + '的各段<span class="ovs-d">' + s.eps.length + " 段，新的在上</span></h4>" +
        table(["开始", "结束", "触发\n天数", "之后 " + h1 + " 日", "之后 " + h2 + " 日", h2 + " 日最大\n不利幅度"], r, "ovs-et", [2, 3, 4, 5], nm(k) + "的各段", nm(k) + "的各段") + "</div>";
    }).join("");
    xtab.innerHTML = xTable(s0, ea, BASE);
    var def = R.x === D.cfg.x && +R.ext === D.cfg.ext && +R.tail === D.cfg.tail, lv = cur.lv[G.N - 1], rn = esc(rangeName(R.r));
    // 两行短事实（12-09 精简，与 oversold_view.summary_line 同一写法，开头写区间）
    sum.innerHTML = "<span>" + rn + " · 按" + (def ? "现行门槛" : "所选门槛") + "（" + esc(cond(3)) + " · 一级、二级看 " + tp(R.tail) + " 分位）</span><span>三级 " + S[3].days + " 天 · " +
      S[3].episodes + " 段 · 每年约 " + num(S[3].per_year, 1) + " 段 · 今天为" + esc(lv ? nm(lv) : "未到一级") + "</span>" +
      (def ? "" : '<span class="ovs-sum-x">页面上方的级别和逐条条件仍按现行门槛</span>');
    // 区间的名字：图的标题旁（同 oversold_view.range_label）、x 对照表的小标题
    if (from) from.textContent = rangeName(R.r) + " · " + D.dates[s0] + (G.e < G.N - 1 ? " 至 " + D.dates[G.e] : " 起");   // 数字和单位之间用不断行空格，同生成器的 _UNIT
    Array.prototype.forEach.call(sec.querySelectorAll(".ovs-rl"), function (e) { e.textContent = rangeName(R.r); });
  }
  function update() {
    cur = levels(D, K, R);
    draw(); render(); show(at);
    if (MCH) { MCH.setWindow(G.i0, G.e); MCH.setOvs(cur.lv, cur.ne, R.x, tp(R.ext)); }
    if (cu0 && cu1) { cu0.value = D.dates[G.i0]; cu1.value = D.dates[G.e]; }   // 起止日期框始终写着当前区间
    Array.prototype.forEach.call(ctl.querySelectorAll("button[data-k]"), function (b) {
      var k = b.getAttribute("data-k"), v = b.getAttribute("data-v");
      b.setAttribute("aria-pressed", String(k === "x" ? +v === R.x : v === String(R[k])));
    });
    Array.prototype.forEach.call(ctl.querySelectorAll("button[data-preset]"), function (b) {
      var p = D.cfg.presets[+b.getAttribute("data-preset")];
      b.setAttribute("aria-pressed", String(p.level3_min === R.x && String(p.extreme_tail) === R.ext && String(p.tail) === R.tail));
    });
    Array.prototype.forEach.call(rg.querySelectorAll("button[data-r]"), function (b) { b.setAttribute("aria-pressed", String(b.getAttribute("data-r") === R.r)); });
  }
  function setRange(r, s, e) {
    R.r = r;
    G.i0 = r === "custom" ? s : winStart(D, r); G.e = r === "custom" ? e : G.N - 1; G.w = G.e - G.i0 + 1;
    if (at > G.e) at = -1;
    if (at >= 0 && at < G.i0) at = -1;   // 选中的那天不在新区间里：读数回到最后一天
    fig.setAttribute("aria-valuemax", String(G.w));
    box = null;
  }

  function init() {
    K = decode(D); P = allPaths(D);
    if (D.dates.length !== G.N) return;   // 数据和页面不是同一次生成的：停在静态内容
    R = { x: D.cfg.x, ext: String(D.cfg.ext), tail: String(D.cfg.tail), tgt: "WA", r: rg.getAttribute("data-def") || "all" };
    if (winStart(D, R.r) !== G.i0) return;   // 脚本算出的默认区间和静态内容画的不是同一段：停在静态内容
    NE0 = levels(D, K, { tail: R.tail, ext: R.ext, x: 0 }).ne;   // x 对照表用现行的极端分位
    ctl.hidden = false;
    rg.hidden = false;
    sec.querySelector(".doc.ovs").classList.add("ovs-on");
    ctl.addEventListener("click", function (e) {
      var b = e.target.closest && e.target.closest("button");
      if (!b) return;
      if (b.hasAttribute("data-preset")) {
        var p = D.cfg.presets[+b.getAttribute("data-preset")];
        R.x = p.level3_min; R.ext = String(p.extreme_tail); R.tail = String(p.tail);
      } else {
        var k = b.getAttribute("data-k"), v = b.getAttribute("data-v");
        R[k] = k === "x" ? +v : v;
      }
      update();
    });
    rg.addEventListener("click", function (e) {
      var b = e.target.closest && e.target.closest("button[data-r]");
      if (!b) return;
      setRange(b.getAttribute("data-r"));
      update();
    });
    // 自定义时间段（用户 12-10）：起止日期框改了就换成这一段。休市日落到最近的交易日（起取之后、止取之前），少于 21 个交易日时放宽到 21 个（同主图的最小区间）
    function custom() {
      var a = cu0.value, z = cu1.value, d = D.dates, n = G.N;
      if (!/^\d{4}-\d\d-\d\d$/.test(a) || !/^\d{4}-\d\d-\d\d$/.test(z)) return;
      if (a > z) { var t = a; a = z; z = t; }
      var s = 0, e = n - 1;
      while (s < n - 1 && d[s] < a) s++;
      while (e > 0 && d[e] > z) e--;
      if (e - s < 20) { e = Math.min(n - 1, s + 20); s = Math.max(0, e - 20); }
      setRange("custom", s, e);
      update();
    }
    if (cu0 && cu1) [cu0, cu1].forEach(function (x) { x.addEventListener("change", custom); });
    // 开脚本后图才是可操作的滑块（同历史时间线）：读屏随方向键念出当天的读数；不开脚本时它是一张带文字说明的图
    fig.setAttribute("role", "slider");
    fig.setAttribute("aria-label", "超跌级别走势：选中的交易日");
    fig.setAttribute("aria-valuemin", "1");
    fig.setAttribute("aria-valuemax", String(G.w));
    fig.setAttribute("aria-describedby", "ovs-svg ovs-help");
    // 指针移动按帧合并：一帧最多重画一次读数
    var raf = 0, lastX = 0;
    svg.addEventListener("pointerenter", function () { box = null; });
    svg.addEventListener("pointermove", function (e) {
      lastX = e.clientX;
      if (raf) return;
      raf = requestAnimationFrame(function () { raf = 0; show(idxAt(lastX)); });
    });
    svg.addEventListener("pointerdown", function (e) { box = null; show(idxAt(e.clientX)); });   // 轻点：显示点到的那天
    svg.addEventListener("pointerleave", function () {
      if (raf) { cancelAnimationFrame(raf); raf = 0; }
      if (document.activeElement !== fig) show(-1);
    });
    fig.addEventListener("scroll", function () { box = null; }, { passive: true });
    window.addEventListener("resize", function () { box = null; }, { passive: true });
    fig.addEventListener("keydown", function (e) {
      var s = e.shiftKey ? 20 : 1, i = at < 0 ? G.e : at, k = e.key;
      var j = k === "ArrowLeft" || k === "ArrowDown" ? i - s : k === "ArrowRight" || k === "ArrowUp" ? i + s :
        k === "PageDown" ? i - 20 : k === "PageUp" ? i + 20 : k === "Home" ? G.i0 : k === "End" ? G.e : null;
      if (j === null) return;
      e.preventDefault();
      j = Math.max(G.i0, Math.min(G.e, j));
      show(j); keepIn(j);
    });
    fig.addEventListener("blur", function () { show(-1); });
    update();
    charts();
  }
  // 主图（12-10 用户要求，与 01、02 同一个可勾选的交互图，docs/charts.js）：图表库加载成功后换下上面这张 SVG；
  // 区间按钮、试算器的门槛照样管它（update 里 setWindow / setOvs），读数行仍是这一页的写法（readout）。图表库加载失败、?static=1、强制颜色时留在 SVG
  function charts() {
    var U = window.__MSU, doc = sec.querySelector(".doc.ovs");
    if (MCH || !U || !U.withCharts) return;
    U.withCharts(function (C) {
      if (MCH || !C.ovs || !sec.classList.contains("is-active")) return;
      doc.classList.add("ovs-mc-on");
      MCH = C.ovs({ date: D.dates, wa: D.close.WA, ew: D.close.EW, erp: D.ov ? D.ov.v : null, erpName: D.ov ? D.ov.name : null,
        lv: cur.lv, ne: cur.ne, nmax: D.nmem, x: R.x, ext: tp(R.ext), i0: G.i0, e: G.e, desc: "ovs-read ovs-help", names: D.cfg.names,
        onDay: function (i) { read.innerHTML = readout(i); return read.textContent; } });
      if (!MCH) doc.classList.remove("ovs-mc-on");
    });
  }
  function load() {
    state = 1;
    var s = document.createElement("script");
    s.src = me.getAttribute("data-d");
    s.onload = function () { D = window.MS_OVS; state = D ? 2 : -1; if (D) init(); };
    s.onerror = function () { state = -1; };
    document.head.appendChild(s);
  }
  // 窄屏上全部指标的清单先收起（不开脚本时是展开的）
  var all = document.getElementById("ovs-all");
  if (all && window.matchMedia && matchMedia("(max-width: 700px)").matches) all.open = false;
  function maybe() {
    if (!sec.classList.contains("is-active")) return;
    if (!state) load();
    else if (state === 2 && !MCH) charts();   // 图表库在离开这一页之后才加载好：回到这一页时补上主图
    else if (MCH && (MCH.stale || MCH.chart.getWidth() !== document.getElementById("ovs-mc").clientWidth)) { MCH.stale = false; MCH.build(); }   // 不在这一页时改过窗口大小，或换过亮色 / 黑夜
  }
  new MutationObserver(maybe).observe(sec, { attributes: true, attributeFilter: ["class"] });
  maybe();
})();
