/* 三级指标页：搜索、筛选、排序、持有期和标的切换，总图和清单的键盘操作，在行下面就地展开的详情。
   清单由生成器写进 HTML，没有这段脚本时照样能读（每行的公式可展开）。ES2017，无依赖。
   数据：lib-index.js（切换用的短事实，进到本页时加载）、lib/_base.js 和 lib/<二级>.js（展开一行时加载）。
   图：详情里的三张图用已内置的 ECharts（与历史时间线同一份，按需加载）；?static=1、强制颜色模式或加载失败时画简单的 SVG，表格始终直接显示。
   颜色、字体全部读 style.css 的令牌，不写色值。 */
(function () {
  "use strict";
  var view = document.getElementById("lib");
  if (!view) return;
  var me = document.currentScript;
  var appJs = document.querySelector("script[data-ec]");
  var doc = document.documentElement;
  var D = window.MSLibD = window.MSLibD || {};
  var IDX = null, BASE = null;
  function all(sel, root) { return [].slice.call((root || view).querySelectorAll(sel)); }
  function by(list, attr) { var o = Object.create(null); list.forEach(function (x) { o[x.getAttribute(attr)] = x; }); return o; }
  var cards = all(".lc");                    // 生成器排好的顺序：离两端近的在前
  var byCode = by(cards, "data-code");
  var dots = all(".pm-b .pm-s"), dotBy = by(dots, "data-code"), nameBy = by(all(".pm-nm"), "data-for");
  var bands = all(".lb-bd"), bandBy = by(bands, "data-b"), secs = all(".lb-g"), secBy = by(secs, "data-g"), l1Blocks = all(".lb-l1");
  var reduce = !!(window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches);
  var noEc = /[?&]static=1(&|$)/.test(location.search) || !!(window.matchMedia && window.matchMedia("(forced-colors: active)").matches) || !appJs;

  // ---------------------------------------------------------------- 小工具
  function $(id) { return document.getElementById(id); }
  function el(tag, cls, text) { var e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; }
  function minus(s) { return s.replace(/-/g, "−"); }
  // 同 Python 的 f"{v:.df}" 和 round()：恰好在一半上时取偶。toFixed、Math.round 取大的，52.5 会写成 53，清单上生成器写的是 52（与 oversold.js 的 fix 同一写法）
  function fix(v, d) {
    var a = Math.abs(v), p = Math.pow(10, d), q;
    if (a * Math.pow(2, d + 1) % 2 !== 1) return v.toFixed(d);
    q = Math.floor(a * p);
    return (v < 0 ? "-" : "") + ((q + q % 2) / p).toFixed(d);
  }
  function rint(x) { return +fix(x, 0); }
  function fpct(x, d, sign) {
    if (x == null || isNaN(x)) return "—";
    if (Math.abs(x * 100) < 0.5 * Math.pow(10, -d)) { x = 0; sign = false; }
    var s = fix(x * 100, d) + "%";
    return minus(sign && x > 0 ? "+" + s : s);
  }
  function fnum(x, d, sign) {
    if (x == null || isNaN(x)) return "—";
    if (Math.abs(x) < 0.5 * Math.pow(10, -d)) { x = 0; sign = false; }
    var s = fix(x, d);
    return minus(sign && x > 0 ? "+" + s : s);
  }
  function labKeys(labels) { return labels && labels.length === 2 ? [0, 1] : labels && labels.length === 3 ? [-1, 0, 1] : null; }
  // 与 lib_payload.fmt_value 同一套写法
  function fmtV(unit, x, labels) {
    if (x == null || isNaN(x)) return "—";
    if (unit === "label") { var ks = labKeys(labels), i = ks ? ks.indexOf(rint(x)) : -1; return i >= 0 ? labels[i] : fnum(x, 0); }
    if (unit === "frac6") return rint(x * 6) + "/6";
    if (unit === "frac8") return rint(x * 8) + "/8";
    if (unit === "share" || unit === "vol") return fpct(x, 1);
    if (unit === "ret") return fpct(x, 2, true);
    if (unit === "ey") return fpct(x, 2);       // 净利润 ÷ 总市值（微盘PE 的图）
    if (unit === "pctnum") return fnum(x, 2, true) + "%";
    if (unit === "corr" || unit === "mult") return fnum(x, 2);
    if (unit === "yuan") return fnum(x / 1e8, 1, x < 0) + " 亿元";
    if (unit === "yi") return fnum(x, 1, x < 0) + " 亿";
    if (unit === "count") return String(rint(x));
    if (unit === "z") return fnum(x, 2, true);
    return fnum(x, 2);
  }
  function loadJs(src, ok, fail) {
    var s = document.createElement("script");
    s.src = src; s.onload = ok; s.onerror = fail;
    document.head.appendChild(s);
  }
  var live = document.querySelector('p.sr[role="status"]'), sayT = 0;
  function say(t) {
    if (!live) return;
    clearTimeout(sayT); live.textContent = "";
    sayT = setTimeout(function () { live.textContent = t; }, 80);
  }
  function icon(name) { return '<svg class="ic" aria-hidden="true" focusable="false"><use href="#i-' + name + '"/></svg>'; }
  function esc(s) { return String(s == null ? "" : s).replace(/[&<>"]/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]; }); }
  function nameOf(code) { var c = byCode[code], n = c && c.querySelector(".lc-n"); return n ? n.textContent : ""; }
  function active() { return view.classList.contains("is-active"); }
  // 导览、提示、「更多」菜单开着时，Esc 先关它们，不连详情一起关（12-09 复核 B）
  function overlayOpen() {
    if (document.querySelector("dialog[open]")) return true;
    try { return !!document.querySelector(":popover-open"); } catch (e) { return false; }
  }

  // ---------------------------------------------------------------- 数据加载（一个文件只加载一次；失败可重试）
  var pend = Object.create(null);
  function need(key, src, test, cb, fail) {
    if (test()) { cb(); return; }
    if (pend[key]) { pend[key].push([cb, fail]); return; }
    pend[key] = [[cb, fail]];
    loadJs(src, function () {
      var q = pend[key]; delete pend[key];
      q.forEach(function (f) { if (test()) f[0](); else if (f[1]) f[1](); });
    }, function () {
      var q = pend[key]; delete pend[key];
      q.forEach(function (f) { if (f[1]) f[1](); });
    });
  }
  // 切换用的数据（lib-index.js）加载失败时走 fail（12-09 L5）
  function withIdx(cb, fail) {
    need("idx", me.getAttribute("data-idx"), function () { IDX = window.MSLibIdx || null; return !!IDX; }, cb, fail);
  }
  function withGroup(g, cb, fail) {
    withIdx(function () {
      var v = IDX.files[g] || "0", dir = me.getAttribute("data-dir") || "lib/";
      need("g:" + g, dir + encodeURIComponent(g) + ".js?v=" + v, function () { return !!D[g]; }, cb, fail);
    }, fail);
  }
  function withBase(cb, fail) {
    withIdx(function () {
      var dir = me.getAttribute("data-dir") || "lib/";
      need("base", dir + "_base.js?v=" + (IDX.files._base || "0"), function () { BASE = window.MSLibBase || null; return !!BASE; }, cb, fail);
    }, fail);
  }
  var IDX_FAIL = "指标数据没有加载成功";

  // ---------------------------------------------------------------- 状态与地址栏（刷新、分享后还原）
  var DEF = { q: "", h: "20", t: "WA", dim: "", l1: "", star: "0", only: "", sort: "x" }, S = Object.assign({}, DEF);
  var KEYS = { q: "lq", h: "lh", t: "lt", dim: "ld", l1: "l1", star: "ls", only: "lo", sort: "lv" };
  var drawn = { h: DEF.h, t: DEF.t };   // 清单上现在画的是哪个持有期、标的（生成器按默认画）；加载失败时按钮退回这里（12-09 复核 B）
  var OK = { h: { 5: 1, 20: 1, 60: 1 }, t: { WA: 1, EW: 1 }, dim: { "": 1, "市场状态": 1, "超跌反弹": 1 }, star: { 0: 1, 1: 1, 2: 1, 3: 1 },
    only: { "": 1, hot: 1, sub: 1, pending: 1 }, sort: { x: 1, g: 1 } };
  (function readUrl() {
    var u;
    try { u = new URLSearchParams(location.search); } catch (e) { return; }
    Object.keys(KEYS).forEach(function (k) {
      var v = u.get(KEYS[k]);
      if (v == null) return;
      if (k === "only" && v === "strong") { S.star = "2"; return; }   // 旧链接里的「证据 ≥ 2 星」：与证据筛选合成一个
      if (OK[k] && !OK[k][v]) return;   // 不合法的参数按默认显示
      S[k] = v.slice(0, 40);
    });
    if (S.l1) S.dim = "";
  })();
  function writeUrl() {
    if (!history.replaceState) return;
    var u;
    try { u = new URL(location.href); } catch (e) { return; }
    Object.keys(KEYS).forEach(function (k) {
      if (S[k] && S[k] !== DEF[k]) u.searchParams.set(KEYS[k], S[k]); else u.searchParams.delete(KEYS[k]);
    });
    history.replaceState(history.state, "", u.pathname + u.search + u.hash);
  }
  function key() { return S.t + "_" + S.h; }
  function filtering() { return !!(S.q || S.dim || S.l1 || S.star !== "0" || S.only); }

  // ---------------------------------------------------------------- 清单上的数：持有期、标的切换时原位更新，位置不动
  function factText(f) {
    if (!f || f[0] == null || f[1] == null) return "—";
    return S.h + "日后涨 " + f[1] + "% · 平时 " + f[2] + "% · " + f[3] + " 次";
  }
  // 与 lib_page.fact_html 同一套写法：小尺的中线是平时，左右各 25 个百分点
  function paintFact(box, f) {
    var t = factText(f), none = t === "—", few = !none && (f[3] || 0) < IDX.min_ep;
    box.className = "lc-f" + (none ? " lc-f0" : few ? " few" : "");
    if (none) { box.removeAttribute("title"); box.textContent = t; return; }
    var x = 50 + Math.max(-25, Math.min(25, f[1] - f[2])) / 25 * 46;
    box.title = t;
    box.innerHTML = '<span class="sr">' + t + '</span><i class="lc-lo" aria-hidden="true" style="--x:' + x.toFixed(1) + "%;--a:" + Math.min(50, x).toFixed(1) + "%;--w:" + Math.abs(x - 50).toFixed(1)
      + '%"></i><span aria-hidden="true"><b>' + f[1] + "</b><em>" + f[2] + "</em><u>" + f[3] + " 次</u></span>";
  }
  function paintTag(tags, attr, text, on) {
    var t = tags.querySelector("[" + attr + "]");
    if (on && !t) { t = el("span", "lb-t lb-tq", text); t.setAttribute(attr, ""); tags.appendChild(t); }
    if (!on && t) t.remove();
  }
  function paintCard(code) {
    var c = byCode[code], r = IDX.rows[code];
    if (!c || !r || !r.f) return;
    var f = r.f[key()], hot = f ? f[5] : 0;
    c.classList.toggle("is-hot", hot === 2);
    var box = c.querySelector("[data-fact]"), pp = c.querySelector(".pips"), tags = c.querySelector(".lc-tags");
    if (box && !r.no_eval) paintFact(box, f);
    if (pp && f && !r.no_eval) {
      var n = f[4] || 0;
      pp.setAttribute("aria-label", "证据 " + n + " 星（共 3 星）");
      pp.title = "证据 " + n + " 星（共 3 星）· 依据见详情";
      [].forEach.call(pp.children, function (i, j) { i.classList.toggle("on", j < n); });
    }
    paintTag(tags, "data-dirq", "方向存疑", !!f && f[6] === "相反·存疑");
    paintTag(tags, "data-few", "样本少", !!f && f[1] != null && (f[3] || 0) < IDX.min_ep);
    [dotBy[code], nameBy[code]].forEach(function (x) { if (x) { x.classList.toggle("pm-hot", hot === 2); x.classList.toggle("pm-thin", hot === 1); } });
  }
  function paintKpis() {
    var k = IDX.counts[key()];
    if (!k) return;
    var cell = function (n) { return view.querySelector('.lb-kc[data-k="' + n + '"]'); }, hc = cell("hot"), st = cell("strong");
    hc.querySelector("[data-kv]").textContent = k.hot;
    hc.querySelector("[data-ks]").textContent = "低端 " + k.hot_lo + " · 高端 " + k.hot_hi + " · 触发 " + (k.hot - k.hot_lo - k.hot_hi);
    hc.classList.toggle("is-hot", k.hot > 0);   // 与生成器同一条件（12-09）
    st.querySelector("[data-kv]").textContent = k.strong;
    view.querySelector("[data-lo]").textContent = k.hot_lo;
    view.querySelector("[data-hi]").textContent = k.hot_hi;
    view.querySelector("[data-lh-h]").textContent = S.h;
    // 导航角标跟着持有期、标的一起变（与上面「几个到了极端」同一个数）
    [].forEach.call(document.querySelectorAll('.nv-b[data-badge="lib"]'), function (b) {
      b.classList.toggle("is-hot", k.hot > 0);
      b.firstChild.textContent = k.hot;
      b.lastChild.textContent = "，极端档 " + k.hot + " 个";
      b.title = "极端档 " + k.hot + " 个";
    });
    paintLine();
  }
  // 页头右边的趋势线（用户 2026-12-29）：近 1 年每天有几个到了极端，末点就是上面这个数，跟着持有期和标的一起换。和 lib_hist.line_html 同一套写法
  var line = view.querySelector(".lx");
  function lineV() { var t = IDX && IDX.trend; return t && (t.v[key()] || t.v[IDX.default]); }   // 和默认那份完全相同的没有另带
  function paintLine() {
    var v = line && lineV();
    if (!v) return;
    var n = v.length - 1, top = Math.max.apply(null, v), low = Math.min.apply(null, v), m = Math.max(top, 1), d = IDX.trend.d, q = function (s) { return line.querySelector(s); };
    q("svg").setAttribute("viewBox", "0 0 " + n + " " + m);
    q(".lx-b").setAttribute("d", "M0 " + m + "H" + n);
    q(".lx-l").setAttribute("d", "M" + v.map(function (x, i) { return i + " " + (m - x); }).join("L"));
    q(".lx-e").setAttribute("d", "M" + n + " " + (m - v[n]) + "h0");
    q(".lx-p").textContent = "最高 " + top;
    q(".lx-p").style.setProperty("--x", (v.indexOf(top) / n * 100).toFixed(1) + "%");
    line.setAttribute("aria-label", "近 1 年（" + d[0] + " 至 " + d[n] + "）每天到了极端的指标个数：最多 " + top + " 个（" + d[v.indexOf(top)] + "），最少 " + low + " 个（" + d[v.indexOf(low)] + "），现在 " + v[n] + " 个");
  }
  // 指到（或按住划到）哪天，线下面那行字换成那天的个数；移开换回来
  if (line) (function () {
    var cap = line.querySelector(".lx-c"), dot = line.querySelector(".lx-h"), box = line.querySelector("svg"), rest = cap.textContent;
    function at(e) {
      var v = lineV();
      if (!v) return;
      var r = box.getBoundingClientRect(), n = v.length - 1, i = Math.max(0, Math.min(n, Math.round((e.clientX - r.left) / r.width * n)));
      dot.setAttribute("d", "M" + i + " " + (Math.max(Math.max.apply(null, v), 1) - v[i]) + "h0");
      cap.textContent = IDX.trend.d[i] + " · " + v[i] + " 个";
    }
    function off() { dot.removeAttribute("d"); cap.textContent = rest; }
    line.addEventListener("pointerdown", at); line.addEventListener("pointermove", at);
    line.addEventListener("pointerleave", off); line.addEventListener("pointercancel", off);
  })();
  function paintAll() {
    drawn.h = S.h; drawn.t = S.t;
    Object.keys(IDX.rows).forEach(paintCard);
    paintKpis();
    if (det.code) render(det.code);
  }

  // ---------------------------------------------------------------- 排序：同一批行在「分位段」和「二级」两套组之间搬，不另写一份
  var rowsX = cards, rowsG = [];
  secs.forEach(function (s) {   // 组里的先后照 P0-1（编号从小到大）
    var g = s.getAttribute("data-g");
    rowsG = rowsG.concat(cards.filter(function (c) { return c.getAttribute("data-g") === g; }).sort(function (a, b) { return a.getAttribute("data-code") < b.getAttribute("data-code") ? -1 : 1; }));
  });
  var placed = "x";
  function rows() { return S.sort === "g" ? rowsG : rowsX; }
  function arrange() {
    var g = S.sort === "g", f = document.activeElement;
    if (placed === S.sort) return;
    placed = S.sort;
    view.classList.toggle("lib-by-g", g);
    rows().forEach(function (c) { (g ? secBy[c.getAttribute("data-g")] : bandBy[c.getAttribute("data-b")]).querySelector(".lb-cards").appendChild(c); });
    if (f && f !== document.activeElement && grid.contains(f)) f.focus({ preventScroll: true });   // 搬动会丢焦点
  }

  // ---------------------------------------------------------------- 筛选（清单里藏起，总图上变淡；不打乱顺序）
  var qInput = $("lib-q"), cnt = $("lib-cnt"), l1Sel = $("lib-l1"), onlySel = $("lib-only"), starSel = $("lib-star"), clr = $("lib-clr"), empty = $("lib-empty");
  var ft = $("lib-ft"), ftn = $("lib-ftn"), dir = view.querySelector(".lb-o"), dirBox = dir.querySelector("details");
  ft.addEventListener("click", function () {
    var on = ft.getAttribute("aria-expanded") !== "true";
    ft.setAttribute("aria-expanded", on ? "true" : "false");
    ft.closest(".lb-tools").classList.toggle("is-open", on);
  });
  function match(c) {
    var code = c.getAttribute("data-code");
    if (S.q) {
      var q = S.q.toLowerCase().replace(/\s+/g, "");
      if ((code + nameOf(code)).toLowerCase().replace(/\s+/g, "").indexOf(q) < 0) return false;
    }
    if (S.dim && c.getAttribute("data-dim") !== S.dim) return false;
    if (S.l1 && c.getAttribute("data-l1") !== S.l1) return false;
    var st = c.getAttribute("data-st");
    if (S.only === "sub" && st !== "substitute" && st !== "partial") return false;
    if (S.only === "pending" && st !== "pending" && st !== "fetching") return false;
    if ((S.only === "hot" || S.star !== "0") && IDX) {
      var r = IDX.rows[code], f = r && r.f && r.f[key()];
      if (!f || (S.only === "hot" && f[5] !== 2) || (f[4] || 0) < +S.star) return false;
    }
    return true;
  }
  // 组头的个数：筛选时写「剩几 / 共几 个」，不筛选时恢复生成器写的原文
  function headCount(e, m) {
    if (e.__t0 == null) e.__t0 = e.textContent;   // 数字和「个」之间是不换行空格，第一次改写前存下
    e.textContent = filtering() ? m + " / " + e.getAttribute("data-tot") + " 个" : e.__t0;
  }
  function applyFilters(announce) {
    if ((S.only === "hot" || S.star !== "0") && !IDX) {
      withIdx(function () { applyFilters(announce); }, function () {   // 这几个筛选要用切换数据；没加载成功就撤回，并说一声
        S.only = ""; S.star = "0"; syncControls(); applyFilters(false); say(IDX_FAIL + "，这个筛选暂时用不了");
      });
      return;
    }
    var n = 0, byG = Object.create(null), byB = Object.create(null), keep = Object.create(null);
    cards.forEach(function (c) {
      var on = match(c), code = c.getAttribute("data-code"), g = c.getAttribute("data-g"), b = c.getAttribute("data-b");
      if (code === det.code) { keep["g" + g] = 1; keep["b" + b] = 1; }   // 正展开的那一行筛掉了也先留着，收起后再藏
      c.hidden = !on && code !== det.code;
      if (on) { n++; byG[g] = (byG[g] || 0) + 1; byB[b] = (byB[b] || 0) + 1; }
      if (dotBy[code]) dotBy[code].classList.toggle("pm-off", !on);
      if (nameBy[code]) nameBy[code].classList.toggle("pm-off", !on);
    });
    secs.forEach(function (s) { var g = s.getAttribute("data-g"), m = byG[g] || 0; s.hidden = !m && !keep["g" + g]; headCount(s.querySelector(".lb-gn"), m); });
    bands.forEach(function (s) { var b = s.getAttribute("data-b"), m = byB[b] || 0; s.hidden = !m && !keep["b" + b]; headCount(s.querySelector(".lb-bn"), m); });
    l1Blocks.forEach(function (b) { b.hidden = !b.querySelector(".lb-g:not([hidden])"); });
    all("a[data-g]", dir).forEach(function (a) {
      var m = byG[a.getAttribute("data-g")] || 0;
      a.querySelector("[data-n]").textContent = m;
      a.classList.toggle("is-empty", !m);
      // 筛掉后空的组：点了也跳不过去，标成不可用并移出 Tab 顺序（L15）
      if (m) { a.removeAttribute("aria-disabled"); a.removeAttribute("tabindex"); } else { a.setAttribute("aria-disabled", "true"); a.tabIndex = -1; }
    });
    cnt.textContent = n + " / " + cards.length;
    if (det.code) paintIndex();
    var k = (S.dim || S.l1 ? 1 : 0) + (S.star !== "0" ? 1 : 0) + (S.only ? 1 : 0);   // 手机上「筛选」按钮旁写收起的几组里有几项在起作用（L14）
    ftn.textContent = k ? String(k) : "";
    ft.setAttribute("aria-label", "筛选" + (k ? "，" + k + " 项起作用" : ""));
    empty.hidden = n > 0;
    clr.hidden = !filtering();
    all(".lb-kb").forEach(function (b) { var f = b.getAttribute("data-filter"); b.setAttribute("aria-pressed", (f === "strong" ? S.star === "2" : S.only === f) ? "true" : "false"); });
    all(".lb-sel select").forEach(function (s) { s.classList.toggle("is-on", s.selectedIndex > 0); });
    resetMap(); resetRows();
    writeUrl();
    if (announce) say("显示 " + n + " 个指标（共 " + cards.length + " 个）");
  }
  function setSeg(name, v) {
    all('.seg[data-ctl="' + name + '"] button').forEach(function (b) { b.setAttribute("aria-pressed", b.getAttribute("data-v") === v ? "true" : "false"); });
  }
  function syncControls() {
    qInput.value = S.q;
    l1Sel.value = S.l1 || (S.dim ? "@" + S.dim : "");
    if (l1Sel.selectedIndex < 0) { S.l1 = S.dim = ""; l1Sel.value = ""; }   // 地址里的一级不在下拉框里：按全部显示（L15）
    onlySel.value = S.only; starSel.value = S.star;
    ["h", "t", "sort"].forEach(function (k) { setSeg(k, S[k]); });
  }
  var qt = 0;
  qInput.addEventListener("input", function () {
    clearTimeout(qt);
    qt = setTimeout(function () { S.q = qInput.value.trim().slice(0, 40); applyFilters(true); }, 120);
  });
  qInput.addEventListener("keydown", function (e) {
    if (e.key === "Escape" && qInput.value) { e.stopPropagation(); qInput.value = ""; S.q = ""; applyFilters(true); }
  });
  l1Sel.addEventListener("change", function () { var v = l1Sel.value; S.dim = v[0] === "@" ? v.slice(1) : ""; S.l1 = S.dim ? "" : v; applyFilters(true); });
  onlySel.addEventListener("change", function () { S.only = onlySel.value; applyFilters(true); });
  starSel.addEventListener("change", function () { S.star = starSel.value; applyFilters(true); });
  all(".lb-tools .seg[data-ctl]").forEach(function (g) {
    var name = g.getAttribute("data-ctl");
    g.addEventListener("click", function (e) {
      var b = e.target.closest("button[data-v]");
      if (!b) return;
      var v = b.getAttribute("data-v");
      if (S[name] === v) return;
      S[name] = v;
      setSeg(name, v);
      if (name === "sort") { resort(); say(v === "g" ? "按二级分组" : "按极端程度排"); return; }
      withIdx(function () { paintAll(); applyFilters(false); say((name === "h" ? "持有期改为 " + v + " 日" : "统计标的改为 " + IDX.targets[v]) + "，清单上的数已更新"); },
        function () {   // 按下状态退回清单上实际画着的那一组（连点几下再失败时，不退到中间某一下）
          if (S.h === drawn.h && S.t === drawn.t) return;
          S.h = drawn.h; S.t = drawn.t; setSeg("h", S.h); setSeg("t", S.t);
          say(IDX_FAIL + "，" + (name === "h" ? "持有期" : "统计标的") + "没有改");
        });
    });
  });
  // 换排序：正展开着就让那一行留在眼前；没展开、又已经翻到清单里时，回到清单开头
  function resort() {
    var c = det.code && byCode[det.code], y = c && c.getBoundingClientRect().top, past = view.querySelector(".lb-main").getBoundingClientRect().top < stuck();
    arrange(); applyFilters(false); pick();
    if (c) { window.scrollBy(0, c.getBoundingClientRect().top - y); scrollIn(c); }
    else if (past) window.scrollBy(0, view.querySelector(".lb-main").getBoundingClientRect().top - stuck() + (lh.offsetHeight || 0));
  }
  all(".lb-kb").forEach(function (b) {
    b.addEventListener("click", function () {
      var f = b.getAttribute("data-filter");
      if (f === "strong") S.star = S.star === "2" ? "0" : "2"; else S.only = S.only === f ? "" : f;
      syncControls();
      applyFilters(true);
    });
  });
  function clearAll() {
    S.q = S.dim = S.l1 = S.only = ""; S.star = "0";
    syncControls();
    applyFilters(true);
    qInput.focus({ preventScroll: true });
  }
  [clr].concat(all("[data-clear]")).forEach(function (b) { b.addEventListener("click", clearAll); });
  // 「/」聚焦搜索框（不在输入框里、本页正显示时）
  document.addEventListener("keydown", function (e) {
    if (e.key !== "/" || !active() || isFull() || e.ctrlKey || e.metaKey || e.altKey) return;
    var t = e.target;
    if (t && (/^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName) || t.isContentEditable)) return;
    e.preventDefault();
    qInput.focus();
    qInput.select();
  });

  // ---------------------------------------------------------------- 键盘：总图、清单各只占一个 Tab 停留点。总图方向键按位置移动；清单上下换行；Enter 打开
  function visibleIn(list) { return list.filter(function (x) { return x.offsetParent !== null; }); }
  function geoNext(items, cur, key) {
    var r = cur.getBoundingClientRect(), cx = r.left + r.width / 2, cy = r.top + r.height / 2, best = null, bd = Infinity;
    items.forEach(function (x) {
      if (x === cur) return;
      var q = x.getBoundingClientRect(), dy = q.top + q.height / 2 - cy, dx = q.left + q.width / 2 - cx;
      if (key === "ArrowDown" ? dy <= r.height / 2 : dy >= -r.height / 2) return;
      var d = Math.abs(dy) * 4 + Math.abs(dx);
      if (d < bd) { bd = d; best = x; }
    });
    return best;
  }
  function rove(box, getItems, list) {
    function reset() {
      var its = getItems(), vis = visibleIn(its), cur = its.filter(function (x) { return x.tabIndex === 0 && vis.indexOf(x) >= 0; })[0] || vis[0];
      its.forEach(function (x) { x.tabIndex = x === cur ? 0 : -1; });
    }
    box.addEventListener("keydown", function (e) {
      if (e.ctrlKey || e.metaKey || e.altKey) return;
      var vis = visibleIn(getItems()), i = vis.indexOf(document.activeElement), k = e.key, j = null;
      if (i < 0) return;
      if (k === "Home") j = vis[0];
      else if (k === "End") j = vis[vis.length - 1];
      else if (k === (list ? "ArrowDown" : "ArrowRight")) j = vis[i + 1];
      else if (k === (list ? "ArrowUp" : "ArrowLeft")) j = vis[i - 1];
      else if (!list && (k === "ArrowDown" || k === "ArrowUp")) j = geoNext(vis, vis[i], k);
      else return;
      e.preventDefault();
      if (j) { vis[i].tabIndex = -1; j.tabIndex = 0; j.focus(); }
    });
    box.addEventListener("focusin", function (e) {
      var its = getItems();
      if (its.indexOf(e.target) >= 0) its.forEach(function (x) { x.tabIndex = x === e.target ? 0 : -1; });
    });
    return reset;
  }
  var pm = view.querySelector(".pm"), grid = $("lib-grid"), lh = view.querySelector(".lh"), tools = view.querySelector(".lb-tools");
  function rowLink(c) { return c.querySelector(".lc-a"); }
  var resetMap = rove(view.querySelector(".pm-b"), function () { return dots; });
  var resetRows = rove(grid, function () { return rows().map(rowLink); }, true);

  // ---------------------------------------------------------------- 总图：指着或聚焦一个点，旁边写出是哪个指标、读数和分位；点名字和点那个点一样
  (function () {
    var tip = el("p", "pm-tip"), cur = null;
    tip.hidden = true; tip.setAttribute("aria-hidden", "true");
    pm.appendChild(tip);
    function hide() { if (cur) [dotBy[cur], nameBy[cur]].forEach(function (x) { if (x) x.classList.remove("is-hv"); }); cur = null; tip.hidden = true; }
    function show(code) {
      if (code === cur) return;
      hide();
      cur = code;
      var d = dotBy[code], t = d.getAttribute("aria-label"), i = t.indexOf("："), nm = nameOf(code);
      [d, nameBy[code]].forEach(function (x) { if (x) x.classList.add("is-hv"); });
      tip.innerHTML = "<b>" + esc(nm) + "</b> " + esc(t.slice(i + 1)) + '<span class="lc-c">' + esc(code) + "</span>";
      tip.hidden = false;
      var r = d.getBoundingClientRect(), p = pm.getBoundingClientRect(), w = tip.offsetWidth;
      tip.style.left = Math.max(0, Math.min(p.width - w, r.left + r.width / 2 - p.left - w / 2)) + "px";
      tip.style.top = r.top - p.top - tip.offsetHeight - 4 + "px";
    }
    function codeOf(e) { var x = e.target.closest && e.target.closest(".pm-b .pm-s, .pm-nm"); return x && (x.getAttribute("data-code") || x.getAttribute("data-for")); }
    pm.addEventListener("pointerover", function (e) { if (e.pointerType === "touch") return; var c = codeOf(e); if (c) show(c); else hide(); });
    pm.addEventListener("pointerleave", hide);
    pm.addEventListener("focusin", function (e) { var c = codeOf(e); if (c) show(c); });
    pm.addEventListener("focusout", hide);
    pm.addEventListener("click", function (e) {
      var g = e.target.closest(".pm-l2"), c = codeOf(e);
      if (g) {
        if (plain(e)) return;
        e.preventDefault();
        if (history.pushState) history.pushState(null, "", location.pathname + location.search + g.getAttribute("href"));
        jump(g.getAttribute("data-jump"));
        return;
      }
      if (!c || plain(e)) return;
      e.preventDefault(); hide();
      push(c); open(c, { focus: true }); det.ret = dotBy[c];
    });
  })();
  function plain(e) { return e.ctrlKey || e.metaKey || e.shiftKey || e.button; }   // 新标签页打开这类点击交还浏览器

  // ---------------------------------------------------------------- 详情：在那一行下面就地展开，同一时刻只展开一行
  // 图表放大（用户 12-24）：每张图所在的一段能单独放大到屏幕的 3/4，放大时标题前写上指标名。按钮由 docs/app.js 接管
  function fullBtn(id, name) {
    return '<span class="fsb-g ldr-fs"><button type="button" class="fsb" data-full="' + id + '">' + icon("expand") + '<span class="fsb-t">放大</span><span class="sr">：' + name + "</span></button></span>";
  }
  function fullName() { return '<span class="ldr-fn fs-only">' + esc(nameOf(det.code)) + "</span>"; }
  function rangeSeg(cls) {
    return '<div class="seg ldr-rg' + (cls ? " " + cls : "") + '" role="group" aria-label="区间">' + [["all", "全部"], ["5y", "近 5 年"], ["1y", "近 1 年"]].map(function (x) {
      return '<button type="button" data-range="' + x[0] + '" aria-pressed="' + (det.range === x[0]) + '">' + x[1] + "</button>";
    }).join("") + "</div>";
  }
  function isFull() { return doc.classList.contains("has-full"); }
  var det = { code: null, el: null, charts: [], range: "5y", calc: "legs", ret: null, h: 0 };   // 走势图默认近 5 年，可切回全部（12-09 L13）
  function visibleCodes() { return rows().filter(match).map(function (c) { return c.getAttribute("data-code"); }); }
  function build() {
    var a = el("div", "ldr");
    a.id = "lib-det";
    a.setAttribute("role", "region");
    a.setAttribute("aria-labelledby", "ldr-t");
    a.innerHTML = '<header class="ldr-h"><h4 id="ldr-t"></h4><p class="ldr-int" id="ldr-int"></p>'
      + '<div class="ldr-nav"><button type="button" class="ib" data-go="-1" aria-label="上一个指标（←）">' + icon("prev") + '</button>'
      + '<span class="ldr-i" id="ldr-i"></span>'
      + '<button type="button" class="ib" data-go="1" aria-label="下一个指标（→）">' + icon("chevron") + '</button>'
      + '<button type="button" class="ib" data-close aria-label="收起（Esc）">' + icon("close") + '</button></div></header>'
      + '<div class="ldr-b" id="ldr-b"></div>';
    a.addEventListener("click", function (e) {
      var b = e.target.closest("button, a[data-go-code]");
      if (!b) return;
      if (b.hasAttribute("data-close")) close(true);
      else if (b.hasAttribute("data-go")) step(+b.getAttribute("data-go"));
      else if (b.hasAttribute("data-range")) { det.range = b.getAttribute("data-range"); zoomRange(); }
      else if (b.hasAttribute("data-calc")) { det.calc = b.getAttribute("data-calc"); pickCalc(); }
      else if (b.hasAttribute("data-go-code") && !plain(e)) { e.preventDefault(); go(b.getAttribute("data-go-code"), { focus: true }); }
    });
    return a;
  }
  // 吸顶的几层（工具条、列名）一共占到哪；底部标签栏占多高
  function stuck() {
    return [tools, lh].reduce(function (h, x) { return h + (x && getComputedStyle(x).position === "sticky" && x.offsetParent !== null ? x.offsetHeight : 0); }, 0);
  }
  function scrollIn(c) {
    var tb = document.querySelector(".tabbar"), r = c.getBoundingClientRect(), T = stuck() + 4, B = window.innerHeight - (tb && getComputedStyle(tb).display !== "none" ? tb.offsetHeight : 0) - 8, d = 0;
    if (r.top < T) d = r.top - T; else if (r.bottom > B) d = Math.min(r.bottom - B, r.top - T);
    if (Math.abs(d) > 1) window.scrollBy({ top: d, behavior: reduce || Math.abs(d) > 1200 ? "auto" : "smooth" });
  }
  function mark(c, on) {
    c.classList.toggle("is-sel", on);
    var a = rowLink(c);
    a.setAttribute("aria-expanded", on ? "true" : "false");
    if (on) a.setAttribute("aria-controls", "lib-det"); else a.removeAttribute("aria-controls");
  }
  function push(code) { if (history.pushState && location.hash !== "#lib/" + code) history.pushState(null, "", location.pathname + location.search + "#lib/" + code); }
  // o.at：这一行打开后停在视口里的哪个高度（翻上一个 / 下一个时按钮留在指针下面）；不给就停在原处
  function open(code, o) {
    var c = byCode[code], old = det.code && byCode[det.code], y = o && o.at != null ? o.at : c.hidden || c.offsetParent === null ? null : c.getBoundingClientRect().top;
    if (!det.el) det.el = build();
    if (old === c) { scrollIn(c); if (o && o.focus) rowLink(c).focus({ preventScroll: true }); return; }
    if (old) mark(old, false);
    det.code = code; det.ret = null;
    if (old || c.hidden) applyFilters(false);   // 筛掉的那一行也能打开（从总图变淡的点、同簇链接过来）；上一行该藏的藏回去
    mark(c, true);
    det.el.hidden = false;
    det.el.style.minHeight = det.h ? det.h + "px" : "";   // 数据到之前先占住上一次的高度，页面不跳
    c.appendChild(det.el);
    render(code);
    if (y != null) window.scrollBy(0, c.getBoundingClientRect().top - y);
    scrollIn(c);
    if (o && o.focus) rowLink(c).focus({ preventScroll: true });
    say("已展开 " + nameOf(code));
  }
  // 12-09 L6：当前指标被筛掉了时，往后取第一个、往前取最后一个，不再失效。L15：焦点在上一个 / 下一个按钮上时留在原处，连按 Enter 照样能翻
  function step(d) {
    var list = visibleCodes(), i = list.indexOf(det.code), f = document.activeElement;
    if (!list.length) return;
    var j = i < 0 ? (d > 0 ? 0 : list.length - 1) : (i + d + list.length) % list.length;
    var hd = det.el.querySelector(".ldr-h").contains(f);
    go(list[j], { at: byCode[det.code].getBoundingClientRect().top, focus: !hd });
    if (hd) f.focus({ preventScroll: true });
  }
  function go(code, o) {
    if (history.replaceState) history.replaceState(history.state, "", location.pathname + location.search + "#lib/" + code);
    open(code, o);
  }
  // back：浏览器「返回」关上的，滚动位置由 app.js 还原，焦点回到打开它的那个点或那一行
  function close(restore, back) {
    if (!det.code) return;
    var c = byCode[det.code], to = back && det.ret ? det.ret : rowLink(c);
    disposeCharts();
    det.el.hidden = true;
    mark(c, false);
    det.code = null; det.ret = null;
    if (history.replaceState && /^#lib\//.test(location.hash)) history.replaceState(history.state, "", location.pathname + location.search + "#lib");
    if (filtering()) applyFilters(false);
    if (!restore) return;
    // 要回去的行已被筛掉（看不见）时，焦点回搜索框，不掉到 body（L6）
    (to.offsetParent !== null ? to : qInput).focus({ preventScroll: true });
    if (!back && to.offsetParent !== null) scrollIn(c);
  }
  grid.addEventListener("click", function (e) {
    var a = e.target.closest(".lc-a");
    if (!a || plain(e)) return;
    e.preventDefault();
    var code = a.closest(".lc").getAttribute("data-code");
    if (det.code === code) close(true); else { push(code); open(code, { focus: true }); }
  });
  document.addEventListener("keydown", function (e) {
    if (!det.code || !active() || isFull() || e.ctrlKey || e.metaKey || e.altKey) return;
    var t = e.target;
    if (e.key === "Escape") { if (!overlayOpen() && !dirBox.open) { e.preventDefault(); close(true); } return; }
    if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
    // 焦点在展开的那一行里才翻；按钮组自己用方向键，可横向滚动的表格（.tw）留给浏览器滚动（L2）
    if (!t.closest || !byCode[det.code].contains(t) || t.closest(".seg, .tw, input, select, textarea")) return;
    e.preventDefault(); step(e.key === "ArrowLeft" ? -1 : 1);
  });

  function interp(r, f) {
    // 只陈述数据，不加判断
    if (!f || f[0] == null) return "";
    var head = "「" + (r.labels ? r.labels[f[0]] : "") + "」档";
    if (f[1] == null) return head;
    return head + " · 历史上到过 " + f[3] + " 次（相隔不超过 " + IDX.ep_gap + " 个交易日算一次） · 之后 " + S.h + " 日" + IDX.targets[S.t] + "上涨的概率 " + f[1] + "%，全部日子 " + f[2] + "%";
  }
  function checksHtml(res) {
    if (!res || res.ic == null) return "";
    var ck = res.checks || {}, sub = res.sub || {}, names = Object.keys(sub);
    var item = function (ok, t) { return '<li class="' + (ok ? "ok" : "no") + '">' + icon(ok ? "check" : "x") + "<span>" + t + "</span></li>"; };
    return '<ul class="ldr-ck">'
      + item(ck.evidence, "单项检验有证据（秩相关或极端档检验 p &lt; 0.10）")
      + item(ck.stable, "三个时期秩相关同号：" + names.map(function (n) { return n + " " + fnum(sub[n], 2, true); }).join("，"))
      + item(ck.oos, "样本内（≤ " + IDX.oos_split.slice(0, 4) + "）与样本外同号：" + fnum(res.is, 2, true) + " / " + fnum(res.oos, 2, true))
      + item(ck.extreme, "极端档上涨概率比平时高或低 ≥ 8 个百分点，且事件 ≥ " + IDX.min_ep + " 次：" + (res.extreme_diff == null ? "—" : fnum(res.extreme_diff * 100, 1, true) + " 个百分点"))
      + "</ul>";
  }
  function pv(p) { return p == null ? "—" : p < 0.001 ? "< 0.001" : fix(p, 3); }
  function evidenceHtml(code, meta, d, res, dc) {
    var dir = meta.direction || "—";
    var icTxt = "—", read = "";
    if (res && res.ic != null) {
      icTxt = "秩相关 " + fnum(res.ic, 3, true) + "（Newey–West p " + pv(res.p) + "，多重检验校正后 " + pv(res.p_adj) + "）";
      read = "读数越高，之后 " + S.h + " 日" + IDX.targets[S.t] + (res.ic > 0 ? "涨得越多" : "涨得越少") + (res.corrected ? "；校正后显著" : "；校正后不显著");
    }
    var stars = res ? res.stars || 0 : 0;
    return '<section class="ldr-s"><h5>常规理解与历史证据</h5><dl class="ldr-dl">'
      + "<div><dt>常规理解</dt><dd>" + esc(dir) + "</dd></div>"
      + "<div><dt>历史证据</dt><dd>" + esc(icTxt) + (read ? '<span class="ldr-sub">' + esc(read) + "</span>" : "") + "</dd></div>"
      + "<div><dt>两者是否一致</dt><dd>" + esc(dc || "—") + "</dd></div>"
      + '<div><dt>证据星级</dt><dd><span class="pips" role="img" aria-label="证据 ' + stars + ' 星（共 3 星）" title="证据 ' + stars + ' 星（共 3 星）">'
      + [0, 1, 2].map(function (i) { return "<i" + (i < stars ? ' class="on"' : "") + "></i>"; }).join("") + "</span>" + checksHtml(res)
      // 用户 12-14 定：两端分档 bootstrap 每周算，其余每天算；两者截至日不同时写明
      + (IDX.boot_asof && IDX.boot_asof !== IDX.asof ? '<span class="ldr-sub">两端分档检验统计截至 ' + esc(IDX.boot_asof) + "（每周重算），其余截至 " + esc(IDX.asof) + "</span>" : "") + "</dd></div>"
      + "</dl></section>";
  }
  function tableHtml(res, kNow, labels) {
    if (!res) return "";
    var b = res.buckets || [], base = res.base || {};
    var rows = b.map(function (x) {
      var cur = x.k === kNow ? ' class="cur"' : "";
      var thin = x.n && !x.enough ? ' <span class="lb-t lb-tq">样本少</span>' : "";
      return "<tr" + cur + '><th scope="row">' + esc(x.label) + (x.k === kNow ? ' <span class="lb-t">当前</span>' : "") + thin + "</th>"
        + '<td class="num">' + (x.n || 0) + '</td><td class="num">' + (x.ep || 0) + '</td><td class="num"><b>' + fpct(x.win, 0) + "</b></td>" + ciHtml(x)
        + '<td class="num">' + (x.lo == null ? "—" : fpct(x.lo, 0) + " ~ " + fpct(x.hi, 0)) + "</td>"
        + '<td class="num ' + rc(x.median) + '">' + fpct(x.median, 2, true) + "</td>"
        + '<td class="num">' + (x.p25 == null ? "—" : fpct(x.p25, 1, true) + " ~ " + fpct(x.p75, 1, true)) + "</td>"
        + '<td class="num">' + fpct(x.mae, 2, true) + "</td>"
        + '<td class="num">' + (x.dwin == null ? "—" : fnum(x.dwin * 100, 1, true)) + "</td></tr>";
    }).join("");
    var foot = '<tr class="base"><th scope="row">全部日子</th><td class="num">' + (base.n || 0) + '</td><td class="num">—</td><td class="num">' + fpct(base.win, 0)
      + '</td><td class="ldr-ci"></td><td class="num">—</td><td class="num ' + rc(base.median) + '">' + fpct(base.median, 2, true) + '</td><td class="num">—</td><td class="num">'
      + fpct(base.mae, 2, true) + '</td><td class="num">—</td></tr>';
    return '<div class="tw" tabindex="0" role="region" aria-label="各档之后的统计"><table class="tbl sticky1"' + (base.win == null ? "" : ' style="--m:' + (base.win * 100).toFixed(1) + '%"') + ">"
      + '<caption class="sr">各档之后 ' + S.h + " 日"
      + esc(IDX.targets[S.t]) + '的统计</caption><thead><tr><th scope="col">档</th><th scope="col" class="num">天数</th><th scope="col" class="num">事件</th>'
      + '<th scope="col" class="num">上涨概率</th><th scope="col" class="ldr-ci"><span class="sr">区间图</span><i>0</i><i>50%</i><i>100%</i></th><th scope="col" class="num">95% 区间</th><th scope="col" class="num">中位收益</th>'
      + '<th scope="col" class="num">四分位</th><th scope="col" class="num">中位最大浮亏</th><th scope="col" class="num">相对平时<span class="th-s">百分点</span></th></tr></thead>'
      + "<tbody>" + rows + foot + "</tbody></table></div>";
  }
  // 每档一条：点 = 上涨概率，横线 = 95% 区间；事件少于 3 次的空心。平时的竖虚线画在格子背景上，上下连成一根
  function ciHtml(x) {
    if (x.win == null) return '<td class="ldr-ci"></td>';
    var q = function (v) { return (v * 100).toFixed(1) + "%"; };
    return '<td class="ldr-ci' + (x.enough ? "" : " few") + '"><span style="--x:' + q(x.win) + (x.lo == null ? "" : ";--a:" + q(x.lo) + ";--b:" + q(1 - x.hi)) + '">'
      + (x.lo == null ? "" : "<s></s>") + "<b></b></span></td>";
  }
  function rc(x) { return x == null ? "" : x > 5e-5 ? "up" : x < -5e-5 ? "dn" : ""; }
  function formulaHtml(meta, d) {
    var row = function (k, v) { return v ? "<div><dt>" + k + "</dt><dd>" + esc(v) + "</dd></div>" : ""; };
    var cov = d && d.cover && d.cover.first ? d.cover.first + " ~ " + d.cover.last + "（" + d.cover.n + " 个交易日）" : "";
    return '<section class="ldr-s"><h5>公式与口径' + (meta.formula_p01 ? "" : "（P0-1 最终版原文）") + '</h5><dl class="ldr-dl">'
      + '<div><dt>公式</dt><dd class="fx">' + esc(meta.formula) + "</dd></div>"
      + row("P0-1 原公式", meta.formula_p01)
      + row("文字描述", meta.formula_text) + row("参数", meta.params) + row("频率", meta.freq) + row("分位窗口", meta.pct_window)
      + row("方向", meta.direction) + row("数据可得时间", meta.available)
      + row("数据状态", (meta.status_cn || "") + (meta.note ? "：" + meta.note : "")) + row("来源", meta.source) + row("有值区间", cov)
      + "</dl></section>";
  }
  // 「怎么算出来的」（目前只有股债性价比）：左边一步一步的算式和当天的数，右边分项走势，按钮换看哪一项
  var CALC = {
    legs: ["股债两端", [["eq", "股票端"], ["bond", "债券端"]], 2, "%"], spread: ["利差", [["spread", "股票端 − 债券端"]], 2, "%"],
    dy: ["股息率", [["dy", "近一年股息率"]], 2, "%"], loan: ["贷款增速变化", [["dloan", "中长期贷款同比，两个月的变化"]], 2, ""],
    rate: ["10 年国债", [["us10", "美国"], ["cn10", "中国"]], 2, "%"], fx: ["汇率", [["fx", "美元兑人民币"]], 3, ""], w: ["美债权重", [["w", "美国国债占债券端的比重"]], 1, "w"]
  };
  function calcFmt(k) { var c = CALC[k]; return function (x) { return c[3] === "w" ? fpct(x, 1) : fnum(x, c[2]) + c[3]; }; }
  function calcHtml(d) {
    var L = d && d.calc && d.calc.last, c = d && d.calc && d.calc.check;
    if (!L) return "";
    var mon = function (s, back) { var m = +s.slice(5, 7) - (back || 0); return (m < 1 ? m + 12 : m) + " 月"; };
    var p2 = function (x) { return fnum(x, 2) + "%"; }, IN = L.inputs || [];
    var rows = [
      ["股息率", "近一年分红 " + fnum(L.cash, 2) + " 万亿 ÷ 市值 " + fnum(L.cap, 1) + " 万亿", p2(L.dy)],
      ["贷款增速变化", mon(L.loan_month) + "同比 " + p2(L.loan_yoy) + " − " + mon(L.loan_month, 2) + " " + p2(L.loan_yoy - L.dloan), fnum(L.dloan, 2, true)],
      ["股票端", "股息率 × (1 + 0.1 × 贷款增速变化)", p2(L.eq), 1],
      ["美债权重", "40% + 20% × 汇率均线的一年分位 " + fpct(L.fx_rank, 1), fpct(L.w, 1)],
      ["债券端", fpct(1 - L.w, 1) + " × 中国 " + p2(L.cn10) + " + " + fpct(L.w, 1) + " × 美国 " + p2(L.us10), p2(L.bond), 1],
      ["利差", "股票端 − 债券端", fnum(L.spread, 2, true) + "%", 1],
      ["读数", "利差在近 1000 个交易日里的分位", fpct(L.q, 1), 2]
    ];
    var tags = IN.filter(function (r) { return r[3]; }).map(function (r) { return '<span class="lb-t">' + esc(r[0] + (r[3] === 2 ? "停在 " : "暂用 ") + r[2]) + "</span>"; }).join("");
    var from = !IN.length ? "" : '<div class="ldr-in"><table class="tbl"><caption class="sr">每项数据到哪天</caption><thead><tr><th scope="col">数据</th><th scope="col">到哪天</th><th scope="col">什么时候有新的</th></tr></thead><tbody>'
      + IN.map(function (r) { return '<tr><th scope="row">' + esc(r[0]) + "<small>" + esc(r[1]) + "</small></th><td" + (r[3] === 2 ? ' class="stop">' : ">") + esc(r[2]) + ["", "（暂用）", "（停了）"][r[3]] + "</td><td>" + esc(r[4]) + "</td></tr>"; }).join("") + "</tbody></table></div>";
    return '<section class="ldr-s ldr-calc" id="ldr-f3"><h5>' + fullName() + '怎么算出来的<span class="ldr-h4s">' + esc(L.date) + "，" + L.n + " 只股票</span>" + tags + fullBtn("ldr-f3", "分项走势") + "</h5>" + rangeSeg("fs-only")
      + '<div class="ldr-cg"><div><table class="tbl"><caption class="sr">股债性价比的计算步骤</caption><thead><tr><th scope="col">步骤</th><th scope="col">算式</th><th scope="col" class="num">结果</th></tr></thead><tbody>'
      + rows.map(function (r) { return "<tr" + (r[3] ? ' class="' + (r[3] === 2 ? "ans" : "sum") + '"' : "") + '><th scope="row">' + r[0] + "</th><td>" + esc(r[1]) + '</td><td class="num">' + esc(r[2]) + "</td></tr>"; }).join("")
      + "</tbody></table>" + (c ? '<p class="ldr-sum">和兴证公布的原值比：平均差 ' + fnum(c.mean, 1) + " 个百分点，最多差 " + fnum(c.max, 1) + "（" + c.first + " ~ " + c.last + "）</p>" : "")
      + '</div><div><div class="seg ldr-rg" role="group" aria-label="看哪一项">'
      + Object.keys(CALC).map(function (k) { return '<button type="button" data-calc="' + k + '" aria-pressed="' + (k === det.calc) + '">' + CALC[k][0] + "</button>"; }).join("")
      + '</div><p class="ldr-lg" id="ldr-lg"></p><div class="ldr-ch" id="ldr-c3" aria-hidden="true"></div><p class="ldr-sum" id="ldr-s3"></p></div></div>' + from + "</section>";
  }
  function pickCalc() {
    [].forEach.call(det.el.querySelectorAll("[data-calc]"), function (b) { b.setAttribute("aria-pressed", b.getAttribute("data-calc") === det.calc ? "true" : "false"); });
    drawCalc();
    say("看：" + CALC[det.calc][0]);
  }
  function drawCalc() {
    var r = det.code && IDX.rows[det.code], d = r && D[r.src_g][r.src], box = $("ldr-c3");
    if (!box || !d.calc) return;
    var s0 = rangeStart(d.v.length), dates = BASE.cal.slice(d.i0 + s0, d.i0 + d.v.length), k = CALC[det.calc], f = calcFmt(det.calc);
    var ss = k[1].map(function (x) { return { name: x[1], v: d.calc.s[x[0]].slice(s0) }; });
    $("ldr-lg").innerHTML = ss.map(function (s, i) { return '<span class="ldr-nb"><i class="ldr-k' + i + '"></i>' + s.name + "</span>"; }).join("");
    $("ldr-s3").innerHTML = ss.map(function (s) {
      var lo = null, hi = null, last = null;
      s.v.forEach(function (x) { if (x == null) return; if (lo == null || x < lo) lo = x; if (hi == null || x > hi) hi = x; last = x; });
      return '<span class="ldr-nb">' + (ss.length > 1 ? s.name + " " : "") + "最高 " + f(hi) + "，最低 " + f(lo) + "，最后 " + f(last) + "</span>";
    }).join("");
    var tok = det.tok, code = det.code, what = det.calc, cur = function () { return tok === det.tok && code === det.code && what === det.calc; };
    withEc(function (E) {
      if (!cur()) return;
      var c = colors(), old = E.getInstanceByDom(box);
      if (old) { det.charts = det.charts.filter(function (x) { return x !== old; }); old.dispose(); }
      sizeOf(box);
      var ch = E.init(box, null, { renderer: "canvas" }), o = baseOpt(), col = [tk("--c-wa") || c.ink, tk("--c-ew") || tk("--line-b")], wd = +tk("--w-sub") || 1.5;   // 图的颜色单独一组令牌（--c-*），没有这组的旧版样式退回原来的两条线色；第二条粗一档，不只靠颜色分
      det.charts.push(ch);
      o.grid = [{ left: zz(64), right: 16, top: 12, bottom: zz(28) }];
      o.xAxis = [axisX(dates, 0, true)];
      o.yAxis = [axisY(0, f)];
      o.tooltip.formatter = function (ps) { var i = ps[0].dataIndex; return dates[i] + ss.map(function (s) { return "<br>" + s.name + " " + f(s.v[i]); }).join(""); };
      o.series = ss.map(function (s, i) { return { type: "line", name: s.name, data: s.v, showSymbol: false, connectNulls: false, step: what === "loan" ? "end" : false, lineStyle: { width: lw(i ? wd + 1 : wd), color: col[i] }, itemStyle: { color: col[i] } }; });
      if (what === "spread" || what === "loan") o.series[0].markLine = { silent: true, symbol: "none", label: { show: false }, lineStyle: { color: c.band, type: "dashed", width: 1 }, data: [{ yAxis: 0 }] };
      o.dataZoom = [zoomed("ldr-c3", { type: "inside", zoomOnMouseWheel: "ctrl", moveOnMouseMove: true, moveOnMouseWheel: false })];
      ch.setOption(o);
    }, function () {
      if (!cur()) return;
      box.innerHTML = ""; box.style.height = "auto";
      ss.forEach(function (s, i) { var e = el("div", "ldr-k" + i + "s"); box.appendChild(e); svgLine(e, s.v, { h: 110 }); });
    });
  }
  function clusterHtml(d) {
    var cl = (d && d.clusters) || [];
    if (!cl.length) return "";
    return '<section class="ldr-s"><h5>同簇指标<span class="ldr-h4s">分档序列的相关系数绝对值 ≥ 0.7</span></h5><ul class="ldr-cl">'
      + cl.slice(0, 8).map(function (x) {
        return '<li><a href="#lib/' + esc(x[0]) + '" data-go-code="' + esc(x[0]) + '"><span class="lc-c">' + esc(x[0]) + "</span>" + esc(nameOf(x[0]))
          + '</a><span class="num">' + fnum(x[1], 2, true) + "</span></li>";
      }).join("") + "</ul></section>";
  }

  // 每次重画领一个令牌，数据回来时令牌已经过时（期间又换了指标、持有期或标的，包括 A → B → A 连按）就不再写入（12-09 L6）
  function paintIndex() { var l = visibleCodes(), i = l.indexOf(det.code); $("ldr-i").textContent = i >= 0 ? (i + 1) + " / " + l.length : ""; }
  function render(code) {
    var c = byCode[code], r = IDX ? IDX.rows[code] : null;
    var tok = det.tok = (det.tok || 0) + 1;
    var isCur = function () { return tok === det.tok && det.code === code; };
    disposeCharts();
    det.z = {};
    $("ldr-t").innerHTML = '<span class="sr">' + esc(nameOf(code)) + '</span><span class="lc-c">' + esc(code) + "</span> " + esc(["data-dim", "data-l1"].map(function (a) { return c.getAttribute(a); }).concat(c.querySelector(".lc-g").textContent).join(" · "));
    $("ldr-int").textContent = "";
    paintIndex();
    $("ldr-b").innerHTML = '<div class="ldr-load" id="ldr-load"><p class="ldr-sk"></p><p class="ldr-sk"></p><p class="ldr-sk"></p></div>';
    var fail = function () {
      if (!isCur()) return;
      $("ldr-load").innerHTML = '<p class="ldr-err">' + icon("alert") + '<span>详情数据没有加载成功</span><button type="button" class="lb-clr" id="ldr-retry">重试</button></p>';
      $("ldr-retry").addEventListener("click", function () {
        rowLink(c).focus({ preventScroll: true });   // 重画会删掉「重试」按钮：焦点先放回这一行，不掉到页面最前（12-09 复核 B）
        render(code);
      });
      say("详情数据没有加载成功，可以点「重试」");
    };
    if (!IDX) { withIdx(function () { if (isCur()) render(code); }, fail); return; }   // L5：索引没加载成功也给「重试」
    withGroup(r.g, function () {
      withGroup(r.src_g, function () {
        withBase(function () { if (isCur()) fill(code, r, D[r.g][code], D[r.src_g][r.src]); }, fail);
      }, fail);
    }, fail);
  }
  function fill(code, r, meta, d) {
    var f = r.f ? r.f[key()] : null, has = r.s !== "pending" && d && d.v, res = has && d.res ? d.res[S.t][S.h] : null, L = "", M = "";
    $("ldr-int").textContent = r.s === "pending" ? "待接入：" + (meta.note || "") : r.s === "fetching" ? "补抓中：" + (meta.note || "") : interp(r, f);
    if (has) {
      L = '<section class="ldr-s" id="ldr-f1"><h5>' + fullName() + (d.inv ? "净利润 ÷ 总市值与分位走势" : "读数与分位走势") + '<span class="ldr-h4s" id="ldr-ra"></span>' + fullBtn("ldr-f1", "读数与分位走势") + "</h5>"
        + rangeSeg()
        + '<div class="ldr-ch" id="ldr-c1" aria-hidden="true"></div><p class="ldr-sum" id="ldr-s1"></p></section>';
      if (d.res && f && f[0] != null) {
        L += '<section class="ldr-s" id="ldr-f2"><h5>' + fullName() + esc(IDX.targets[S.t]) + "：读数在「" + esc(r.labels[f[0]]) + "」档的日子" + fullBtn("ldr-f2", "同档的日子") + "</h5>" + rangeSeg("fs-only")
          + '<div class="ldr-ch ldr-ch2" id="ldr-c2" aria-hidden="true"></div><p class="ldr-sum" id="ldr-s2"></p></section>';
      }
      if (d.res) {
        M = '<section class="ldr-s"><h5>各档之后 ' + S.h + " 日" + esc(IDX.targets[S.t]) + "上涨的概率"
          + '<span class="ldr-h4s">点 = 上涨概率，横线 = 95% 区间，空心 = 事件少于 ' + IDX.min_ep + ' 次，竖虚线 = 全部日子</span></h5>'
          + tableHtml(res, f ? f[0] : null, r.labels) + "</section>";
      } else if (r.no_eval) M = '<section class="ldr-s"><h5>历史证据</h5><p class="ldr-sum">这类水平值（累计线、家数）不做分档统计，与旧看板相同</p></section>';
    }
    var part = function (k, x) { return x ? '<div class="ldr-' + k + '">' + x + "</div>" : ""; };
    $("ldr-b").innerHTML = part("l", L) + part("m", M) + part("e", res ? evidenceHtml(code, meta, d, res, f ? f[6] : null) : "") + part("k", has ? clusterHtml(d) : "") + part("f", (has ? calcHtml(d) : "") + formulaHtml(meta, d || {}));
    if (has) drawCharts(code, r, d, f);
    det.el.style.minHeight = "";
    det.h = det.el.offsetHeight;
  }

  // ---------------------------------------------------------------- 详情里的图
  var cs = getComputedStyle(doc);
  function tk(n) { return cs.getPropertyValue(n).trim(); }
  var C = null;
  function colors() {
    if (!C) C = { ink: tk("--ink"), ink2: tk("--ink-2"), ink3: tk("--ink-3"), line: tk("--line"), line2: tk("--line-2"), surface: tk("--surface"),
      raised: tk("--raised"), band: tk("--band"), track: tk("--track"), up: tk("--up"), dn: tk("--dn"), font: tk("--font"), main: tk("--main"), bg: tk("--bg") };
    return C;
  }
  // 令牌色加透明度（Canvas 不认 color-mix()，同 charts.js 的 alpha）
  function alpha(hex, a) {
    var h = (hex || "").replace("#", "");
    if (h.length === 3) h = h.replace(/./g, "$&$&");
    if (!/^[0-9a-f]{6}$/i.test(h)) return hex;
    return "rgba(" + parseInt(h.slice(0, 2), 16) + "," + parseInt(h.slice(2, 4), 16) + "," + parseInt(h.slice(4, 6), 16) + "," + a + ")";
  }
  function tipBox() {
    var c = colors();
    return { backgroundColor: c.raised, borderColor: alpha(c.main, 0.45), borderWidth: 1, textStyle: { color: c.ink, fontSize: zz(12) }, confine: true,
      extraCssText: "box-shadow: 0 0 12px " + alpha(c.main, 0.18) + ", 0 6px 18px " + alpha(c.bg, 0.55) + "; border-radius: 6px;" };
  }
  var ecState = 0, ecQ = [];
  function withEc(cb, fail) {
    if (noEc || ecState < 0) { fail(); return; }
    if (window.echarts) { ecState = 2; cb(window.echarts); return; }
    ecQ.push([cb, fail]);
    if (ecState === 1) return;
    ecState = 1;
    loadJs(appJs.getAttribute("data-ec"), function () {
      ecState = window.echarts ? 2 : -1;
      var q = ecQ; ecQ = [];
      q.forEach(function (x) { if (ecState === 2) x[0](window.echarts); else x[1](); });
    }, function () {
      ecState = -1;
      var q = ecQ; ecQ = [];
      q.forEach(function (x) { x[1](); });
    });
  }
  function disposeCharts() { det.charts.forEach(function (c) { try { c.dispose(); } catch (e) { /* 已释放 */ } }); det.charts = []; }
  function rangeStart(n) {
    if (det.range === "1y") return Math.max(0, n - 250);
    if (det.range === "5y") return Math.max(0, n - 1260);
    return 0;
  }
  function zoomRange() {
    var bs = det.el.querySelectorAll("[data-range]");
    [].forEach.call(bs, function (b) { b.setAttribute("aria-pressed", b.getAttribute("data-range") === det.range ? "true" : "false"); });
    if (det.code) {
      var r = IDX.rows[det.code], d = D[r.src_g][r.src];
      var f = r.f ? r.f[key()] : null;
      disposeCharts();
      det.z = {};
      drawCharts(det.code, r, d, f);
    }
    say("区间：" + { all: "全部", "5y": "近 5 年", "1y": "近 1 年" }[det.range]);
  }
  // 放大、关掉、放大时窗口变了：按新的大小重画，拖动缩放过的位置留着
  function redraw() {
    var r = det.code && IDX && IDX.rows[det.code], d = r && D[r.src_g] && D[r.src_g][r.src];
    if (!d || !d.v || !$("ldr-c1")) return;
    keepZoom();
    disposeCharts();
    drawCharts(det.code, r, d, r.f ? r.f[key()] : null);
  }
  function keepZoom() {
    det.z = {};
    det.charts.forEach(function (c) { var o = c.getOption(), q = o && o.dataZoom && o.dataZoom[0]; if (q) det.z[c.getDom().id] = [q.start, q.end]; });
  }
  function zoomed(id, q) { var w = det.z && det.z[id]; if (w) { q.start = w[0]; q.end = w[1]; } return q; }
  // 放大时字号、留白放大、线放粗；平时都是 1
  function sizeOf(box) {
    var on = !!box.closest(".is-full"), v = on ? window.msView() : [0, 0];
    zf = !on || v[0] <= 700 || v[1] < 560 ? 1 : v[0] >= 1500 && v[1] >= 780 ? 1.45 : 1.2;
    return on;
  }
  var zf = 1;
  function zz(n) { return Math.round(n * zf); }
  function lw(n) { return zf > 1 ? n * 1.3 : n; }
  function summary(dates, v, unit, labels) {
    var lo = Infinity, hi = -Infinity, il = -1, ih = -1, last = null, id = -1;
    v.forEach(function (x, i) { if (x == null) return; if (x < lo) { lo = x; il = i; } if (x > hi) { hi = x; ih = i; } last = x; id = i; });
    if (id < 0) return "";
    return [["最高", hi, ih], ["最低", lo, il], ["最后", last, id]].map(function (x) {
      return '<span class="ldr-nb">' + x[0] + " " + esc(fmtV(unit, x[1], labels)) + "（" + dates[x[2]] + "）</span>";
    }).join("");
  }
  // 微盘PE：图上画 1 ÷ 市盈率（净利润 ÷ 总市值）。利润由盈转亏时市盈率从正几百翻到负几百，倒过来就是连续的（同 mstate/pct.py 的 earn_yield）
  function earnYield(v) { return v.map(function (x) { return x ? 1 / x : null; }); }
  function drawCharts(code, r, d, f) {
    var cal = BASE.cal, i0 = d.i0, n = d.v.length;
    var s0 = rangeStart(n);
    var dates = cal.slice(i0 + s0, i0 + n), v = d.v.slice(s0), p = (d.p || []).slice(s0), b = (d.b || []).slice(s0);
    var close = (BASE.close[S.t] || []).slice(i0 + s0, i0 + n);
    var kNow = f ? f[0] : null;
    var unit = r.unit, labels = r.labels;
    $("ldr-ra").textContent = dates.length ? dates[0] + " ~ " + dates[dates.length - 1] : "";
    var vd = d.inv ? earnYield(v) : v;
    $("ldr-s1").innerHTML = d.inv ? summary(dates, vd, "ey", labels) + '<span class="ldr-nb">市盈率 ' + esc(fmtV(unit, v[v.length - 1], labels)) + "</span>" : summary(dates, v, unit, labels);
    var same = 0;
    b.forEach(function (x) { if (x === kNow) same++; });
    if ($("ldr-s2")) $("ldr-s2").textContent = kNow == null ? "" : "区间内读数在这一档的有 " + same + " 天（点），线为" + IDX.targets[S.t] + "收盘";
    // 图表库第一次加载期间又换了指标：旧指标的回调不再画（12-09 复核 B：原来会画进新指标的图框、和新图的配置合在一起）
    var tk = det.tok, cur = function () { return tk === det.tok && det.code === code; };
    withEc(function (E) { if (cur()) ecCharts(E, dates, v, vd, p, b, close, kNow, unit, labels, d, r); },
      function () { if (!cur()) return; det.el.classList.add("no-ec"); svgCharts(dates, vd, p, b, close, kNow, r.kind === "value" && unit === "share"); });
    drawCalc();
  }
  function baseOpt() {
    var c = colors();
    return { animation: false, backgroundColor: "transparent", textStyle: { fontFamily: c.font, color: c.ink2, fontSize: zz(12) },
      aria: { enabled: false }, tooltip: Object.assign({ trigger: "axis", axisPointer: { type: "line", lineStyle: { color: c.main }, link: [{ xAxisIndex: "all" }] } }, tipBox()) };
  }
  function axisX(dates, gi, show) {
    var c = colors();
    return { type: "category", data: dates, gridIndex: gi, boundaryGap: false, axisLine: { lineStyle: { color: c.line2 } }, axisTick: { show: false },
      axisLabel: { show: show, color: c.ink3, fontSize: zz(12), hideOverlap: true, formatter: function (s) { return s.slice(0, 7); } }, splitLine: { show: false } };
  }
  function axisY(gi, fmt, extra) {
    var c = colors(), o = { type: "value", gridIndex: gi, scale: true, splitNumber: zf > 1 ? 6 : 3, axisLabel: { color: c.ink3, fontSize: zz(12), formatter: fmt },
      splitLine: { lineStyle: { color: c.line } }, axisLine: { show: false } };
    for (var k in extra || {}) o[k] = extra[k];
    return o;
  }
  function ecCharts(E, dates, v, vd, p, b, close, kNow, unit, labels, d, r) {
    var c = colors();
    ["ldr-c1", "ldr-c2"].forEach(function (id) { var x = $(id), o = x && E.getInstanceByDom(x); if (o) o.dispose(); });   // 同一个图框上不留旧实例

    var hasP = r.kind === "pct" && p.length;
    // 读数本身就是 0–1 的指标（直接按读数分档的那几个，如股债性价比）：纵轴固定 0–100%，不让图表库自动放到 120%（12-10 会议：「实际上这个上限是百分百的」）
    var cap01 = r.kind === "value" && unit === "share";
    // 图 1：读数（上）与分位（下），十字线联动；分位档用淡灰分层
    var box1 = $("ldr-c1");
    if (box1) {
      var on1 = sizeOf(box1), H1 = hasP ? 300 : 200;
      box1.style.height = on1 ? "" : H1 + "px";   // 放大时由样式撑满
      if (on1) H1 = Math.max(box1.clientHeight, 180);
      var h2 = on1 ? Math.max(60, Math.round(H1 * 0.27)) : 80;   // 分位那一格的高度
      var ch = E.init(box1, null, { renderer: "canvas" });
      det.charts.push(ch);
      var o = baseOpt();
      var vf = function (x) { return fmtV(unit, x, labels); };
      o.grid = hasP ? [{ left: zz(64), right: 16, top: 12, height: H1 - h2 - 42 - zz(28) }, { left: zz(64), right: 16, top: H1 - h2 - zz(28), height: h2 }] : [{ left: zz(64), right: 16, top: 12, bottom: zz(28) }];
      o.xAxis = hasP ? [axisX(dates, 0, false), axisX(dates, 1, true)] : [axisX(dates, 0, true)];
      var pctAx = function (x) { return Math.round(x * 100) + "%"; };
      var yf = d.inv ? function (x) { return fpct(x, 1); } : vf;
      o.yAxis = hasP ? [axisY(0, yf), axisY(1, pctAx, { min: 0, max: 1, scale: false, interval: 0.2 })] :
        [cap01 ? axisY(0, pctAx, { min: 0, max: 1, scale: false, interval: 0.2 }) : axisY(0, vf)];
      o.tooltip.formatter = function (ps) {
        var i = ps[0].dataIndex, s = dates[i] + (d.inv ? "<br>净利润 ÷ 总市值 " + fpct(vd[i], 2) : "") + "<br>" + (d.inv ? "市盈率 " : "读数 ") + vf(v[i]);
        if (hasP) s += "<br>分位 " + fpct(p[i], 1);
        if (b[i] != null && labels) s += "<br>档 " + esc(labels[b[i]]);
        return s;
      };
      // 读数是这张图的主线：同时间线的加权全A，浅色线芯加冰蓝外晕、线下渐隐面积；分位线不加
      o.series = [{ type: "line", data: vd, xAxisIndex: 0, yAxisIndex: 0, showSymbol: false, connectNulls: false,
        lineStyle: { width: lw(1.3), color: c.ink, shadowBlur: 8, shadowColor: alpha(c.main, 0.6) },
        areaStyle: { origin: "start", color: new E.graphic.LinearGradient(0, 0, 0, 1, [{ offset: 0, color: alpha(c.main, 0.18) }, { offset: 1, color: alpha(c.main, 0) }]) },
        step: unit === "label" ? "end" : false }];
      if (d.inv) o.series[0].markLine = { silent: true, symbol: "none", label: { show: false }, lineStyle: { color: c.ink3, type: "dashed", width: 1 }, data: [{ yAxis: 0 }] };   // 0 线以下 = 合计亏损
      if (hasP) {
        var edges = [0, 0.05, 0.2, 0.4, 0.6, 0.8, 0.95, 1];
        var areas = [];
        for (var k = 0; k < 7; k++) areas.push([{ yAxis: edges[k], itemStyle: { color: k % 2 ? "transparent" : c.track } }, { yAxis: edges[k + 1] }]);
        o.series.push({ type: "line", data: p, xAxisIndex: 1, yAxisIndex: 1, showSymbol: false, lineStyle: { width: lw(1.2), color: c.ink2 }, connectNulls: false,
          markArea: { silent: true, data: areas }, markLine: { silent: true, symbol: "none", label: { show: false }, lineStyle: { color: c.band, type: "dashed", width: 1 },
            data: [{ yAxis: 0.05 }, { yAxis: 0.95 }] } });
      }
      o.dataZoom = [zoomed("ldr-c1", { type: "inside", xAxisIndex: hasP ? [0, 1] : [0], zoomOnMouseWheel: "ctrl", moveOnMouseMove: true, moveOnMouseWheel: false })];
      ch.setOption(o);
    }
    // 图 2：标的收盘，读数在当前这一档的日子打点
    var box2 = $("ldr-c2");
    if (box2) {
      sizeOf(box2);
      var ch2 = E.init(box2, null, { renderer: "canvas" });
      det.charts.push(ch2);
      var o2 = baseOpt();
      o2.grid = [{ left: zz(64), right: 16, top: 12, bottom: zz(28) }];
      o2.xAxis = [axisX(dates, 0, true)];
      o2.yAxis = [axisY(0, function (x) { return Math.round(x); })];
      var pts = close.map(function (x, i) { return b[i] === kNow ? x : null; });
      o2.tooltip.formatter = function (ps) { var i = ps[0].dataIndex; return dates[i] + "<br>" + esc(IDX.targets[S.t]) + " " + fnum(close[i], 1) + (b[i] === kNow ? "<br>读数在这一档" : ""); };
      o2.series = [{ type: "line", data: close, showSymbol: false, lineStyle: { width: lw(1.2), color: c.ink2 } },
        { type: "scatter", data: pts, symbolSize: zz(4), itemStyle: { color: c.ink }, silent: true }];
      o2.dataZoom = [zoomed("ldr-c2", { type: "inside", zoomOnMouseWheel: "ctrl", moveOnMouseMove: true, moveOnMouseWheel: false })];
      ch2.setOption(o2);
    }
  }
  // 静态退路：一条 SVG 折线（缺数据处断开）+ 同档日的点；表格照常显示
  function svgLine(box, vals, opt) {
    var w = Math.max(box.clientWidth || 480, 240), h = opt.h || 140, pad = 6;
    var ok = vals.filter(function (x) { return x != null; });
    if (ok.length < 2) { box.innerHTML = ""; return; }
    var a = opt.lo != null ? opt.lo : Math.min.apply(null, ok), b = opt.hi != null ? opt.hi : Math.max.apply(null, ok);
    if (b - a < 1e-12) { a -= 1; b += 1; }
    var X = function (i) { return pad + i / (vals.length - 1) * (w - 2 * pad); }, Y = function (x) { return pad + (1 - (x - a) / (b - a)) * (h - 2 * pad); };
    var segs = [], cur = [];
    vals.forEach(function (x, i) { if (x == null) { if (cur.length) segs.push(cur); cur = []; } else cur.push(X(i).toFixed(1) + "," + Y(x).toFixed(1)); });
    if (cur.length) segs.push(cur);
    var s = segs.filter(function (g) { return g.length > 1; }).map(function (g) { return '<polyline class="sp-l" points="' + g.join(" ") + '"/>'; }).join("");
    (opt.lines || []).forEach(function (t) { s = '<line class="sp-t" x1="' + pad + '" x2="' + (w - pad) + '" y1="' + Y(t).toFixed(1) + '" y2="' + Y(t).toFixed(1) + '"/>' + s; });
    if (opt.dots) opt.dots.forEach(function (on, i) { if (on && vals[i] != null) s += '<circle class="sp-d" cx="' + X(i).toFixed(1) + '" cy="' + Y(vals[i]).toFixed(1) + '" r="1.6"/>'; });
    box.innerHTML = '<svg class="spark ldr-svg" viewBox="0 0 ' + w + " " + h + '" width="100%" height="' + h + '" aria-hidden="true" focusable="false">' + s + "</svg>";
  }
  function svgCharts(dates, v, p, b, close, kNow, cap01) {   // cap01：读数本身是 0–1 的，纵轴固定 0–100%（同 ecCharts）
    var b1 = $("ldr-c1"), b2 = $("ldr-c2");
    if (b1) { b1.style.height = "auto"; svgLine(b1, v, cap01 ? { h: 140, lo: 0, hi: 1 } : { h: 140 }); if (p.length) { var pd = el("div"); b1.appendChild(pd); svgLine(pd, p, { h: 60, lo: 0, hi: 1, lines: [0.05, 0.95] }); } }
    if (b2) { b2.style.height = "auto"; svgLine(b2, close, { h: 120, dots: b.map(function (x) { return x === kNow; }) }); }
  }
  var rz = 0;
  window.addEventListener("resize", function () {
    clearTimeout(rz);
    rz = setTimeout(function () { if (isFull() && active()) redraw(); else det.charts.forEach(function (c) { c.resize(); }); }, 120);
  });
  window.addEventListener("ms:full", function (e) { if (det.el && det.el.contains(e.detail.el)) redraw(); });

  // ---------------------------------------------------------------- 路由：#lib/编号 展开那一行；#lib-g-二级 切到按二级并跳过去；其他地址收起
  function fromHash(back) {
    var h = "";
    try { h = decodeURIComponent(location.hash.slice(1)); } catch (e) { h = ""; }
    var m = /^lib\/((?:MS|OS)-\d{2}-\d{2})$/.exec(h), g = /^lib-g-((?:MS|OS)-\d{2})$/.exec(h);
    if (m && byCode[m[1]]) { withIdx(function () {}); if (det.code !== m[1]) open(m[1], { focus: true }); return; }
    if (g && secBy[g[1]]) { jump(g[1]); return; }
    close(back && active(), back);
  }
  var popped = false;   // 浏览器的后退 / 前进（app.js 在历史记录里记了滚动位置）；点链接换地址的不算
  window.addEventListener("popstate", function (e) { popped = !!(e.state && typeof e.state.y === "number"); });
  window.addEventListener("hashchange", function () { fromHash(popped); popped = false; if (active()) { writeUrl(); withIdx(function () {}); } });   // 后退回来时地址里的筛选可能是旧的：写成正在用的

  // ---------------------------------------------------------------- 目录：切到按二级分组，跳到那一组，组头亮一下（减弱动效时不闪）；目录按钮上写着现在翻到哪一组
  function jump(g) {
    close(false);
    if (S.sort !== "g") { S.sort = "g"; setSeg("sort", "g"); arrange(); }
    if (filtering() && !rowsG.some(function (c) { return c.getAttribute("data-g") === g && match(c); })) { S.q = S.dim = S.l1 = S.only = ""; S.star = "0"; syncControls(); }
    applyFilters(false);
    var h = $("lib-g-" + g);
    window.scrollBy(0, h.getBoundingClientRect().top - stuck() - 4);
    h.focus({ preventScroll: true });
    h.classList.remove("is-flash"); void h.offsetWidth; h.classList.add("is-flash");
    pick();
  }
  dir.addEventListener("click", function (e) {
    var a = e.target.closest("a[data-g]");
    if (!a || plain(e)) return;
    e.preventDefault();
    if (a.classList.contains("is-empty")) return;
    dirBox.open = false;
    if (history.pushState) history.pushState(null, "", location.pathname + location.search + a.getAttribute("href"));
    jump(a.getAttribute("data-g"));
  });
  document.addEventListener("click", function (e) { if (dirBox.open && !dir.contains(e.target)) dirBox.open = false; });
  dir.addEventListener("keydown", function (e) { if (e.key === "Escape" && dirBox.open) { dirBox.open = false; dir.querySelector("summary").focus(); } });
  dirBox.addEventListener("toggle", function () { if (dirBox.open) { var a = dir.querySelector("a[aria-current]"); if (a) a.scrollIntoView({ block: "nearest" }); } });
  var links = by(all("a[data-g]", dir), "data-g"), here = null, ticking = false;
  function pick() {
    if (!active()) return;
    var g = null, line = stuck() + 24;
    if (S.sort === "g") for (var i = 0; i < secs.length; i++) {
      if (secs[i].hidden) continue;
      if (secs[i].getBoundingClientRect().top > line) break;
      g = secs[i].getAttribute("data-g");
    }
    if (g === here) return;
    if (here) links[here].removeAttribute("aria-current");
    here = g;
    if (g) links[g].setAttribute("aria-current", "true");
    $("lib-here").textContent = g ? links[g].querySelector(".lb-ot").textContent : "";
  }
  function soon() {
    if (ticking || S.sort !== "g") return;
    ticking = true;
    requestAnimationFrame(function () { ticking = false; pick(); });
  }
  window.addEventListener("scroll", soon, { passive: true });
  window.addEventListener("resize", soon);

  // 列名吸在工具条下面、行滚到时停在它们下面：量出两层的高度写进 --lb-th、--lb-hh
  if (window.ResizeObserver) {
    var ro = new ResizeObserver(function () {
      view.style.setProperty("--lb-th", tools.offsetHeight + "px");
      view.style.setProperty("--lb-hh", lh.offsetHeight + "px");
    });
    ro.observe(tools); ro.observe(lh);
  }

  // ---------------------------------------------------------------- 起步
  cards.forEach(function (c) { rowLink(c).setAttribute("aria-expanded", "false"); });
  syncControls();
  arrange();
  if (S.h !== DEF.h || S.t !== DEF.t || filtering()) withIdx(function () { paintAll(); applyFilters(false); }, function () {
    // 地址里带了持有期、标的或筛选，但切换数据没加载成功：按钮退回清单上画着的默认值，搜索词等照常生效（12-09 复核 B）
    var chg = S.h !== drawn.h || S.t !== drawn.t;
    S.h = drawn.h; S.t = drawn.t;
    if (S.only === "hot") S.only = "";
    S.star = "0";
    syncControls(); applyFilters(false);
    if (chg) say(IDX_FAIL + "，清单上是默认持有期和标的的数");
  });
  else applyFilters(false);
  if (active()) withIdx(function () {});
  window.MSLib = { open: function (code) { open(code, { focus: true }); } };
  fromHash(false);
})();
