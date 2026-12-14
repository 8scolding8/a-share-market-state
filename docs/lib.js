/* 三级指标页：搜索、筛选、持有期和标的切换、分位地图和卡片的键盘操作、详情抽屉。
   卡片由生成器写进 HTML，没有这段脚本时照样能读（每张卡片的公式可展开）。ES2017，无依赖。
   数据：lib-index.js（切换用的短事实，进到本页时加载）、lib/_base.js 和 lib/<二级>.js（点开抽屉时加载）。
   图：抽屉里的三张图用已内置的 ECharts（与历史时间线同一份，按需加载）；?static=1、强制颜色模式或加载失败时画简单的 SVG，表格始终直接显示。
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
  var cards = [].slice.call(view.querySelectorAll(".lc"));
  var byCode = Object.create(null);
  cards.forEach(function (c) { byCode[c.getAttribute("data-code")] = c; });
  var squares = [].slice.call(view.querySelectorAll(".pm-s[data-code]"));
  var sqBy = Object.create(null);
  squares.forEach(function (s) { sqBy[s.getAttribute("data-code")] = s; });
  var heads = [].slice.call(view.querySelectorAll(".lb-g"));
  var l1Blocks = [].slice.call(view.querySelectorAll(".lb-l1"));
  var reduce = !!(window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches);
  var noEc = /[?&]static=1(&|$)/.test(location.search) || !!(window.matchMedia && window.matchMedia("(forced-colors: active)").matches) || !appJs;

  // ---------------------------------------------------------------- 小工具
  function $(id) { return document.getElementById(id); }
  function el(tag, cls, text) { var e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; }
  function minus(s) { return s.replace(/-/g, "−"); }
  function fpct(x, d, sign) {
    if (x == null || isNaN(x)) return "—";
    if (Math.abs(x * 100) < 0.5 * Math.pow(10, -d)) { x = 0; sign = false; }
    var s = (x * 100).toFixed(d) + "%";
    return minus(sign && x > 0 ? "+" + s : s);
  }
  function fnum(x, d, sign) {
    if (x == null || isNaN(x)) return "—";
    if (Math.abs(x) < 0.5 * Math.pow(10, -d)) { x = 0; sign = false; }
    var s = x.toFixed(d);
    return minus(sign && x > 0 ? "+" + s : s);
  }
  function labKeys(labels) { return labels && labels.length === 2 ? [0, 1] : labels && labels.length === 3 ? [-1, 0, 1] : null; }
  // 与 lib_payload.fmt_value 同一套写法
  function fmtV(unit, x, labels) {
    if (x == null || isNaN(x)) return "—";
    if (unit === "label") { var ks = labKeys(labels), i = ks ? ks.indexOf(Math.round(x)) : -1; return i >= 0 ? labels[i] : fnum(x, 0); }
    if (unit === "frac6") return Math.round(x * 6) + "/6";
    if (unit === "frac8") return Math.round(x * 8) + "/8";
    if (unit === "share" || unit === "vol") return fpct(x, 1);
    if (unit === "ret") return fpct(x, 2, true);
    if (unit === "pctnum") return fnum(x, 2, true) + "%";
    if (unit === "corr" || unit === "mult") return fnum(x, 2);
    if (unit === "yuan") return fnum(x / 1e8, 1, x < 0) + " 亿元";
    if (unit === "yi") return fnum(x, 1, x < 0) + " 亿";
    if (unit === "count") return String(Math.round(x));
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
  // 导览、提示、「更多」菜单开着时，Esc 先关它们，不连抽屉一起关（12-09 复核 B）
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
  // 卡片切换数据（lib-index.js）加载失败时走 fail（12-09 L5：原来不传失败回调，抽屉骨架条一直在扫、几个筛选静默失效）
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
  var S = { q: "", h: "20", t: "WA", dim: "", l1: "", star: "0", only: "", dens: "std" };
  var KEYS = { q: "lq", h: "lh", t: "lt", dim: "ld", l1: "l1", star: "ls", only: "lo", dens: "lz" };
  var DEF = { q: "", h: "20", t: "WA", dim: "", l1: "", star: "0", only: "", dens: "std" };
  var drawn = { h: DEF.h, t: DEF.t };   // 卡片上现在画的是哪个持有期、标的（生成器按默认画）；加载失败时按钮退回这里（12-09 复核 B）
  var OK = { h: { 5: 1, 20: 1, 60: 1 }, t: { WA: 1, EW: 1 }, dim: { "": 1, "市场状态": 1, "超跌反弹": 1 }, star: { 0: 1, 1: 1, 2: 1, 3: 1 },
    only: { "": 1, hot: 1, strong: 1, sub: 1, pending: 1 }, dens: { std: 1, cmp: 1 } };
  (function readUrl() {
    var u;
    try { u = new URLSearchParams(location.search); } catch (e) { return; }
    Object.keys(KEYS).forEach(function (k) {
      var v = u.get(KEYS[k]);
      if (v == null) return;
      if (OK[k] && !OK[k][v]) return;   // 不合法的参数按默认显示
      S[k] = v.slice(0, 40);
    });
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

  // ---------------------------------------------------------------- 卡片上的短事实：持有期、标的切换时原位更新，位置不动
  function factText(f) {
    if (!f || f[0] == null || f[1] == null) return "—";
    return S.h + "日后涨 " + f[1] + "% · 平时 " + f[2] + "% · " + f[3] + "次";
  }
  function paintCard(code) {
    var c = byCode[code], r = IDX.rows[code];
    if (!c || !r || !r.f) return;
    var f = r.f[key()], hot = f ? f[5] : 0;
    c.classList.toggle("is-hot", hot === 2);
    var ft = c.querySelector("[data-fact]");
    if (ft && !r.no_eval) ft.textContent = factText(f);
    var pp = c.querySelector(".pips");
    if (pp && f) {
      var n = f[4] || 0;
      pp.setAttribute("aria-label", "证据 " + n + " 星（共 3 星）");
      pp.title = "证据 " + n + " 星（共 3 星）· 依据见详情";
      [].forEach.call(pp.children, function (i, j) { i.classList.toggle("on", j < n); });
    }
    var tier = c.querySelector("[data-tier]");
    if (tier && f && f[0] != null && r.labels) {
      tier.classList.toggle("tier-hot", hot === 2);
      tier.classList.toggle("tier-thin", hot === 1);
      if (!tier.classList.contains("tier-v")) tier.innerHTML = esc(r.labels[f[0]]) + (hot === 1 ? '<span class="q">样本少</span>' : "");
      else { var q = tier.querySelector(".q"); if (hot === 1 && !q) tier.insertAdjacentHTML("beforeend", '<span class="q">样本少</span>'); if (hot !== 1 && q) q.remove(); }
    }
    var tags = c.querySelector(".lc-tags"), dq = tags && tags.querySelector("[data-dirq]");
    var bad = f && f[6] === "相反·存疑";
    if (bad && !dq && tags) { var t = el("span", "lb-t lb-tq", "方向存疑"); t.setAttribute("data-dirq", ""); tags.insertBefore(t, tags.querySelector(".lb-td")); }
    if (!bad && dq) dq.remove();
    var sq = sqBy[code];
    if (sq) { sq.classList.toggle("pm-hot", hot === 2); sq.classList.toggle("pm-thin", hot === 1); }
  }
  function paintKpis() {
    var k = IDX.counts[key()];
    if (!k) return;
    var set = function (name, v, s) {
      var cell = view.querySelector('.lb-kc[data-k="' + name + '"]');
      if (!cell) return;
      cell.querySelector("[data-kv]").textContent = v;
      cell.querySelector("[data-ks]").textContent = s;
    };
    set("hot", k.hot, "低端 " + k.hot_lo + " · 高端 " + k.hot_hi + " · 触发 " + (k.hot - k.hot_lo - k.hot_hi));
    var hc = view.querySelector('.lb-kc[data-k="hot"]');
    if (hc) hc.classList.toggle("is-hot", k.hot > 0);   // 与生成器同一条件（12-09）
    set("strong", k.strong, "共 " + k.n + " 个独立指标");
    // 侧栏和底部导航的 08 角标跟着持有期、标的一起变（与上面「极端档」同一个数）
    [].forEach.call(document.querySelectorAll('.nv-b[data-badge="lib"]'), function (b) {
      b.classList.toggle("is-hot", k.hot > 0);
      b.firstChild.textContent = k.hot;
      b.lastChild.textContent = "，极端档 " + k.hot + " 个";
      b.title = "极端档 " + k.hot + " 个";
    });
  }
  function paintAll() {
    drawn.h = S.h; drawn.t = S.t;
    Object.keys(IDX.rows).forEach(paintCard);
    paintKpis();
    if (drawer.code) renderDrawer(drawer.code, false);
  }

  // ---------------------------------------------------------------- 筛选（只隐藏，不打乱顺序）
  var qInput = $("lib-q"), cnt = $("lib-cnt"), l1Sel = $("lib-l1"), clr = $("lib-clr"), empty = $("lib-empty");
  var ft = $("lib-ft"), ftn = $("lib-ftn");
  if (ft) ft.addEventListener("click", function () {
    var on = ft.getAttribute("aria-expanded") !== "true";
    ft.setAttribute("aria-expanded", on ? "true" : "false");
    ft.closest(".lb-tools").classList.toggle("is-open", on);
  });
  function match(c) {
    var code = c.getAttribute("data-code");
    if (S.q) {
      var q = S.q.toLowerCase().replace(/\s+/g, "");
      var hay = (code + (c.querySelector(".lc-n") || {}).textContent).toLowerCase().replace(/\s+/g, "");
      if (hay.indexOf(q) < 0) return false;
    }
    if (S.dim && c.getAttribute("data-dim") !== S.dim) return false;
    if (S.l1 && c.getAttribute("data-l1") !== S.l1) return false;
    var st = c.getAttribute("data-st");
    if (S.only === "sub" && st !== "substitute" && st !== "partial") return false;
    if (S.only === "pending" && st !== "pending" && st !== "fetching") return false;
    if ((S.only === "hot" || S.only === "strong" || S.star !== "0") && IDX) {
      var r = IDX.rows[code], f = r && r.f && r.f[key()];
      if (!f) return false;
      if (S.only === "hot" && f[5] !== 2) return false;
      if (S.only === "strong" && (f[4] || 0) < 2) return false;
      if ((f[4] || 0) < +S.star) return false;
    }
    return true;
  }
  function applyFilters(announce) {
    if ((S.only === "hot" || S.only === "strong" || S.star !== "0") && !IDX) {
      withIdx(function () { applyFilters(announce); }, function () {   // 这几个筛选要用卡片切换数据；没加载成功就撤回，并说一声
        S.only = ""; S.star = "0"; syncControls(); applyFilters(false); say(IDX_FAIL + "，这个筛选暂时用不了");
      });
      return;
    }
    var n = 0, byG = Object.create(null);
    cards.forEach(function (c) {
      var on = match(c);
      c.hidden = !on;
      var g = c.getAttribute("data-g");
      byG[g] = (byG[g] || 0) + (on ? 1 : 0);
      if (on) n++;
      var sq = sqBy[c.getAttribute("data-code")];
      if (sq) sq.classList.toggle("pm-off", !on);
    });
    // 组头的个数：筛选时写「剩几 / 共几 个」，不筛选时恢复生成器写的原文；一个组都不剩的一级块整块藏起
    var fl = filtering();
    heads.forEach(function (h) {
      var m = byG[h.getAttribute("data-g")] || 0, gn = h.querySelector(".lb-gn");
      h.hidden = !m;
      if (!gn) return;
      if (gn.__t0 == null) gn.__t0 = gn.textContent;   // 生成器写的原文（数字和「个」之间是不换行空格），第一次改写前存下
      gn.textContent = fl && m ? m + " / " + gn.getAttribute("data-tot") + " 个" : gn.__t0;
    });
    l1Blocks.forEach(function (b) { b.hidden = !b.querySelector(".lb-g:not([hidden])"); });
    [].forEach.call(view.querySelectorAll(".lb-o a[data-g]"), function (a) {
      var g = a.getAttribute("data-g"), m = byG[g] || 0;
      a.querySelector("[data-n]").textContent = m;
      a.classList.toggle("is-empty", !m);
      // 筛掉后空的组：点了也跳不过去，标成不可用并移出 Tab 顺序（L15）
      if (m) { a.removeAttribute("aria-disabled"); a.removeAttribute("tabindex"); } else { a.setAttribute("aria-disabled", "true"); a.tabIndex = -1; }
    });
    cnt.textContent = n + " / " + cards.length;
    if (drawer && drawer.code && $("ldr-i")) {   // 抽屉开着时改筛选：「第几 / 共几」跟着变（12-09 复核 B）
      var vl = visibleCodes(), di = vl.indexOf(drawer.code);
      $("ldr-i").textContent = di >= 0 ? (di + 1) + " / " + vl.length : "";
    }
    if (ftn) {   // 手机上「筛选」按钮旁写收起的几组里有几项在起作用（L14）
      var k = (S.dim ? 1 : 0) + (S.l1 ? 1 : 0) + (S.star !== "0" ? 1 : 0);
      ftn.textContent = k ? String(k) : "";
      ft.setAttribute("aria-label", "筛选" + (k ? "，" + k + " 项起作用" : ""));
    }
    empty.hidden = n > 0;
    clr.hidden = !filtering();
    [].forEach.call(view.querySelectorAll(".lb-kb"), function (b) { b.setAttribute("aria-pressed", S.only === b.getAttribute("data-filter") ? "true" : "false"); });
    resetRove();
    writeUrl();
    if (announce) say("显示 " + n + " 个指标（共 " + cards.length + " 个）");
  }
  function setSeg(name, v) {
    var g = view.querySelector('.seg[data-ctl="' + name + '"]');
    if (!g) return;
    [].forEach.call(g.querySelectorAll("button"), function (b) { b.setAttribute("aria-pressed", b.getAttribute("data-v") === v ? "true" : "false"); });
  }
  function syncControls() {
    qInput.value = S.q;
    l1Sel.value = S.l1;
    if (l1Sel.value !== S.l1) { S.l1 = ""; l1Sel.value = ""; }   // 地址里的一级不在下拉框里：按全部显示（L15：原来下拉框空白、结果为 0）
    ["h", "t", "dim", "star", "dens"].forEach(function (k) { setSeg(k, S[k]); });
    view.classList.toggle("lib-cmp", S.dens === "cmp");
  }
  var qt = 0;
  qInput.addEventListener("input", function () {
    clearTimeout(qt);
    qt = setTimeout(function () { S.q = qInput.value.trim().slice(0, 40); applyFilters(true); }, 120);
  });
  qInput.addEventListener("keydown", function (e) {
    if (e.key === "Escape" && qInput.value) { e.stopPropagation(); qInput.value = ""; S.q = ""; applyFilters(true); }
  });
  l1Sel.addEventListener("change", function () { S.l1 = l1Sel.value; applyFilters(true); });
  [].forEach.call(view.querySelectorAll(".lb-tools .seg[data-ctl]"), function (g) {
    var name = g.getAttribute("data-ctl");
    g.addEventListener("click", function (e) {
      var b = e.target.closest("button[data-v]");
      if (!b) return;
      var v = b.getAttribute("data-v");
      if (S[name] === v) return;
      S[name] = v;
      setSeg(name, v);
      if (name === "h" || name === "t") {
        withIdx(function () { paintAll(); applyFilters(false); say((name === "h" ? "持有期改为 " + v + " 日" : "统计标的改为 " + IDX.targets[v]) + "，卡片上的数已更新"); },
          function () {   // 按下状态退回卡片上实际画着的那一组（连点几下再失败时，不退到中间某一下）
            if (S.h === drawn.h && S.t === drawn.t) return;
            S.h = drawn.h; S.t = drawn.t; setSeg("h", S.h); setSeg("t", S.t);
            say(IDX_FAIL + "，" + (name === "h" ? "持有期" : "统计标的") + "没有改");
          });
      } else if (name === "dens") {
        view.classList.toggle("lib-cmp", v === "cmp");
        writeUrl();
        say(v === "cmp" ? "紧凑显示" : "标准显示");
      } else applyFilters(true);
    });
  });
  [].forEach.call(view.querySelectorAll(".lb-kb"), function (b) {
    b.addEventListener("click", function () {
      var f = b.getAttribute("data-filter");
      S.only = S.only === f ? "" : f;
      applyFilters(true);
    });
  });
  function clearAll() {
    S.q = ""; S.dim = ""; S.l1 = ""; S.star = "0"; S.only = "";
    syncControls();
    applyFilters(true);
    qInput.focus();
  }
  clr.addEventListener("click", clearAll);
  [].forEach.call(view.querySelectorAll("[data-clear]"), function (b) { b.addEventListener("click", clearAll); });
  // 「/」聚焦搜索框（不在输入框里、本页正显示时）
  document.addEventListener("keydown", function (e) {
    if (e.key !== "/" || !active() || e.ctrlKey || e.metaKey || e.altKey) return;
    var t = e.target;
    if (t && (/^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName) || t.isContentEditable)) return;
    e.preventDefault();
    qInput.focus();
    qInput.select();
  });

  // ---------------------------------------------------------------- 键盘：分位地图、卡片网格各只占一个 Tab 停留点，方向键按位置移动，Enter 打开
  function visibleIn(list) { return list.filter(function (x) { return x.offsetParent !== null && !x.closest("[hidden]"); }); }
  function geoNext(items, cur, key) {
    var r = cur.getBoundingClientRect(), cx = r.left + r.width / 2, cy = r.top + r.height / 2, best = null, bd = Infinity;
    items.forEach(function (x) {
      if (x === cur) return;
      var q = x.getBoundingClientRect(), qx = q.left + q.width / 2, qy = q.top + q.height / 2, dy = qy - cy, dx = qx - cx;
      var ok = key === "ArrowDown" ? dy > r.height / 2 : key === "ArrowUp" ? dy < -r.height / 2 : false;
      if (!ok) return;
      var d = Math.abs(dy) * 4 + Math.abs(dx);
      if (d < bd) { bd = d; best = x; }
    });
    return best;
  }
  function rove(box, getItems) {
    function items() { return visibleIn(getItems()); }
    function reset() {
      var all = getItems(), vis = items(), cur = all.filter(function (x) { return x.tabIndex === 0 && vis.indexOf(x) >= 0; })[0] || vis[0];
      all.forEach(function (x) { x.tabIndex = x === cur ? 0 : -1; });
    }
    box.addEventListener("keydown", function (e) {
      var vis = items(), i = vis.indexOf(document.activeElement);
      if (i < 0) return;
      var j = null;
      if (e.key === "ArrowRight") j = vis[Math.min(i + 1, vis.length - 1)];
      else if (e.key === "ArrowLeft") j = vis[Math.max(i - 1, 0)];
      else if (e.key === "Home") j = vis[0];
      else if (e.key === "End") j = vis[vis.length - 1];
      else if (e.key === "ArrowDown" || e.key === "ArrowUp") j = geoNext(vis, vis[i], e.key);
      else return;
      e.preventDefault();
      if (!j) return;
      vis[i].tabIndex = -1; j.tabIndex = 0; j.focus();
    });
    box.addEventListener("focusin", function (e) {
      var all = getItems();
      if (all.indexOf(e.target) < 0) return;
      all.forEach(function (x) { x.tabIndex = x === e.target ? 0 : -1; });
    });
    reset();
    return reset;
  }
  var pmBox = view.querySelector(".pm-b"), grid = $("lib-grid");
  var resetMap = rove(pmBox, function () { return squares; });
  var cardLinks = cards.map(function (c) { return c.querySelector(".lc-a"); });
  var resetCards = rove(grid, function () { return cardLinks; });
  function resetRove() { resetMap(); resetCards(); }

  // ---------------------------------------------------------------- 详情抽屉
  var host = $("lib-drawer-host");
  var drawer = { code: null, el: null, charts: [], range: "5y", ret: null };   // 走势图默认近 5 年，可切回全部（12-09 L13）
  function visibleCodes() { return cards.filter(function (c) { return !c.hidden; }).map(function (c) { return c.getAttribute("data-code"); }); }
  function build() {
    var a = el("div", "ldr");   // role=dialog 不能放在 aside 上（axe aria-allowed-role）
    a.setAttribute("role", "dialog");
    a.setAttribute("aria-modal", "false");
    a.setAttribute("aria-labelledby", "ldr-t");
    a.innerHTML = '<header class="ldr-h"><p class="ldr-p" id="ldr-p"></p><h3 id="ldr-t" tabindex="-1"></h3>'
      + '<div class="ldr-nav"><button type="button" class="ib" data-go="-1" aria-label="上一个指标（←）">' + icon("prev") + '</button>'
      + '<span class="ldr-i" id="ldr-i"></span>'
      + '<button type="button" class="ib" data-go="1" aria-label="下一个指标（→）">' + icon("chevron") + '</button>'
      + '<button type="button" class="ib" data-close aria-label="关闭（Esc）">' + icon("close") + '</button></div></header>'
      + '<div class="ldr-b" id="ldr-b"></div>';
    host.appendChild(a);
    a.addEventListener("click", function (e) {
      var b = e.target.closest("button");
      if (!b) return;
      if (b.hasAttribute("data-close")) close(true);
      else if (b.hasAttribute("data-go")) step(+b.getAttribute("data-go"));
      else if (b.hasAttribute("data-range")) { drawer.range = b.getAttribute("data-range"); zoomRange(); }
    });
    a.addEventListener("keydown", function (e) {
      if (e.key === "Escape") { if (overlayOpen()) return; e.preventDefault(); close(true); return; }
      var t = e.target;
      if (t && /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName)) return;
      if (t && t.closest && t.closest(".seg, .ldr-rg, .tw")) return;   // 按钮组自己用方向键；可横向滚动的表格（.tw）留给浏览器滚动（L2）
      if (e.key === "ArrowLeft") { e.preventDefault(); step(-1); }
      else if (e.key === "ArrowRight") { e.preventDefault(); step(1); }
    });
    return a;
  }
  // 12-09 L6：当前指标被筛掉了（或从变淡的地图竖条打开）时，往后取第一个、往前取最后一个，不再失效。
  // L15：焦点在抽屉头部（上一个 / 下一个按钮、标题）时留在原处，连按 Enter 照样能翻；焦点在会被重画的正文里才移到标题
  function step(d) {
    var list = visibleCodes(), i = list.indexOf(drawer.code);
    if (!list.length) return;
    var j = i < 0 ? (d > 0 ? 0 : list.length - 1) : (i + d + list.length) % list.length;
    var f = document.activeElement, hd = drawer.el && drawer.el.querySelector(".ldr-h");
    go(list[j], !(hd && f && hd.contains(f)));
  }
  function go(code, focus) {
    if (history.replaceState) history.replaceState(history.state, "", location.pathname + location.search + "#lib/" + code);
    open(code, focus);
  }
  // 从关着的状态打开详情时，卡片「变成」抽屉头部（View Transitions）：给被点的卡片和抽屉头部先后设同一个 view-transition-name。
  // 浏览器不支持、开了减弱动效、或抽屉已经开着（上一个 / 下一个）时照常直接打开
  function open(code, focus) {
    var c = byCode[code];
    if (!c) return;
    var fresh = !drawer.el || drawer.el.hidden;
    if (fresh && !reduce && document.startViewTransition && active() && c.offsetParent !== null) {
      c.style.viewTransitionName = "lib-card";
      var t = document.startViewTransition(function () {
        c.style.viewTransitionName = "";
        doOpen(code, focus);
        var h = drawer.el && drawer.el.querySelector(".ldr-h");
        if (h) h.style.viewTransitionName = "lib-card";
      });
      var done = function () { var h = drawer.el && drawer.el.querySelector(".ldr-h"); if (h) h.style.viewTransitionName = ""; c.style.viewTransitionName = ""; };
      t.finished.then(done, done);
      if (t.ready) t.ready.catch(function () {});   // 过渡被中止（如手机上视口尺寸变化）时抽屉照常打开，不留未处理的报错

      return;
    }
    doOpen(code, focus);
  }
  // 窄于 1200px 时抽屉盖在页面上：被盖住的部分（本页除抽屉外的各块、手机顶栏、「跳到正文」链接）设 inert，Tab 和读屏都进不去，样式上压暗；
  // 侧栏和底部标签栏不被盖，照常可用，所以抽屉仍是非模态（aria-modal=false）。≥ 1200px 页面让位并排，不设 inert。
  var wide = window.matchMedia ? window.matchMedia("(min-width: 1200px)") : null;
  var inerted = [];
  function setInert(on) {
    inerted.forEach(function (n) { n.inert = false; });
    inerted = [];
    if (!on) return;
    var list = [].slice.call(view.children).filter(function (n) { return n !== host; });
    [].forEach.call(document.querySelectorAll(".mtop, a.skip"), function (n) { list.push(n); });
    list.forEach(function (n) { if (!n.inert) { n.inert = true; inerted.push(n); } });
  }
  function syncInert() { setInert(!!(drawer.el && !drawer.el.hidden) && !(wide && wide.matches)); }
  if (wide) {
    var onWide = function () {
      var f = document.activeElement;
      syncInert();
      if (drawer.code && f && f.closest && f.closest("[inert]")) $("ldr-t").focus({ preventScroll: true });   // 变窄时焦点若落在被盖住的地方，移回抽屉
    };
    if (wide.addEventListener) wide.addEventListener("change", onWide); else if (wide.addListener) wide.addListener(onWide);
  }
  // 点压暗的地方（inert 的块不接收点击，点击落到本页容器上）关闭抽屉
  view.addEventListener("click", function (e) {
    if (inerted.length && drawer.code && e.target === view) close(true);
  });
  function doOpen(code, focus) {
    var c = byCode[code];
    if (!drawer.el) drawer.el = build();
    if (!drawer.code) {   // 从关着的状态打开：记下关上后焦点回哪（L15：从分位地图的竖条打开的，回那根竖条）
      var f0 = document.activeElement, sq = f0 && f0.closest && f0.closest(".pm-s[data-code]");
      drawer.ret = sq && sq.getAttribute("data-code") === code ? sq : c.querySelector(".lc-a");
    } else if (drawer.code !== code) drawer.ret = (drawer.ret && drawer.ret.closest && drawer.ret.closest(".pm-s") && sqBy[code]) || c.querySelector(".lc-a");
    drawer.code = code;
    cards.forEach(function (x) { x.classList.toggle("is-sel", x === c); });
    doc.classList.add("ldr-open");
    drawer.el.hidden = false;
    syncInert();
    renderDrawer(code, true);
    // 卡片滚到可见处（抽屉盖住右侧时留在左边可见的部分）
    var r = c.getBoundingClientRect();
    if (r.top < 0 || r.bottom > window.innerHeight) c.scrollIntoView({ block: "center", behavior: reduce ? "auto" : "smooth" });
    // 焦点移到标题时读屏会读标题，不再另外播报（L15：原来两样都做，读两遍）；焦点留在原处时才播报
    if (focus !== false) $("ldr-t").focus({ preventScroll: true });
    else say("详情：" + code + " " + nameOf(code));
  }
  function close(restore) {
    if (!drawer.el || drawer.el.hidden) return;
    disposeCharts();
    drawer.el.hidden = true;
    doc.classList.remove("ldr-open");
    setInert(false);   // 先解除 inert，焦点才能回到原卡片
    cards.forEach(function (x) { x.classList.remove("is-sel"); });
    var back = drawer.ret;
    drawer.code = null;
    if (history.replaceState && /^#lib\//.test(location.hash)) history.replaceState(history.state, "", location.pathname + location.search + "#lib");
    // 要回去的卡片或竖条已被筛掉（看不见）时，焦点回搜索框，不掉到 body（L6）
    if (restore) (back && back.offsetParent !== null ? back : qInput).focus({ preventScroll: false });
  }

  function interp(code, r, row, f) {
    // 一句只陈述数据的解读（不加判断）
    if (!f || f[0] == null) return "";
    var lab = r.labels ? r.labels[f[0]] : "";
    var t = IDX.targets[S.t];
    var head = r.kind === "pct" ? "读数处在分位窗口内的「" + lab + "」档" : "读数属「" + lab + "」档";
    if (f[1] == null) return head + "。";
    return head + "；历史上这一档 " + f[3] + " 次（相隔不超过 " + IDX.ep_gap + " 个交易日算一次），之后 " + S.h + " 日" + t + "上涨的概率 " + f[1] + "%，全部日子 " + f[2] + "%。";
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
  function pv(p) { return p == null ? "—" : p < 0.001 ? "< 0.001" : p.toFixed(3); }
  function evidenceHtml(code, meta, d, res, dc) {
    var dir = meta.direction || "—";
    var icTxt = "—", read = "";
    if (res && res.ic != null) {
      icTxt = "秩相关 " + fnum(res.ic, 3, true) + "（Newey–West p " + pv(res.p) + "，多重检验校正后 " + pv(res.p_adj) + "）";
      read = "读数越高，之后 " + S.h + " 日" + IDX.targets[S.t] + (res.ic > 0 ? "涨得越多" : "涨得越少") + (res.corrected ? "；校正后显著" : "；校正后不显著");
    }
    var stars = res ? res.stars || 0 : 0;
    return '<section class="ldr-s"><h4>常规理解与历史证据</h4><dl class="ldr-dl">'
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
        + '<td class="num">' + (x.n || 0) + '</td><td class="num">' + (x.ep || 0) + '</td><td class="num">' + fpct(x.win, 0) + "</td>"
        + '<td class="num">' + (x.lo == null ? "—" : fpct(x.lo, 0) + " ~ " + fpct(x.hi, 0)) + "</td>"
        + '<td class="num ' + rc(x.median) + '">' + fpct(x.median, 2, true) + "</td>"
        + '<td class="num">' + (x.p25 == null ? "—" : fpct(x.p25, 1, true) + " ~ " + fpct(x.p75, 1, true)) + "</td>"
        + '<td class="num">' + fpct(x.mae, 2, true) + "</td>"
        + '<td class="num">' + (x.dwin == null ? "—" : fnum(x.dwin * 100, 1, true)) + "</td></tr>";
    }).join("");
    var foot = '<tr class="base"><th scope="row">全部日子</th><td class="num">' + (base.n || 0) + '</td><td class="num">—</td><td class="num">' + fpct(base.win, 0)
      + '</td><td class="num">—</td><td class="num ' + rc(base.median) + '">' + fpct(base.median, 2, true) + '</td><td class="num">—</td><td class="num">'
      + fpct(base.mae, 2, true) + '</td><td class="num">—</td></tr>';
    return '<div class="tw" tabindex="0" role="region" aria-label="各档之后的统计"><table class="tbl sticky1"><caption class="sr">各档之后 ' + S.h + " 日"
      + esc(IDX.targets[S.t]) + '的统计</caption><thead><tr><th scope="col">档</th><th scope="col" class="num">天数</th><th scope="col" class="num">事件</th>'
      + '<th scope="col" class="num">上涨概率</th><th scope="col" class="num">95% 区间</th><th scope="col" class="num">中位收益</th>'
      + '<th scope="col" class="num">四分位</th><th scope="col" class="num">中位最大浮亏</th><th scope="col" class="num">相对平时<span class="th-s">百分点</span></th></tr></thead>'
      + "<tbody>" + rows + foot + "</tbody></table></div>";
  }
  function rc(x) { return x == null ? "" : x > 5e-5 ? "up" : x < -5e-5 ? "dn" : ""; }
  function formulaHtml(meta, d) {
    var row = function (k, v) { return v ? "<div><dt>" + k + "</dt><dd>" + esc(v) + "</dd></div>" : ""; };
    var cov = d && d.cover && d.cover.first ? d.cover.first + " ~ " + d.cover.last + "（" + d.cover.n + " 个交易日）" : "";
    return '<section class="ldr-s"><h4>公式与口径（P0-1 最终版原文）</h4><dl class="ldr-dl">'
      + '<div><dt>公式</dt><dd class="fx">' + esc(meta.formula) + "</dd></div>"
      + row("文字描述", meta.formula_text) + row("参数", meta.params) + row("频率", meta.freq) + row("分位窗口", meta.pct_window)
      + row("方向", meta.direction) + row("数据可得时间", meta.available)
      + row("数据状态", (meta.status_cn || "") + (meta.note ? "：" + meta.note : "")) + row("来源", meta.source) + row("有值区间", cov)
      + "</dl></section>";
  }
  function clusterHtml(d) {
    var cl = (d && d.clusters) || [];
    if (!cl.length) return "";
    return '<section class="ldr-s"><h4>同簇指标<span class="ldr-h4s">分档序列的相关系数绝对值 ≥ 0.7</span></h4><ul class="ldr-cl">'
      + cl.slice(0, 8).map(function (x) {
        return '<li><a href="#lib/' + esc(x[0]) + '" data-go-code="' + esc(x[0]) + '"><span class="lc-c">' + esc(x[0]) + "</span>" + esc(nameOf(x[0]))
          + '</a><span class="num">' + fnum(x[1], 2, true) + "</span></li>";
      }).join("") + "</ul></section>";
  }

  // 每次重画领一个令牌，数据回来时令牌已经过时（期间又换了指标、持有期或标的，包括 A → B → A 连按）就不再写入（12-09 L6）
  function renderDrawer(code, fresh) {
    var c = byCode[code], r = IDX ? IDX.rows[code] : null;
    if (!c) return;
    var tok = drawer.tok = (drawer.tok || 0) + 1;
    var isCur = function () { return tok === drawer.tok && drawer.code === code; };
    var a = drawer.el, body = $("ldr-b");
    var list = visibleCodes(), i = list.indexOf(code);
    $("ldr-t").innerHTML = '<span class="lc-c">' + esc(code) + "</span>" + esc(nameOf(code));
    $("ldr-p").textContent = c.getAttribute("data-dim") + " · " + c.getAttribute("data-l1") + " · " + c.getAttribute("data-g");
    $("ldr-i").textContent = i >= 0 ? (i + 1) + " / " + list.length : "";
    disposeCharts();
    // 先放卡片上已有的读数（不等数据文件），数据到了再补全
    // 读数块是普通的块，不是链接（L1：原来复制的是卡片的 <a>，去掉 href 后仍带链接的下划线，看着能点其实点不了）
    var src = c.querySelector(".lc-a").cloneNode(true);
    [].forEach.call(src.querySelectorAll(".lc-c, .lc-n, .lc-sp"), function (x) { x.remove(); });
    var top = document.createElement("div");
    top.className = "ldr-cardin";
    while (src.firstChild) top.appendChild(src.firstChild);
    body.innerHTML = '<section class="ldr-s ldr-now"><div class="ldr-card"></div><p class="ldr-int" id="ldr-int"></p></section>'
      + '<div class="ldr-load" id="ldr-load"><p class="ldr-sk"></p><p class="ldr-sk"></p><p class="ldr-sk"></p></div>';
    var box = body.querySelector(".ldr-card");
    box.appendChild(top);
    box.classList.toggle("is-hot", c.classList.contains("is-hot"));   // 极端档：与卡片同一种荧光黄描边
    if (fresh) body.scrollTop = 0;
    var fail = function () {
      if (!isCur()) return;
      var ld = $("ldr-load");
      if (ld) ld.innerHTML = '<p class="ldr-err">' + icon("alert") + '<span>详情数据没有加载成功。</span><button type="button" class="lb-clr" id="ldr-retry">重试</button></p>';
      var rb = $("ldr-retry");
      if (rb) rb.addEventListener("click", function () {
        var t = $("ldr-t");   // 重画会删掉「重试」按钮：焦点先放到抽屉标题上，不掉到页面最前（12-09 复核 B）
        if (t) t.focus({ preventScroll: true });
        renderDrawer(code, false);
      });
      say("详情数据没有加载成功，可以点「重试」");
    };
    if (!IDX) { withIdx(function () { if (isCur()) renderDrawer(code, fresh); }, fail); return; }   // L5：索引没加载成功也给「重试」
    var g = r.g, sg = r.src_g, src = r.src;
    withGroup(g, function () {
      withGroup(sg, function () {
        withBase(function () {
          if (!isCur()) return;
          fill(code, r, D[g][code], D[sg][src]);
        }, fail);
      }, fail);
    }, fail);
  }
  function fill(code, r, meta, d) {
    var body = $("ldr-b"), ld = $("ldr-load");
    if (ld) ld.remove();
    var f = r.f ? r.f[key()] : null;
    var dc = f ? f[6] : null;
    var res = d && d.res ? d.res[S.t][S.h] : null;
    $("ldr-int").textContent = r.s === "pending" ? "待接入：" + (meta.note || "")
      : r.s === "fetching" ? "补抓中：" + (meta.note || "") : interp(code, r, null, f);
    var html = "";
    if (r.s !== "pending" && d && d.v) {
      html += '<section class="ldr-s"><h4>读数与分位走势<span class="ldr-h4s" id="ldr-ra"></span></h4>'
        + '<div class="seg ldr-rg" role="group" aria-label="区间">'
        + [["all", "全部"], ["5y", "近 5 年"], ["1y", "近 1 年"]].map(function (x) {
          return '<button type="button" data-range="' + x[0] + '" aria-pressed="' + (drawer.range === x[0]) + '">' + x[1] + "</button>";
        }).join("") + "</div>"
        + '<div class="ldr-ch" id="ldr-c1" aria-hidden="true"></div><p class="ldr-sum" id="ldr-s1"></p></section>';
      if (d.res && f && f[0] != null) {
        html += '<section class="ldr-s"><h4>' + esc(IDX.targets[S.t]) + "：读数在「" + esc(r.labels[f[0]]) + "」档的日子</h4>"
          + '<div class="ldr-ch ldr-ch2" id="ldr-c2" aria-hidden="true"></div><p class="ldr-sum" id="ldr-s2"></p></section>';
      }
      if (d.res) {
        html += '<section class="ldr-s"><h4>各档之后 ' + S.h + " 日" + esc(IDX.targets[S.t]) + "上涨的概率"
          + '<span class="ldr-h4s">点 = 上涨概率，横线 = 95% 区间，空心 = 事件少于 ' + IDX.min_ep + ' 次，竖虚线 = 全部日子</span></h4>'
          + '<div class="ldr-ch ldr-ch3" id="ldr-c3" aria-hidden="true"></div>' + tableHtml(res, f ? f[0] : null, r.labels) + "</section>";
        html += evidenceHtml(code, meta, d, res, dc);
      } else if (r.no_eval) {
        html += '<section class="ldr-s"><h4>历史证据</h4><p class="ldr-int">这类水平值（累计线、家数）不做分档统计，与旧看板相同。</p></section>';
      }
      html += clusterHtml(d);
    }
    html += formulaHtml(meta, d || {});
    body.insertAdjacentHTML("beforeend", html);
    [].forEach.call(body.querySelectorAll("[data-go-code]"), function (x) {
      x.addEventListener("click", function (e) { e.preventDefault(); go(x.getAttribute("data-go-code"), true); });
    });
    if (r.s !== "pending" && d && d.v) drawCharts(code, r, d, f);
  }

  // ---------------------------------------------------------------- 抽屉里的图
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
    return { backgroundColor: c.raised, borderColor: alpha(c.main, 0.45), borderWidth: 1, textStyle: { color: c.ink, fontSize: 12 }, confine: true,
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
  function disposeCharts() { drawer.charts.forEach(function (c) { try { c.dispose(); } catch (e) { /* 已释放 */ } }); drawer.charts = []; }
  function rangeStart(n) {
    if (drawer.range === "1y") return Math.max(0, n - 250);
    if (drawer.range === "5y") return Math.max(0, n - 1260);
    return 0;
  }
  function zoomRange() {
    var bs = drawer.el.querySelectorAll(".ldr-rg button");
    [].forEach.call(bs, function (b) { b.setAttribute("aria-pressed", b.getAttribute("data-range") === drawer.range ? "true" : "false"); });
    if (drawer.code) {
      var r = IDX.rows[drawer.code], d = D[r.src_g][r.src];
      var f = r.f ? r.f[key()] : null;
      disposeCharts();
      drawCharts(drawer.code, r, d, f);
    }
    say("区间：" + { all: "全部", "5y": "近 5 年", "1y": "近 1 年" }[drawer.range]);
  }
  function summary(dates, v, unit, labels) {
    var lo = Infinity, hi = -Infinity, il = -1, ih = -1, last = null, id = -1;
    v.forEach(function (x, i) { if (x == null) return; if (x < lo) { lo = x; il = i; } if (x > hi) { hi = x; ih = i; } last = x; id = i; });
    if (id < 0) return "";
    return dates[0] + " ~ " + dates[dates.length - 1] + "：最高 " + fmtV(unit, hi, labels) + "（" + dates[ih] + "），最低 " + fmtV(unit, lo, labels) + "（" + dates[il]
      + "），最后 " + fmtV(unit, last, labels) + "（" + dates[id] + "）。";
  }
  function drawCharts(code, r, d, f) {
    var cal = BASE.cal, i0 = d.i0, n = d.v.length;
    var s0 = rangeStart(n);
    var dates = cal.slice(i0 + s0, i0 + n), v = d.v.slice(s0), p = (d.p || []).slice(s0), b = (d.b || []).slice(s0);
    var close = (BASE.close[S.t] || []).slice(i0 + s0, i0 + n);
    var kNow = f ? f[0] : null;
    var unit = r.unit, labels = r.labels;
    $("ldr-ra").textContent = dates.length ? dates[0] + " ~ " + dates[dates.length - 1] : "";
    $("ldr-s1").textContent = summary(dates, v, unit, labels);
    var same = 0;
    b.forEach(function (x) { if (x === kNow) same++; });
    if ($("ldr-s2")) $("ldr-s2").textContent = kNow == null ? "" : "区间内读数在这一档的有 " + same + " 天（点），线为" + IDX.targets[S.t] + "收盘。";
    // 图表库第一次加载期间又换了指标：旧指标的回调不再画（12-09 复核 B：原来会画进新指标的图框、和新图的配置合在一起）
    var tk = drawer.tok, cur = function () { return tk === drawer.tok && drawer.code === code; };
    withEc(function (E) { if (cur()) ecCharts(E, dates, v, p, b, close, kNow, unit, labels, d, r); },
      function () { if (cur()) svgCharts(dates, v, p, b, close, kNow, r.kind === "value" && unit === "share"); });
  }
  function baseOpt() {
    var c = colors();
    return { animation: false, backgroundColor: "transparent", textStyle: { fontFamily: c.font, color: c.ink2, fontSize: 12 },
      aria: { enabled: false }, tooltip: Object.assign({ trigger: "axis", axisPointer: { type: "line", lineStyle: { color: c.main }, link: [{ xAxisIndex: "all" }] } }, tipBox()) };
  }
  function axisX(dates, gi, show) {
    var c = colors();
    return { type: "category", data: dates, gridIndex: gi, boundaryGap: false, axisLine: { lineStyle: { color: c.line2 } }, axisTick: { show: false },
      axisLabel: { show: show, color: c.ink3, hideOverlap: true, formatter: function (s) { return s.slice(0, 7); } }, splitLine: { show: false } };
  }
  function axisY(gi, fmt, extra) {
    var c = colors(), o = { type: "value", gridIndex: gi, scale: true, splitNumber: 3, axisLabel: { color: c.ink3, formatter: fmt },
      splitLine: { lineStyle: { color: c.line } }, axisLine: { show: false } };
    for (var k in extra || {}) o[k] = extra[k];
    return o;
  }
  function ecCharts(E, dates, v, p, b, close, kNow, unit, labels, d, r) {
    var c = colors();
    ["ldr-c1", "ldr-c2", "ldr-c3"].forEach(function (id) { var x = $(id), o = x && E.getInstanceByDom(x); if (o) o.dispose(); });   // 同一个图框上不留旧实例

    var hasP = r.kind === "pct" && p.length;
    // 读数本身就是 0–1 的指标（直接按读数分档的那几个，如股债性价比）：纵轴固定 0–100%，不让图表库自动放到 120%（12-10 会议：「实际上这个上限是百分百的」）
    var cap01 = r.kind === "value" && unit === "share";
    // 图 1：读数（上）与分位（下），十字线联动；分位档用淡灰分层
    var box1 = $("ldr-c1");
    if (box1) {
      box1.style.height = hasP ? "300px" : "200px";
      var ch = E.init(box1, null, { renderer: "canvas" });
      drawer.charts.push(ch);
      var o = baseOpt();
      var vf = function (x) { return fmtV(unit, x, labels); };
      o.grid = hasP ? [{ left: 64, right: 16, top: 12, height: 150 }, { left: 64, right: 16, top: 192, height: 80 }] : [{ left: 64, right: 16, top: 12, bottom: 28 }];
      o.xAxis = hasP ? [axisX(dates, 0, false), axisX(dates, 1, true)] : [axisX(dates, 0, true)];
      var pctAx = function (x) { return Math.round(x * 100) + "%"; };
      o.yAxis = hasP ? [axisY(0, vf), axisY(1, pctAx, { min: 0, max: 1, scale: false, interval: 0.2 })] :
        [cap01 ? axisY(0, pctAx, { min: 0, max: 1, scale: false, interval: 0.2 }) : axisY(0, vf)];
      o.tooltip.formatter = function (ps) {
        var i = ps[0].dataIndex, s = dates[i] + "<br>读数 " + vf(v[i]);
        if (hasP) s += "<br>分位 " + fpct(p[i], 1);
        if (b[i] != null && labels) s += "<br>档 " + esc(labels[b[i]]);
        return s;
      };
      // 读数是这张图的主线：同时间线的加权全A，浅色线芯加冰蓝外晕、线下渐隐面积；分位线不加
      o.series = [{ type: "line", data: v, xAxisIndex: 0, yAxisIndex: 0, showSymbol: false, connectNulls: false,
        lineStyle: { width: 1.3, color: c.ink, shadowBlur: 8, shadowColor: alpha(c.main, 0.6) },
        areaStyle: { origin: "start", color: new E.graphic.LinearGradient(0, 0, 0, 1, [{ offset: 0, color: alpha(c.main, 0.18) }, { offset: 1, color: alpha(c.main, 0) }]) },
        step: unit === "label" ? "end" : false }];
      if (hasP) {
        var edges = [0, 0.05, 0.2, 0.4, 0.6, 0.8, 0.95, 1];
        var areas = [];
        for (var k = 0; k < 7; k++) areas.push([{ yAxis: edges[k], itemStyle: { color: k % 2 ? "transparent" : c.track } }, { yAxis: edges[k + 1] }]);
        o.series.push({ type: "line", data: p, xAxisIndex: 1, yAxisIndex: 1, showSymbol: false, lineStyle: { width: 1.2, color: c.ink2 }, connectNulls: false,
          markArea: { silent: true, data: areas }, markLine: { silent: true, symbol: "none", label: { show: false }, lineStyle: { color: c.band, type: "dashed", width: 1 },
            data: [{ yAxis: 0.05 }, { yAxis: 0.95 }] } });
      }
      o.dataZoom = [{ type: "inside", xAxisIndex: hasP ? [0, 1] : [0], zoomOnMouseWheel: "ctrl", moveOnMouseMove: true, moveOnMouseWheel: false }];
      ch.setOption(o);
    }
    // 图 2：标的收盘，读数在当前这一档的日子打点
    var box2 = $("ldr-c2");
    if (box2) {
      var ch2 = E.init(box2, null, { renderer: "canvas" });
      drawer.charts.push(ch2);
      var o2 = baseOpt();
      o2.grid = [{ left: 64, right: 16, top: 12, bottom: 28 }];
      o2.xAxis = [axisX(dates, 0, true)];
      o2.yAxis = [axisY(0, function (x) { return Math.round(x); })];
      var pts = close.map(function (x, i) { return b[i] === kNow ? x : null; });
      o2.tooltip.formatter = function (ps) { var i = ps[0].dataIndex; return dates[i] + "<br>" + esc(IDX.targets[S.t]) + " " + fnum(close[i], 1) + (b[i] === kNow ? "<br>读数在这一档" : ""); };
      o2.series = [{ type: "line", data: close, showSymbol: false, lineStyle: { width: 1.2, color: c.ink2 } },
        { type: "scatter", data: pts, symbolSize: 4, itemStyle: { color: c.ink }, silent: true }];
      o2.dataZoom = [{ type: "inside", zoomOnMouseWheel: "ctrl", moveOnMouseMove: true, moveOnMouseWheel: false }];
      ch2.setOption(o2);
    }
    // 图 3：各档之后上涨概率，点 + 区间；事件少于 3 次的空心
    var box3 = $("ldr-c3"), res = d.res ? d.res[S.t][S.h] : null;
    if (box3 && res) {
      var bk = res.buckets.slice().reverse();   // 高档在上
      box3.style.height = (bk.length * 30 + 40) + "px";
      var ch3 = E.init(box3, null, { renderer: "canvas" });
      drawer.charts.push(ch3);
      var o3 = baseOpt();
      o3.tooltip = Object.assign(tipBox(), { trigger: "item",
        formatter: function (q) {
          var x = bk[q.dataIndex];
          return esc(x.label) + "<br>上涨概率 " + fpct(x.win, 0) + "（" + (x.lo == null ? "—" : fpct(x.lo, 0) + " ~ " + fpct(x.hi, 0)) + "）<br>" + (x.ep || 0) + " 次 · " + (x.n || 0) + " 天";
        } });
      o3.grid = [{ left: 92, right: 72, top: 8, bottom: 28 }];
      o3.xAxis = [{ type: "value", min: 0, max: 1, interval: 0.25, axisLabel: { color: c.ink3, formatter: function (x) { return Math.round(x * 100) + "%"; } },
        splitLine: { lineStyle: { color: c.line } } }];
      o3.yAxis = [{ type: "category", data: bk.map(function (x) { return x.label; }), axisTick: { show: false }, axisLine: { lineStyle: { color: c.line2 } },
        axisLabel: { color: c.ink2, formatter: function (s, i) { return bk[i].k === kNow ? "{b|" + s + "}" : s; }, rich: { b: { color: c.ink, fontWeight: 600 } } } },
        // 右侧写每档的事件数（样本量在数值旁边）
        { type: "category", position: "right", data: bk.map(function (x) { return x.n ? (x.ep || 0) + "次" : "—"; }), axisTick: { show: false },
          axisLine: { show: false }, axisLabel: { color: c.ink3, fontSize: 11 } }];
      var lo = bk.map(function (x) { return x.lo == null ? null : x.lo; });
      var span = bk.map(function (x) { return x.lo == null ? null : x.hi - x.lo; });
      o3.series = [
        { type: "bar", stack: "ci", data: lo, itemStyle: { color: "transparent" }, barWidth: 2, silent: true, tooltip: { show: false } },
        { type: "bar", stack: "ci", data: span, itemStyle: { color: c.ink3 }, barWidth: 2, silent: true, tooltip: { show: false } },
        { type: "scatter", data: bk.map(function (x) { return x.win == null ? null : x.win; }), symbolSize: 9,
          itemStyle: { color: function (q) { return bk[q.dataIndex].enough ? c.ink : c.surface; }, borderColor: c.ink, borderWidth: 1.5 },
          markLine: { silent: true, symbol: "none", label: { show: true, formatter: "平时 " + fpct(res.base.win, 0), color: c.ink3, fontSize: 11, position: "end" },
            lineStyle: { color: c.band, type: "dashed" }, data: [{ xAxis: res.base.win }] } }];
      ch3.setOption(o3);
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
    var b1 = $("ldr-c1"), b2 = $("ldr-c2"), b3 = $("ldr-c3");
    if (b1) { b1.style.height = "auto"; svgLine(b1, v, cap01 ? { h: 140, lo: 0, hi: 1 } : { h: 140 }); if (p.length) { var pd = el("div"); b1.appendChild(pd); svgLine(pd, p, { h: 60, lo: 0, hi: 1, lines: [0.05, 0.95] }); } }
    if (b2) { b2.style.height = "auto"; svgLine(b2, close, { h: 120, dots: b.map(function (x) { return x === kNow; }) }); }
    if (b3) b3.remove();   // 各档统计看表格
  }
  var rz = 0;
  window.addEventListener("resize", function () {
    clearTimeout(rz);
    rz = setTimeout(function () { drawer.charts.forEach(function (c) { c.resize(); }); }, 120);
  });

  // ---------------------------------------------------------------- 路由：#lib/编号 打开抽屉；其他地址关上
  function fromHash() {
    var h = "";
    try { h = decodeURIComponent(location.hash.slice(1)); } catch (e) { h = ""; }
    var m = /^lib\/((?:MS|OS)-\d{2}-\d{2})$/.exec(h);
    if (m && byCode[m[1]]) { withIdx(function () {}); open(m[1], true); return; }
    if (drawer.code) close(false);
  }
  window.addEventListener("hashchange", function () { fromHash(); if (active()) withIdx(function () {}); });
  // 抽屉开着时点另一张卡片：换内容，不关
  grid.addEventListener("click", function (e) {
    var a = e.target.closest(".lc-a");
    if (!a || e.ctrlKey || e.metaKey || e.shiftKey || e.button) return;
    var code = a.closest(".lc").getAttribute("data-code");
    if (drawer.code && location.hash === "#lib/" + code) { e.preventDefault(); open(code, true); }
  });
  document.addEventListener("keydown", function (e) {
    if (e.key === "Escape" && drawer.code && drawer.el && !drawer.el.contains(e.target) && active() && !overlayOpen()) close(true);
  });

  // ---------------------------------------------------------------- 目录随滚动高亮当前二级（标签格越过工具条下沿即算进入）
  // 二级组头会吸在工具条下面（改版 12-08），停住的位置随工具条高度变：判定线取工具条下沿再往下 24px，至少 96px。
  // 吸住的组头进出时不一定有交叉变化，所以不用 IntersectionObserver，改为滚动时每帧最多判一次（只读位置，有变化才写）
  (function spy() {
    var nav = view.querySelector(".lb-o");
    if (!nav) return;
    var heads = [].slice.call(view.querySelectorAll(".lb-gh"));
    var links = {};
    [].forEach.call(nav.querySelectorAll("a[data-g]"), function (a) { links[a.getAttribute("data-g")] = a; });
    var cur = null, tools = view.querySelector(".lb-tools"), ticking = false;
    function line() {
      var b = tools && getComputedStyle(tools).position === "sticky" ? tools.getBoundingClientRect().bottom : 0;
      return Math.max(96, b + 24);
    }
    function pick() {
      if (!active()) return;
      var g = null, LINE = line();
      for (var i = 0; i < heads.length; i++) {
        var sec = heads[i].parentNode;
        if (sec.hidden) continue;
        if (heads[i].getBoundingClientRect().top - LINE > 1) break;
        g = sec.getAttribute("data-g");
      }
      if (g === cur) return;
      var a = g && links[g];
      // 先读后写（12-09 L15）：原来先改 aria-current 再量位置，每次换组都多一次强制重算样式
      var nr = a && nav.getBoundingClientRect(), ar = a && a.getBoundingClientRect();   // 只滚目录自己，不动页面
      if (cur && links[cur]) links[cur].removeAttribute("aria-current");
      cur = g;
      if (!a) return;
      a.setAttribute("aria-current", "true");
      if (ar.top < nr.top) nav.scrollTop -= nr.top - ar.top + 8;
      else if (ar.bottom > nr.bottom) nav.scrollTop += ar.bottom - nr.bottom + 8;
    }
    function soonPick() {
      if (ticking) return;
      ticking = true;
      requestAnimationFrame(function () { ticking = false; pick(); });
    }
    window.addEventListener("scroll", soonPick, { passive: true });
    window.addEventListener("resize", soonPick);
    window.addEventListener("hashchange", function () { setTimeout(pick, 0); });
  })();

  // ---------------------------------------------------------------- 组头吸在工具条下面：量出工具条的高度写进 --lb-th；
  // 组头最高的那个写进 --lb-ghh（卡片的 scroll-margin 用：键盘移到卡片时停在工具条和组头下面，第二阶段 F4）
  (function () {
    var tools = view.querySelector(".lb-tools");
    if (!tools || !window.ResizeObserver) return;
    var heads = [].slice.call(view.querySelectorAll(".lb-gh"));
    var ro = new ResizeObserver(function () {
      view.style.setProperty("--lb-th", tools.offsetHeight + "px");
      var h = 0;
      for (var i = 0; i < heads.length; i++) h = Math.max(h, heads[i].offsetHeight);
      if (h) view.style.setProperty("--lb-ghh", h + "px");
    });
    ro.observe(tools);
    if (heads[0]) ro.observe(heads[0]);   // 各组头同宽，宽度一变就重量一次
  })();

  // ---------------------------------------------------------------- 从目录跳到某个二级：落点那一组的边框亮一下（600 ms，只一次；减弱动效时不闪）
  view.addEventListener("click", function (e) {
    var a = e.target.closest && e.target.closest(".lb-o a[data-g]");
    if (!a || reduce) return;
    var sec = view.querySelector('.lb-g[data-g="' + a.getAttribute("data-g") + '"]');
    if (!sec) return;
    sec.classList.remove("is-flash");
    void sec.offsetWidth;   // 连点同一组时重新开始
    sec.classList.add("is-flash");
    setTimeout(function () { sec.classList.remove("is-flash"); }, 700);
  });

  // ---------------------------------------------------------------- 卡片光斑（参考 Magic UI 的 Magic Card 做法，自己写）
  // 指针在哪张卡片上，就把指针相对卡片的位置写进它的 --mx / --my，CSS 在那里画一团冰蓝的径向光；每帧最多写一次。
  // 只在有精确指针、能悬停、没开减弱动效时挂；离开卡片就把变量删掉（光斑消失）
  (function () {
    if (reduce || !window.matchMedia || !window.matchMedia("(hover: hover) and (pointer: fine)").matches) return;
    var ev = null, raf = 0, last = null;
    function clear() { if (last) { last.style.removeProperty("--mx"); last.style.removeProperty("--my"); last = null; } }
    function paint() {
      raf = 0;
      var c = ev && ev.target && ev.target.closest ? ev.target.closest(".lc") : null;
      if (c !== last) clear();
      if (!c) return;
      var r = c.getBoundingClientRect(), k = c.offsetWidth / (r.width || 1);   // 悬停时卡片放大了 4%，换回卡片自身的坐标
      c.style.setProperty("--mx", Math.round((ev.clientX - r.left) * k) + "px");
      c.style.setProperty("--my", Math.round((ev.clientY - r.top) * k) + "px");
      last = c;
    }
    grid.addEventListener("pointermove", function (e) {
      if (e.pointerType && e.pointerType !== "mouse" && e.pointerType !== "pen") return;
      ev = e;
      if (!raf) raf = requestAnimationFrame(paint);
    }, { passive: true });
    grid.addEventListener("pointerleave", function () { ev = null; if (raf) { cancelAnimationFrame(raf); raf = 0; } clear(); });
  })();

  // ---------------------------------------------------------------- 起步
  doc.classList.add("lib-js");
  syncControls();
  if (S.h !== DEF.h || S.t !== DEF.t || filtering()) withIdx(function () { paintAll(); applyFilters(false); }, function () {
    // 地址里带了持有期、标的或筛选，但卡片切换数据没加载成功：按钮退回卡片上画着的默认值，搜索词等照常生效（12-09 复核 B）
    var chg = S.h !== drawn.h || S.t !== drawn.t;
    S.h = drawn.h; S.t = drawn.t;
    if (S.only === "hot" || S.only === "strong") S.only = "";
    S.star = "0";
    syncControls(); applyFilters(false);
    if (chg) say(IDX_FAIL + "，卡片上是默认持有期和标的的数");
  });
  else applyFilters(false);
  if (active()) withIdx(function () {});
  fromHash();
  window.MSLib = { open: function (code) { open(code, true); } };
})();
