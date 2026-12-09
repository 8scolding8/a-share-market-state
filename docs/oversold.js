/* 07 超跌分级：图上逐日读数、试算器（按所选门槛重算各级的天数、段数、之后的涨跌和图上的底色）。
   进到本页时才加载 oversold-data.js；没有脚本、?static=1 或加载失败时，页面停在生成器写好的静态内容（现行门槛）。
   计算与 mstate/lib/oversold.py 一一对应，图的几何与 mstate/site/oversold_view.py 相同；在 node 里 require 时只导出计算函数（对账用）。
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
  function years(D) { return (Date.parse(D.dates[D.dates.length - 1]) - Date.parse(D.dates[0])) / 864e5 / 365.25; }
  function stats(D, P, mask) {
    var eps = episodes(mask, D.cfg.gap), st = eps.map(function (e) { return e[0]; });
    var early = st.map(function (i) { return D.dates[i] <= D.cfg.split; });
    var y = years(D), days = 0;
    for (var i = 0; i < mask.length; i++) days += mask[i] ? 1 : 0;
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
  function baseline(D, P) {
    var out = {};
    Object.keys(P).forEach(function (k) {
      var f = Array.prototype.slice.call(P[k].fwd), m = Array.prototype.slice.call(P[k].mae);
      var e = f.map(function (_, i) { return D.dates[i] <= D.cfg.split; });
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
  var M = { decode: decode, paths: paths, levels: levels, episodes: episodes, stats: stats, baseline: baseline, allPaths: allPaths };
  if (typeof module === "object" && module.exports) { module.exports = M; return; }

  // ---------------------------------------------------------------- 页面
  var me = document.currentScript;
  var sec = document.getElementById("oversold");
  if (!sec || !me || /[?&]static=1(&|$)/.test(location.search)) return;
  var svg = document.getElementById("ovs-svg"), fig = document.getElementById("ovs-fig"), read = document.getElementById("ovs-read");
  var ctl = document.getElementById("ovs-ctl"), sum = document.getElementById("ovs-sum");
  var statsEl = document.getElementById("ovs-stats"), epsEl = document.getElementById("ovs-eps");
  if (!svg || !ctl) return;
  var D, K, P, BASE, cur = null, R = null, at = -1, state = 0;
  var G = { l: +svg.getAttribute("data-l"), r: +svg.getAttribute("data-r"), bt: +svg.getAttribute("data-bt"), nt: +svg.getAttribute("data-nt"),
    nb: +svg.getAttribute("data-nb"), nmax: +svg.getAttribute("data-nmax"), n: +svg.getAttribute("data-n") };

  function esc(s) { return String(s).replace(/[&<>"]/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]; }); }
  function pct(x, d, sign) {   // 同 fmt.pct：U+2212 负号，四舍五入为 0 的不带正负号
    if (x == null || isNaN(x)) return "—";
    if (Math.abs(x * 100) < 0.5 * Math.pow(10, -d)) { x = 0; sign = false; }
    var s = (x * 100).toFixed(d);
    return ((sign && x > 0 ? "+" : "") + s).replace("-", "−") + "%";
  }
  function num(x, d) {
    if (x == null || isNaN(x)) return "—";
    if (Math.abs(x) < 0.5 * Math.pow(10, -d)) x = 0;
    return x.toFixed(d).replace("-", "−");
  }
  function cls(x) { return x == null || isNaN(x) ? "" : x > 5e-4 ? "up" : x < -5e-4 ? "dn" : ""; }
  function tp(k) { return (parseFloat(k) * 100).toFixed(0) + "%"; }
  function ret(a) {
    if (!a || !a.n) return "—";
    return [pct(a.mean, 1, true) + '<span class="ovs-w"> · ' + pct(a.win, 0) + "</span>", cls(a.mean)];
  }
  function one(v) { return v == null || isNaN(v) ? "—" : [pct(v, 1, true), cls(v)]; }
  function split(a) { return !a || !a.n ? "—" : a.n + " 段 · " + pct(a.mean, 1, true); }
  function table(head, rows, k, numCols, label, region) {   // 同 fmt.table 的结构；region：滚动区的名称（默认取首列列名）
    var h = head.map(function (c, i) {
      var p = c.split("\n");
      return '<th scope="col"' + (numCols.indexOf(i) >= 0 ? ' class="num"' : "") + ">" + esc(p[0]) + (p[1] ? '<span class="th-s">' + esc(p[1]) + "</span>" : "") + "</th>";
    }).join("");
    var b = rows.map(function (r) {
      return "<tr>" + r.map(function (c, i) {
        var t = Array.isArray(c) ? c[0] : c, x = Array.isArray(c) ? c[1] : "";
        var cl = [numCols.indexOf(i) >= 0 ? "num" : "", x, t === "—" ? "nil" : ""].filter(Boolean).join(" ");
        var tag = i ? "td" : 'th scope="row"';
        return "<" + tag + (cl ? ' class="' + cl + '"' : "") + ">" + t + "</" + tag.split(" ")[0] + ">";
      }).join("") + "</tr>";
    }).join("");
    var fit = k.split(" ").indexOf("narrow") >= 0 ? " fit" : "";
    return '<div class="tw' + fit + '" tabindex="0" role="region" aria-label="' + esc(region || head[0].split("\n")[0]) + '"><table class="tbl sticky1 ' + k +
      '" aria-label="' + esc(label) + '"><thead><tr>' + h + "</tr></thead><tbody>" + b + "</tbody></table></div>";
  }
  function nm(n) { return D.cfg.names[n]; }
  function cond(n) {
    return n === 1 ? "任一类 ≥ " + D.cfg.l1min + " 个进 " + tp(R.tail) : n === 2 ? "三类各 ≥ 1 个进 " + tp(R.tail) : "≥ " + R.x + " 个进 " + tp(R.ext);
  }

  // ---------------------------------------------------------------- 图
  function X(i) { return G.l + (G.n > 1 ? i / (G.n - 1) : 0) * (G.r - G.l); }
  function Y1(v) { return G.nb - Math.min(v, G.nmax) / G.nmax * (G.nb - G.nt); }
  function bands(lv) {   // 同 oversold_view.bands
    var dx = (G.r - G.l) / Math.max(G.n - 1, 1), out = [], i = 0;
    while (i < G.n) {
      var v = lv[i];
      if (!v) { i++; continue; }
      var j = i;
      while (j + 1 < G.n && lv[j + 1] === v) j++;
      var x0 = X(i) - dx / 2, x1 = X(j) + dx / 2;
      out.push('<rect class="ovs-b' + v + '" x="' + x0.toFixed(1) + '" y="' + G.bt + '" width="' + Math.max(x1 - x0, 1).toFixed(1) + '" height="' + (G.nb - G.bt) + '"/>');
      i = j + 1;
    }
    return out.join("");
  }
  function bars(ne) {
    var d = "";
    for (var i = 0; i < ne.length; i++) if (ne[i] > 0) d += "M" + X(i).toFixed(1) + " " + G.nb + "V" + Y1(ne[i]).toFixed(1);
    return d;
  }
  function draw() {
    svg.querySelector(".ovs-bands").innerHTML = bands(cur.lv);
    svg.querySelector(".ovs-n1").setAttribute("d", bars(cur.ne));
    var y = Y1(R.x).toFixed(1), t = svg.querySelector(".ovs-thr"), tt = svg.querySelector(".ovs-thr-t");
    t.setAttribute("y1", y); t.setAttribute("y2", y);
    tt.setAttribute("y", (Y1(R.x) - 4).toFixed(1)); tt.textContent = "x = " + R.x;
    // 下图画的是所选极端分位的个数：面板名和图例跟着改
    var pn = document.getElementById("ovs-pn2"), lg = document.getElementById("ovs-lg-ext");
    if (pn) pn.textContent = "进入 " + tp(R.ext) + " 分位的指标个数";
    if (lg) lg.textContent = tp(R.ext);
  }
  function readout(i) {
    var lv = cur.lv[i], kt = K[R.tail];
    var parts = D.cats.map(function (c, j) { return D.catName[c] + " " + kt[j][i]; }).join("、");
    // 两行短事实（12-09 精简，与 oversold_view._readout 同一写法）；读屏念时两行之间有一个逗号停顿
    return "<span><b>" + D.dates[i] + "</b> · 中证全指 " + num(D.close.WA[i], 0) + " · " + esc(lv ? nm(lv) : "未到一级") +
      '</span><span><span class="sr">，</span>进入 ' + tp(R.tail) + "：" + parts + " · 进入 " + tp(R.ext) + "：" + cur.ne[i] + " 个</span>";
  }
  // 读数：图下的那行字和读屏念的滑块值（aria-valuetext）取同一份；i < 0 时收起竖线，读数停在最后一天
  function show(i) {
    var c = svg.querySelector(".ovs-cur"), j = i < 0 ? G.n - 1 : i;
    at = i;
    if (i < 0) c.setAttribute("visibility", "hidden");
    else { c.setAttribute("x1", X(i).toFixed(1)); c.setAttribute("x2", X(i).toFixed(1)); c.setAttribute("visibility", "visible"); }
    read.innerHTML = readout(j);
    fig.setAttribute("aria-valuenow", String(j + 1));
    fig.setAttribute("aria-valuetext", read.textContent);
  }
  // 指针位置换算成第几天：图的屏幕位置只在进入图、横滑、改窗口大小后重新量一次，移动时不再读布局
  var box = null;
  function idxAt(cx) {
    if (!box) { var r = svg.getBoundingClientRect(); box = { left: r.left, width: r.width, vw: svg.viewBox.baseVal.width }; }
    var x = (cx - box.left) / box.width * box.vw;
    return Math.max(0, Math.min(G.n - 1, Math.round((x - G.l) / (G.r - G.l) * (G.n - 1))));
  }
  // 窄屏上图要横滑：键盘移到的那一天滚进可见范围
  function keepIn(i) {
    if (fig.scrollWidth <= fig.clientWidth + 1) return;
    if (i === 0 || i === G.n - 1) { fig.scrollLeft = i ? fig.scrollWidth : 0; return; }   // 到两头时连纵轴刻度一起露出来
    var s = svg.getBoundingClientRect(), f = fig.getBoundingClientRect(), px = s.left + X(i) / svg.viewBox.baseVal.width * s.width, pad = 24;
    if (px < f.left + pad) fig.scrollLeft -= f.left + pad - px;
    else if (px > f.right - pad) fig.scrollLeft += px - (f.right - pad);
  }

  // ---------------------------------------------------------------- 表
  function render() {
    var t = R.tgt, h1 = D.cfg.horizons[0], h2 = D.cfg.horizons[D.cfg.horizons.length - 1], y = D.cfg.split.slice(0, 4);
    var S = { 1: stats(D, P, cur.l1), 2: stats(D, P, cur.l2), 3: stats(D, P, cur.l3) };
    var rows = [1, 2, 3].map(function (k) {
      var b = S[k].by;
      return [esc(nm(k)) + '<span class="ovs-d">' + esc(cond(k)) + "</span>", String(S[k].days), String(S[k].episodes), num(S[k].per_year, 1),
        ret(b[t + h1]), ret(b[t + h2]), one(b[t + h2].mae), split(b[t + h2].early), split(b[t + h2].late)];
    });
    var a2 = BASE[t + h2];
    rows.push([['平时<span class="ovs-d">所有交易日</span>', "base"], [String(D.dates.length), "base"], ["—", "base"], ["—", "base"],
      ret(BASE[t + h1]), ret(a2), one(a2.mae), pct(a2.early.mean, 1, true), pct(a2.late.mean, 1, true)]);
    var head = ["条件", "天数", "段数", "每年\n段数", "之后 " + h1 + " 日\n平均 · 上涨概率", "之后 " + h2 + " 日\n平均 · 上涨概率", h2 + " 日最大\n不利幅度",
      h2 + " 日 · " + y + " 年及以前\n段数 · 平均", h2 + " 日 · " + (+y + 1) + " 年起\n段数 · 平均"];
    statsEl.innerHTML = table(head, rows, "ovs-st", [1, 2, 3, 4, 5, 6, 7, 8], "各级的历史表现");
    epsEl.innerHTML = [3, 2].map(function (k) {
      var s = S[k], b1 = s.by[t + h1], b2 = s.by[t + h2], r = [];
      for (var i = s.eps.length - 1; i >= 0; i--) {
        var e = s.eps[i];
        r.push(['<span class="nw">' + e.start + "</span>", '<span class="nw">' + e.end + "</span>", String(e.days),
          b1.each[i] == null ? "未满期" : one(b1.each[i]), b2.each[i] == null ? "未满期" : one(b2.each[i]), b2.each_mae[i] == null ? "—" : one(b2.each_mae[i])]);
      }
      return '<div class="ovs-ep"><h4 class="ovs-h4">' + esc(nm(k)) + '的各段<span class="ovs-d">' + s.eps.length + " 段，新的在上</span></h4>" +
        table(["开始", "结束", "触发\n天数", "之后 " + h1 + " 日", "之后 " + h2 + " 日", h2 + " 日最大\n不利幅度"], r, "narrow ovs-et", [2, 3, 4, 5], nm(k) + "的各段", nm(k) + "的各段") + "</div>";
    }).join("");
    var def = R.x === D.cfg.x && +R.ext === D.cfg.ext && +R.tail === D.cfg.tail, lv = cur.lv[G.n - 1];
    // 两行短事实（12-09 精简，与 oversold_view.summary_line 同一写法，数字不变）
    sum.innerHTML = "<span>按" + (def ? "现行门槛" : "所选门槛") + "（" + esc(cond(3)) + " · 一级、二级看 " + tp(R.tail) + " 分位）</span><span>三级 " + S[3].days + " 天 · " +
      S[3].episodes + " 段 · 每年约 " + num(S[3].per_year, 1) + " 段 · 今天为" + esc(lv ? nm(lv) : "未到一级") + "</span>" +
      (def ? "" : '<span class="ovs-sum-x">页面上方「今天」「逐条条件」仍按现行门槛</span>');
  }
  function update() {
    cur = levels(D, K, R);
    draw(); render(); show(at);
    Array.prototype.forEach.call(ctl.querySelectorAll("button[data-k]"), function (b) {
      var k = b.getAttribute("data-k"), v = b.getAttribute("data-v");
      b.setAttribute("aria-pressed", String(k === "x" ? +v === R.x : v === String(R[k])));
    });
    Array.prototype.forEach.call(ctl.querySelectorAll("button[data-preset]"), function (b) {
      var p = D.cfg.presets[+b.getAttribute("data-preset")];
      b.setAttribute("aria-pressed", String(p.level3_min === R.x && String(p.extreme_tail) === R.ext && String(p.tail) === R.tail));
    });
  }

  function init() {
    K = decode(D); P = allPaths(D); BASE = baseline(D, P);
    if (D.dates.length !== G.n) return;   // 数据和页面不是同一次生成的：停在静态内容
    R = { x: D.cfg.x, ext: String(D.cfg.ext), tail: String(D.cfg.tail), tgt: "WA" };
    ctl.hidden = false;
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
    // 开脚本后图才是可操作的滑块（同 03 页的时间线）：读屏随方向键念出当天的读数；不开脚本时它是一张带文字说明的图
    fig.setAttribute("role", "slider");
    fig.setAttribute("aria-label", "超跌级别走势：选中的交易日");
    fig.setAttribute("aria-valuemin", "1");
    fig.setAttribute("aria-valuemax", String(G.n));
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
      var s = e.shiftKey ? 20 : 1, i = at < 0 ? G.n - 1 : at, k = e.key;
      var j = k === "ArrowLeft" || k === "ArrowDown" ? i - s : k === "ArrowRight" || k === "ArrowUp" ? i + s :
        k === "PageDown" ? i - 20 : k === "PageUp" ? i + 20 : k === "Home" ? 0 : k === "End" ? G.n - 1 : null;
      if (j === null) return;
      e.preventDefault();
      j = Math.max(0, Math.min(G.n - 1, j));
      show(j); keepIn(j);
    });
    fig.addEventListener("blur", function () { show(-1); });
    update();
  }
  function load() {
    state = 1;
    var s = document.createElement("script");
    s.src = me.getAttribute("data-d");
    s.onload = function () { D = window.MS_OVS; state = D ? 2 : -1; if (D) init(); };
    s.onerror = function () { state = -1; };
    document.head.appendChild(s);
  }
  function maybe() { if (!state && sec.classList.contains("is-active")) load(); }
  new MutationObserver(maybe).observe(sec, { attributes: true, attributeFilter: ["class"] });
  maybe();
})();
