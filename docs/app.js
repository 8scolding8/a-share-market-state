/* 研究工作台的交互：视图路由、时间线读数与键盘、区间页签、矩阵选格。
   没有这段脚本时页面照样完整可读（各视图按导航顺序依次显示，两张时间线、九个格子的详情都显示）。ES2017，无依赖。 */
(function () {
  "use strict";
  var doc = document.documentElement;
  doc.classList.add("js");
  var views = Array.prototype.slice.call(document.querySelectorAll("main > .view"));
  var links = Array.prototype.slice.call(document.querySelectorAll("a[data-view]"));
  var baseTitle = document.title;

  // ---------------------------------------------------------------- 读屏播报：操作的结果写进一个看不见的 status 区（固定了哪一天、区间变成什么、详情换成哪一格）
  var live = document.createElement("p"), sayT = 0;
  live.className = "sr";
  live.setAttribute("role", "status");
  document.body.appendChild(live);
  function say(t) { clearTimeout(sayT); live.textContent = ""; sayT = setTimeout(function () { live.textContent = t; }, 80); }

  // ---------------------------------------------------------------- 一组按钮只占一个 Tab 停留点，组内用 ← → / Home / End 移动（工具栏的惯例）
  Array.prototype.forEach.call(document.querySelectorAll('.seg[role="group"]'), function (g) {
    var all = Array.prototype.slice.call(g.querySelectorAll("button"));
    if (all.length < 2) return;
    g.setAttribute("role", "toolbar");
    all.forEach(function (b, i) { b.tabIndex = i ? -1 : 0; });
    g.addEventListener("focusin", function (e) {
      if (all.indexOf(e.target) < 0) return;
      all.forEach(function (b) { b.tabIndex = b === e.target ? 0 : -1; });
    });
    g.addEventListener("keydown", function (e) {
      var vis = all.filter(function (b) { return b.offsetParent !== null; }), i = vis.indexOf(document.activeElement);
      if (i < 0) return;
      var j = e.key === "ArrowRight" ? (i + 1) % vis.length : e.key === "ArrowLeft" ? (i + vis.length - 1) % vis.length :
        e.key === "Home" ? 0 : e.key === "End" ? vis.length - 1 : -1;
      if (j < 0) return;
      e.preventDefault();
      vis[j].focus();
    });
  });

  // ---------------------------------------------------------------- 交互图：进到有图的视图时才加载图表库；静态图一直在，加载失败、强制颜色模式或 ?static=1 时就停在静态图
  var me = document.currentScript;
  var CHART_VIEWS = { today: 1, timeline: 1 };   // 01、02 的主图是交互图；超跌分级页的主图由 oversold.js 经 __MSU.withCharts 自己要
  var ecState = 0, ecQueue = [], pendingTl = null;
  var noEc = !me || !me.getAttribute("data-ec") || /[?&]static=1(&|$)/.test(location.search) ||
    !!(window.matchMedia && window.matchMedia("(forced-colors: active)").matches);
  // 页头的内联脚本已按同样的条件给 <html> 加了 ec 类（交互图的位置先留好）；不加载图表库时摘掉，静态图照常显示
  if (noEc) doc.classList.remove("ec");
  function loadJs(src, ok, fail) {
    var s = document.createElement("script");
    s.src = src; s.onload = ok; s.onerror = fail;
    document.head.appendChild(s);
  }
  function withCharts(cb) {
    if (noEc || ecState < 0) return;
    if (ecState === 2) { cb(window.MSCharts); return; }
    ecQueue.push(cb);
    if (ecState === 1) return;
    ecState = 1;
    var left = 2;
    var fail = function () { ecState = -1; ecQueue = []; doc.classList.remove("ec"); window.dispatchEvent(new CustomEvent("ms:noec")); };   // 年历的年份按钮这时也撤掉：没有可切的主图
    var next = function () {
      if (--left || ecState < 0) return;
      loadJs(me.getAttribute("data-cj"), function () {
        if (!window.MSCharts) { fail(); return; }
        ecState = 2;
        var q = ecQueue; ecQueue = [];
        q.forEach(function (f) { f(window.MSCharts); });
      }, fail);
    };
    loadJs(me.getAttribute("data-ec"), next, fail);
    loadJs(me.getAttribute("data-cd"), next, fail);
  }

  // ---------------------------------------------------------------- 视图路由（hash 驱动，前进后退天然可用）
  function viewOf(el) {
    while (el && !(el.classList && el.classList.contains("view"))) el = el.parentNode;
    return el && el.classList ? el : null;
  }
  var firstRoute = true;
  // 导航分四块（用户 12-09）：「03 依据与验证」是原生折叠；底栏「市场状态」和子导航「03」各管一组页（data-ids），在组里的页上亮起并指向上次看的那一页
  var groups = Array.prototype.slice.call(document.querySelectorAll(".nav details[data-group]"));
  var parts = Array.prototype.slice.call(document.querySelectorAll("a[data-part]"));
  var subnav = document.getElementById("subnav"), subRow2 = subnav && subnav.querySelector(".sn-2");
  function inIds(el, id) { return (" " + el.getAttribute("data-ids") + " ").indexOf(" " + id + " ") >= 0; }
  // 「03 依据与验证」的小菜单：选了一页、点到别处、焦点离开或按 Esc 就收起（Esc 时焦点回到按钮）
  groups.forEach(function (d) {
    var sm = d.querySelector("summary");
    document.addEventListener("click", function (e) { if (d.open && !d.contains(e.target)) d.open = false; });
    d.addEventListener("focusout", function (e) { if (d.open && e.relatedTarget && !d.contains(e.relatedTarget)) d.open = false; });
    d.addEventListener("keydown", function (e) { if (e.key === "Escape" && d.open) { d.open = false; if (sm) sm.focus(); e.stopPropagation(); } });
  });
  function route(fromUser) {
    var id = "";
    try { id = decodeURIComponent(location.hash.slice(1)); } catch (e) { id = ""; history.replaceState(history.state, "", "#today"); }   // 地址里的编码是坏的：同「位置不存在」
    if (guideEl && guideEl.open && id !== "help") { guideNav = true; guideEl.close(); }   // 导览开着时后退或换页：先关导览
    if (id === "help" && guideEl) {   // #help：打开导览，底下的页不变；直接带 #help 打开网站时底下是总览
      openGuide();
      if (!firstRoute) return;
      id = "";
    }
    var target = id ? document.getElementById(id) : null;
    if (id && !target && /^lib\//.test(id) && (target = document.getElementById("lib"))) history.replaceState(history.state, "", "#lib");   // 不存在的指标编号：落到三级指标页（L15），不回总览
    if (id && !target) history.replaceState(history.state, "", "#today");   // 链接里的位置不存在：落到总览，地址栏不留错的锚点
    if (target && !viewOf(target) && !firstRoute) {   // 「跳到正文」（#main）这类在各页外面的锚点：留在当前页，焦点进本页标题（12-09 复核 B：原来会切回总览）
      var curV = document.querySelector("main > .view.is-active");
      if (curV) {
        history.replaceState(history.state, "", "#" + curV.id);
        var h0 = curV.querySelector("h2");
        if (fromUser && h0) h0.focus();
        return;
      }
    }
    var view = viewOf(target) || views[0];
    if (!target || !viewOf(target)) target = view;
    var changed = firstRoute || !view.classList.contains("is-active");
    firstRoute = false;
    views.forEach(function (v) {
      var on = v === view;
      v.classList.toggle("is-active", on);
      // 其余视图用 hidden="until-found"：页内查找（Ctrl/⌘ F）仍能搜到，命中时由 beforematch 切过去；不支持的浏览器按 hidden 处理
      // until-found 的外壳仍在无障碍树里，aria-hidden 让读屏的地标列表只剩当前视图
      if (on) { v.removeAttribute("hidden"); v.removeAttribute("aria-hidden"); }
      else { v.setAttribute("hidden", "until-found"); v.setAttribute("aria-hidden", "true"); }
    });
    links.forEach(function (a) {
      if (a.getAttribute("data-view") === view.id) a.setAttribute("aria-current", "page");
      else a.removeAttribute("aria-current");
    });
    parts.forEach(function (a) {
      var on = inIds(a, view.id);
      if (on) { a.setAttribute("href", "#" + view.id); a.setAttribute("aria-current", "page"); }   // 记住这一组里上次看的页，再点回到这里
      else a.removeAttribute("aria-current");
    });
    groups.forEach(function (d) {
      var on = !!d.querySelector('a[data-view="' + view.id + '"]');
      d.parentNode.classList.toggle("has-cur", on);
      d.open = false;   // 换页后菜单收起
    });
    if (subnav) {
      subnav.hidden = !inIds(subnav, view.id);
      if (subRow2) subRow2.hidden = !inIds(subRow2, view.id);
    }
    doc.setAttribute("data-view", view.id);
    document.title = (view.getAttribute("data-title") || "") + " · " + baseTitle;
    if (changed && view.id === "today") Array.prototype.forEach.call(view.querySelectorAll(".lg2-x"), toEnd);
    if (changed && view.id === "timeline") Array.prototype.forEach.call(view.querySelectorAll(".fig:not(.js-hide)"), toEnd);
    if (target === view) {
      if (changed || fromUser) window.scrollTo(0, 0);
      if (fromUser) {
        var h = view.querySelector("h2");
        if (h) h.focus({ preventScroll: true });
      }
    } else if (target.classList.contains("mc")) {
      if (changed) window.scrollTo(0, 0);
      selectCell(+target.getAttribute("data-cell"), fromUser);
    } else if (target.classList.contains("lc")) {
      // 三级指标的某一行（#lib/编号）：由 lib.js 就地展开；lib.js 没加载成功时只把那一行滚进来
      if (!window.MSLib) target.scrollIntoView({ block: "center" });
    } else {
      if (target.tagName === "DETAILS") target.open = true;  // 下钻到子指标行时直接展开
      target.scrollIntoView({ block: "start" });
      // 下钻到分区：焦点跟到落点，键盘和读屏从这里继续（落点本身不画焦点框）
      if (fromUser) {
        if (!target.hasAttribute("tabindex") && !/^(A|BUTTON|INPUT|SELECT|TEXTAREA|SUMMARY)$/.test(target.tagName)) {
          target.setAttribute("tabindex", "-1");
          target.setAttribute("data-tgt", "");
        }
        target.focus({ preventScroll: true });
      }
    }
    if (backY !== null) { window.scrollTo(0, backY); backY = null; }
    if (CHART_VIEWS[view.id]) {
      var go = pendingTl; pendingTl = null;
      withCharts(function (C) { C.enter(view.id, go); });
    }
  }
  // 从别的视图带着「哪一天」「哪一格」跳到时间线：先记下，等路由切过去后交给交互图
  document.addEventListener("click", function (e) {
    var a = e.target.closest && e.target.closest("a[data-tl-date], a[data-tl-cell]");
    if (!a) return;
    pendingTl = { date: a.getAttribute("data-tl-date"), cell: a.getAttribute("data-tl-cell") };
    if (location.hash === "#timeline") { e.preventDefault(); route(true); }
  });
  // 后退 / 前进时回到离开那一页时的位置：每条历史记录在 state 里记下滚动位置
  var backY = null, sv = 0, hop = false;
  function saveY() { if (history.replaceState) history.replaceState({ y: Math.round(window.scrollY) }, ""); }
  // 改过区间或筛选（写在地址的「?」里）以后再后退：两条记录的「?」不同，浏览器只发 popstate、不发 hashchange，地址变了页面不动。
  // 这时补发一次 hashchange：换页、收起详情、关提示都挂在它上面；浏览器自己发了的（只有「#」不同）不重复。
  window.addEventListener("popstate", function (e) {
    backY = e.state && typeof e.state.y === "number" ? e.state.y : null;
    hop = true;
    setTimeout(function () { if (hop) window.dispatchEvent(new HashChangeEvent("hashchange")); }, 40);
  });
  window.addEventListener("scroll", function () { clearTimeout(sv); sv = setTimeout(saveY, 200); }, { passive: true });
  document.addEventListener("click", function (e) {
    var a = e.target.closest && e.target.closest('a[href^="#"]');
    if (a) saveY();
  }, true);
  window.addEventListener("hashchange", function () { hop = false; route(true); });
  views.forEach(function (v) {
    v.addEventListener("beforematch", function () {
      if (v.classList.contains("is-active")) return;
      // 锚点跳转进隐藏视图时浏览器也会先发 beforematch，这时交给随后的 hashchange 处理
      var t = null;
      try { t = document.getElementById(decodeURIComponent(location.hash.slice(1))); } catch (e) { t = null; }
      if (t && v.contains(t)) return;
      if (history.pushState) history.pushState(null, "", "#" + v.id);
      route(false);
    });
  });

  // ---------------------------------------------------------------- 矩阵选格（单选组：点击、方向键、Home/End；#grid-cN 可直达）
  var cells = Array.prototype.slice.call(document.querySelectorAll(".mx .mc"));
  var details = Array.prototype.slice.call(document.querySelectorAll(".mx-detail .md"));
  var doors = Array.prototype.slice.call(document.querySelectorAll(".mx .gx-dr"));
  function selectCell(n, focus) {
    var el = null;
    cells.forEach(function (c) {
      var on = +c.getAttribute("data-cell") === n;
      c.setAttribute("aria-checked", on ? "true" : "false");
      c.tabIndex = on ? 0 : -1;
      if (on) el = c;
    });
    details.forEach(function (d) { d.classList.toggle("is-sel", +d.getAttribute("data-cell") === n); });
    doors.forEach(function (d) { d.classList.toggle("is-on", +d.getAttribute("data-a") === n || +d.getAttribute("data-b") === n); });   // 选中格四边的切换次数跟着亮
    if (typeof checkScroll === "function") checkScroll();
    if (el && focus) { el.focus({ preventScroll: true }); keepVisible(el); }
  }
  // 键盘选格（含方向键回绕）后，焦点格要留在视口里；手机上让出底部标签栏。矩阵格有 scroll-margin 技巧，不能用 scrollIntoView
  function keepVisible(el) {
    var r = el.getBoundingClientRect(), tb = document.querySelector(".tabbar");
    var bottom = tb && getComputedStyle(tb).display !== "none" ? tb.getBoundingClientRect().top : window.innerHeight;
    if (r.top < 8) window.scrollBy(0, r.top - 8);
    else if (r.bottom > bottom - 8) window.scrollBy(0, Math.min(r.bottom - bottom + 8, r.top - 8));
  }
  // 用户选格后把地址改成 #grid-cN（不新增历史记录），链接可直接分享到这一格
  function pickCell(n, focus) {
    selectCell(n, focus);
    var c = cells[n - 1], nm = c && c.querySelector(".mc-nm");
    if (nm) say("详情已换成 " + c.querySelector(".mc-no").textContent + " " + nm.textContent);
    if (history.replaceState && location.hash !== "#grid-c" + n) history.replaceState(null, "", "#grid-c" + n);
  }
  // 窄屏（详情排在网格下方）点选后，详情若在可视区外就滚进来；减少动效时直接跳
  var reduce = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  function revealDetail() {
    var d = document.querySelector(".mx-detail .md.is-sel .md-a");
    if (!d) return;
    var r = d.getBoundingClientRect();
    if (r.top > window.innerHeight - 96) d.scrollIntoView({ block: "start", behavior: reduce ? "auto" : "smooth" });
  }
  if (cells.length) {
    var now = document.querySelector(".mx .mc.now");
    selectCell(now ? +now.getAttribute("data-cell") : 1, false);
    cells.forEach(function (c) {
      c.addEventListener("click", function () { pickCell(+c.getAttribute("data-cell"), false); revealDetail(); });
      c.addEventListener("keydown", function (ev) {
        var n = +c.getAttribute("data-cell"), r = Math.floor((n - 1) / 3), k = (n - 1) % 3;
        if (ev.key === "ArrowRight") k = (k + 1) % 3;
        else if (ev.key === "ArrowLeft") k = (k + 2) % 3;
        else if (ev.key === "ArrowDown") r = (r + 1) % 3;
        else if (ev.key === "ArrowUp") r = (r + 2) % 3;
        else if (ev.key === "Home") { r = 0; k = 0; }
        else if (ev.key === "End") { r = 2; k = 2; }
        else return;
        ev.preventDefault();
        pickCell(r * 3 + k + 1, true);
      });
    });
  }

  // ---------------------------------------------------------------- 时间线读数（鼠标悬停、手指轻点、键盘 ← →；读屏按滑块朗读当日读数）
  var el = document.getElementById("hover-data");
  var D = null;
  try { D = el ? JSON.parse(el.textContent) : null; } catch (e) { D = null; }
  var tip = document.querySelector("#timeline .tip");
  var NF = {};
  function fmt(v, d, sign) {
    if (v === null || v === undefined || isNaN(v)) return "—";
    if (Math.abs(v) < 0.5 * Math.pow(10, -d)) { v = 0; sign = false; }
    var k = d + (sign ? "s" : "");
    if (!NF[k]) {
      try { NF[k] = new Intl.NumberFormat("zh-CN", { minimumFractionDigits: d, maximumFractionDigits: d, useGrouping: false, signDisplay: sign ? "exceptZero" : "auto" }); }
      catch (e) { NF[k] = { format: function (x) { return (sign && x > 0 ? "+" : "") + x.toFixed(d); } }; }
    }
    return NF[k].format(v).replace("-", "−");  // 负号统一用 U+2212，与页面其余数字一致
  }
  function row(k, v) {
    var r = document.createElement("div"); r.className = "r";
    var a = document.createElement("span"); a.textContent = k;
    var b = document.createElement("span"); b.textContent = v;
    r.appendChild(a); r.appendChild(b); return r;
  }
  function readout(g, g0) {
    var wa = D.wa[g], ew = D.ew[g], wa0 = D.wa[g0], ew0 = D.ew[g0];
    return {
      head: D.date[g] + "  " + D.cell[g],
      sem: D.sem[g] + (D.dir[g] ? "（过渡方向 " + D.dir[g] + "）" : ""),
      rows: [["趋势分", fmt(D.trend[g], 2, true)], ["温度分", fmt(D.temp[g], 2)], ["置信度", fmt(D.conf[g], 2)],
        ["中证全指", fmt(wa, 1) + "（起点 = 100：" + fmt(wa / wa0 * 100, 1) + "）"],
        ["等权全A", fmt(ew, 1) + "（起点 = 100：" + fmt(ew / ew0 * 100, 1) + "）"]]
    };
  }
  // 读屏听到的当日读数：日期、格、语义（中性名不重复念）、过渡方向、两维得分
  function valueText(g) {
    var nm = D.cell[g].slice(2), sem = D.sem[g];
    sem = sem.indexOf(nm) === 0 ? sem.slice(nm.length) : "，" + sem;
    return D.date[g] + " " + D.cell[g] + sem + (D.dir[g] ? "，过渡方向 " + D.dir[g] : "")
      + "；趋势分 " + fmt(D.trend[g], 2, true) + "，温度分 " + fmt(D.temp[g], 2);
  }
  // 交互图（charts.js）复用同一份数据和同一套读数、数字格式
  window.__MSD = D;
  window.__MSU = { fmt: fmt, readout: readout, valueText: valueText, say: say, withCharts: withCharts };
  // ---------------------------------------------------------------- 01 的状态平面：全部历史的每一天一个小点（读数数据到手后画，不开脚本时只有疏密底色）；
  // 主图指着哪一天，平面上标出那天的位置
  (function () {
    var sp = document.querySelector("svg.sp"), dots = document.getElementById("sp-dots"), hv = document.getElementById("sp-hv");
    if (!sp || !D || !D.trend) return;
    var L = +sp.dataset.l, T = +sp.dataset.t, PW = +sp.dataset.w, PH = +sp.dataset.h;
    var px = function (m) { return L + Math.min(Math.max(m, 0), 1) * PW; }, py = function (t) { return T + (1 - (Math.min(Math.max(t, -1), 1) + 1) / 2) * PH; };
    if (dots) dots.setAttribute("d", D.trend.map(function (t, i) { var m = D.temp[i]; return t == null || m == null ? "" : "M" + px(m).toFixed(1) + " " + py(t).toFixed(1) + "h0"; }).join(""));
    if (hv) window.addEventListener("ms:day", function (e) {
      if (e.detail.view !== "today") return;
      var i = e.detail.i, on = i >= 0 && i < D.trend.length - 1 && D.trend[i] != null && D.temp[i] != null;
      if (on) hv.setAttribute("transform", "translate(" + px(D.temp[i]).toFixed(1) + " " + py(D.trend[i]).toFixed(1) + ")");
      hv.setAttribute("visibility", on ? "visible" : "hidden");
    });
  })();
  // 01 的「复制结论」：开了脚本才出现；复制的是生成时写好的那段文字（日期、格、确认状态和三个读数）
  (function () {
    var b = document.getElementById("ov-copy");
    if (!b || !navigator.clipboard) return;
    var t0 = b.querySelector("span"), txt = t0 ? t0.textContent : "", back = 0;
    b.hidden = false;
    b.addEventListener("click", function () {
      navigator.clipboard.writeText(b.getAttribute("data-copy")).then(function () { if (t0) t0.textContent = "已复制"; say("已复制结论"); },
        function () { if (t0) t0.textContent = "没有复制成功"; say("浏览器没有允许复制"); });
      clearTimeout(back);
      back = setTimeout(function () { if (t0) t0.textContent = txt; }, 2000);
    });
  })();
  if (D && tip) {
    Array.prototype.forEach.call(document.querySelectorAll("svg.tl"), function (svg) {
      var fig = svg.parentNode, wrap = tip.parentNode;
      var n = +svg.dataset.n, L = +svg.dataset.l, R = +svg.dataset.r, VW = svg.viewBox.baseVal.width;
      var g0 = D.date.length - n;
      var cur = n - 1, raf = 0, lastX = 0, rects = null;
      var hit = svg.querySelector(".hit"), xh = svg.querySelector(".xh");
      // 开脚本后才是可操作的滑块；不开脚本时它是一张带文字说明的图
      svg.setAttribute("tabindex", "0");
      svg.setAttribute("role", "slider");
      svg.setAttribute("aria-valuemin", "1");
      svg.setAttribute("aria-valuemax", String(n));
      svg.setAttribute("aria-describedby", (fig.id === "tl-1y" ? "tl-sum-1y" : "tl-sum") + " tl-help");
      function measure() { rects = { s: svg.getBoundingClientRect(), w: wrap.getBoundingClientRect() }; return rects; }
      function aria(i) {
        svg.setAttribute("aria-valuenow", String(i + 1));
        svg.setAttribute("aria-valuetext", valueText(g0 + i));
      }
      function show(i) {
        var o = readout(g0 + i, g0);
        var x = L + (i + 0.5) * (R - L) / n;
        xh.setAttribute("x1", x); xh.setAttribute("x2", x); xh.setAttribute("visibility", "visible");
        tip.textContent = "";
        var h = document.createElement("b"); h.textContent = o.head; tip.appendChild(h);
        var s = document.createElement("div"); s.textContent = o.sem; tip.appendChild(s);
        o.rows.forEach(function (r) { tip.appendChild(row(r[0], r[1])); });
        tip.hidden = false;
        var m = rects || measure();  // 先读（缓存的）几何，再一次性写位置，避免读写交错
        var px = m.s.left - m.w.left + (x / VW) * m.s.width;
        var tw = tip.offsetWidth;
        var left = px + 14;
        if (left + tw > m.w.width - 4) left = px - tw - 14;
        tip.style.left = Math.max(4, left) + "px";
        tip.style.top = "14px";
        aria(i);
      }
      function hide() { xh.setAttribute("visibility", "hidden"); tip.hidden = true; }
      function idx(clientX) {
        var m = rects || measure();
        var vx = (clientX - m.s.left) / m.s.width * VW;
        return Math.max(0, Math.min(n - 1, Math.floor((vx - L) / (R - L) * n)));
      }
      function pointAt(clientX) {
        lastX = clientX;
        if (raf) return;
        raf = requestAnimationFrame(function () { raf = 0; cur = idx(lastX); show(cur); });
      }
      hit.addEventListener("pointerenter", function () { rects = null; measure(); });
      hit.addEventListener("pointermove", function (ev) { pointAt(ev.clientX); });
      hit.addEventListener("pointerdown", function (ev) { rects = null; measure(); cur = idx(ev.clientX); show(cur); });  // 轻点：显示点到的那天
      hit.addEventListener("pointerleave", function (ev) { if (ev.pointerType === "mouse") { rects = null; hide(); } });
      svg.addEventListener("focus", function () { rects = null; show(cur); });
      svg.addEventListener("blur", function () { rects = null; hide(); });
      fig.addEventListener("scroll", function () { rects = null; hide(); }, { passive: true });
      window.addEventListener("resize", function () { rects = null; }, { passive: true });
      svg.addEventListener("keydown", function (ev) {
        var step = ev.shiftKey ? 20 : 1;
        if (ev.key === "ArrowLeft" || ev.key === "ArrowDown") cur = Math.max(0, cur - step);
        else if (ev.key === "ArrowRight" || ev.key === "ArrowUp") cur = Math.min(n - 1, cur + step);
        else if (ev.key === "PageDown") cur = Math.max(0, cur - 20);
        else if (ev.key === "PageUp") cur = Math.min(n - 1, cur + 20);
        else if (ev.key === "Home") cur = 0;
        else if (ev.key === "End") cur = n - 1;
        else if (ev.key === "Escape") { hide(); return; }
        else return;
        ev.preventDefault(); rects = null; show(cur);
      });
      aria(cur);
    });
  }
  // 窄屏上横向滚动的时间线默认停在最右端（截止日一侧）
  function toEnd(fig) { if (fig && fig.scrollWidth > fig.clientWidth) fig.scrollLeft = fig.scrollWidth; }
  Array.prototype.forEach.call(document.querySelectorAll(".lg2-x"), function (x) {   // 左边还有更早的日子时，左缘渐隐
    var f = function () { x.classList.toggle("more", x.scrollLeft > 2); };
    x.addEventListener("scroll", f, { passive: true }); toEnd(x); f();
  });

  // ---------------------------------------------------------------- 区间页签：全部 / 近 250 个交易日
  var tabs = document.querySelector("#timeline .seg[role=tablist]");
  if (tabs) {
    tabs.hidden = false;
    var btns = tabs.querySelectorAll("[role=tab]");
    var sel = function (b) {
      Array.prototype.forEach.call(btns, function (x) {
        var on = x === b;
        x.setAttribute("aria-selected", on ? "true" : "false");
        x.tabIndex = on ? 0 : -1;
        document.getElementById(x.getAttribute("aria-controls")).classList.toggle("js-hide", !on);
      });
      // 文字摘要跟着页签换成同一张图的那一句
      Array.prototype.forEach.call(document.querySelectorAll("#timeline .fig-sum[data-for]"), function (p) {
        p.classList.toggle("js-hide", p.getAttribute("data-for") !== b.getAttribute("aria-controls"));
      });
      if (tip) tip.hidden = true;
      toEnd(document.getElementById(b.getAttribute("aria-controls")));
    };
    Array.prototype.forEach.call(btns, function (b, i) {
      b.addEventListener("click", function () { sel(b); });
      b.addEventListener("keydown", function (ev) {
        var j = ev.key === "ArrowRight" ? (i + 1) % btns.length : ev.key === "ArrowLeft" ? (i + btns.length - 1) % btns.length :
          ev.key === "Home" ? 0 : ev.key === "End" ? btns.length - 1 : -1;
        if (j < 0) return;
        ev.preventDefault(); btns[j].focus(); sel(btns[j]);
      });
    });
    // 窄屏默认看近 250 个交易日，全历史挤在小屏上读不清
    if (window.matchMedia && window.matchMedia("(max-width: 700px)").matches) sel(btns[btns.length - 1]);
  }

  // ---------------------------------------------------------------- 02 年历：指着某天换读数行；点某一年（或某一天）把主图切到那一年
  // 图形是生成好的 SVG，这里只认位置：每行的 data-d 是「当年第几个交易日,全部历史里第几天,连续几天」，几段用分号隔开
  (function () {
    var box = document.getElementById("tl-years"), rd = document.getElementById("yc-rd");
    if (!box || !rd || !D) return;
    var cols = +box.getAttribute("data-cols"), N = D.date.length, home = rd.innerHTML;
    var rows = Array.prototype.map.call(box.querySelectorAll(".yc-r[data-d]"), function (r) {
      var seg = r.getAttribute("data-d").split(";").map(function (x) { return x.split(",").map(Number); }), z = seg[seg.length - 1];
      return { y: r.getAttribute("data-y"), el: r, s: r.querySelector(".yc-s"), seg: seg, a: seg[0][1], b: z[1] + z[2] - 1 };
    });
    var cur = box.querySelector(".yc-cur"), at = -1, dayWin = -1;   // 冰蓝细线：正在看的那天，没指着时在截止日
    function show(i) {
      if (i === at) return;
      at = i;
      var d = i < 0 ? N - 1 : i, r = rows.filter(function (x) { return d >= x.a && d <= x.b; })[0];
      if (!r) return;
      r.seg.forEach(function (g) { if (d >= g[1] && d < g[1] + g[2]) cur.style.left = (g[0] + d - g[1] + 0.5) / cols * 100 + "%"; });
      if (cur.parentNode !== r.s) r.s.appendChild(cur);
      if (i < 0) { rd.innerHTML = home; return; }
      var nm = D.cell[d].slice(2), sm = D.sem[d], b = function (t) { var e = document.createElement("b"); e.textContent = t; return e; };
      var kv = function (k, v) { var e = document.createElement("span"); e.textContent = k + " "; e.appendChild(b(v)); return e; };
      rd.textContent = "";
      rd.appendChild(b(D.date[d])); rd.appendChild(b(D.cell[d] + (sm.indexOf(nm) === 0 ? sm.slice(nm.length) : " " + sm)));
      rd.appendChild(kv("趋势分", fmt(D.trend[d], 2, true))); rd.appendChild(kv("温度分", fmt(D.temp[d], 2)));
    }
    function dayAt(r, x) {   // 鼠标位置 → 全部历史里第几天；落在没有数据的地方是 −1
      var q = r.s.getBoundingClientRect(), j = Math.floor((x - q.left) / q.width * cols), d = -1;
      r.seg.forEach(function (g) { if (j >= g[0] && j < g[0] + g[2]) d = g[1] + j - g[0]; });
      return d;
    }
    function go(r, d, key) {
      if (ecState < 0) return;
      withCharts(function (C) { C.span(r.a, r.b, d); if (d < 0) say("主图已切到 " + r.y + " 年"); });   // 真的切过去了才播报
      if (key) document.getElementById("tlx-chart").focus({ preventScroll: true });   // 键盘：焦点跟到图上，接着用 ← → 逐日看
      document.querySelector(".tlx-g1").scrollIntoView({ block: "start", behavior: reduce ? "auto" : "smooth" });
    }
    rows.forEach(function (r) {
      var touch = false;
      r.s.addEventListener("pointermove", function (e) { show(dayAt(r, e.clientX)); });
      r.s.addEventListener("pointerdown", function (e) { touch = e.pointerType !== "mouse"; show(dayAt(r, e.clientX)); });
      r.s.addEventListener("pointerleave", function (e) { if (e.pointerType === "mouse") show(dayWin); });
      if (noEc) return;   // 没有交互图时没有可切的主图，年份只是文字
      r.s.addEventListener("click", function (e) { var d = dayAt(r, e.clientX); if (!touch && d >= 0) go(r, d, false); });   // 触屏轻点只看读数，切换用年份按钮
      var h = r.el.querySelector(".yc-y"), b = document.createElement("button");
      b.type = "button"; b.className = "yc-b"; b.textContent = r.y; b.setAttribute("aria-label", r.y + " 年，主图切到这一年"); b.setAttribute("aria-pressed", "false");
      b.tabIndex = r === rows[0] ? 0 : -1;
      b.addEventListener("click", function (e) { go(r, -1, e.detail === 0); });
      b.addEventListener("focus", function () { rows.forEach(function (x) { x.b1.tabIndex = x === r ? 0 : -1; }); });
      b.addEventListener("keydown", function (e) {   // 二十个年份只占一个 Tab 停留点，上下键换年
        var k = rows.indexOf(r), j = e.key === "ArrowDown" ? k + 1 : e.key === "ArrowUp" ? k - 1 : e.key === "Home" ? 0 : e.key === "End" ? rows.length - 1 : -1;
        if (j < 0 || j >= rows.length) return;
        e.preventDefault(); rows[j].b1.focus();
      });
      h.textContent = ""; h.appendChild(b); r.b1 = b;
    });
    box.classList.toggle("is-on", !noEc);
    window.addEventListener("ms:noec", function () {   // 图表库没加载成功：年份退回文字
      rows.forEach(function (r) { if (r.b1) { r.b1.parentNode.textContent = r.y; r.b1 = null; } });
      box.classList.remove("is-on");
    });
    window.addEventListener("ms:day", function (e) { if (e.detail.view === "timeline") show(dayWin = e.detail.i); });
    window.addEventListener("ms:win", function (e) {
      if (e.detail.view !== "timeline" || noEc || ecState < 0) return;
      rows.forEach(function (r) { r.b1.setAttribute("aria-pressed", e.detail.s === r.a && e.detail.e === r.b ? "true" : "false"); });
    });
    window.addEventListener("ms:cell", function (e) { box.setAttribute("data-hl", e.detail.c || ""); });
  })();

  // ---------------------------------------------------------------- 表格与图的滚动容器：不需要横滑时不占 Tab 停留点
  var scrollers = Array.prototype.slice.call(document.querySelectorAll(".tw[tabindex]"));
  scrollers.forEach(function (w) { w.setAttribute("data-label", w.getAttribute("aria-label") || ""); });   // 名称先记下，重新需要横滑时再加回去
  function checkScroll() {
    if (!scrollers) return;  // 初次选格时还没取到容器列表
    // 先把所有容器的尺寸读完，再统一改属性，避免读写交错触发多次布局
    var over = scrollers.map(function (w) { return w.scrollWidth > w.clientWidth + 1; });
    scrollers.forEach(function (w, i) {
      if (over[i]) { w.setAttribute("tabindex", "0"); w.setAttribute("role", "region"); if (w.getAttribute("data-label")) w.setAttribute("aria-label", w.getAttribute("data-label")); }
      else { w.removeAttribute("tabindex"); w.removeAttribute("role"); w.removeAttribute("aria-label"); }
    });
  }
  var rs = 0;
  window.addEventListener("resize", function () { clearTimeout(rs); rs = setTimeout(checkScroll, 150); }, { passive: true });

  // ---------------------------------------------------------------- 分布大图：指到（或点到）哪一格，图上亮一列，旁边写这一格的范围和两组各几天、占多少
  Array.prototype.forEach.call(document.querySelectorAll(".gx-b"), function (f) {
    var pl = f.querySelector(".gx-pl"), cur = f.querySelector(".gx-cur"), out = f.querySelector(".gx-rd");
    var lo = +f.getAttribute("data-lo"), st = +f.getAttribute("data-st");
    var ks = ["u", "d"].map(function (k) {
      var h = f.getAttribute("data-" + k).split(",").map(Number);
      return { h: h, n: h.reduce(function (a, b) { return a + b; }, 0), nm: f.getAttribute("data-n" + k) };
    });
    var n = ks[0].h.length;
    function at(e) {
      var r = pl.getBoundingClientRect(), i = Math.floor((e.clientX - r.left) / r.width * n);
      if (i < 0 || i >= n) return off();
      cur.hidden = false;
      cur.style.left = i / n * 100 + "%"; cur.style.width = 100 / n + "%";
      out.hidden = false;
      out.textContent = [fmt(lo + i * st, 0, true) + "% ~ " + fmt(lo + (i + 1) * st, 0, true) + "%"].concat(ks.map(function (k) {
        return k.nm + " " + k.h[i] + " 天" + (k.n ? " · " + fmt(k.h[i] / k.n * 100, 1) + "%" : ""); })).join("\n");
      var left = i > n / 2;   // 写在亮的那一列朝里的一边，不出图
      out.style.left = left ? "auto" : (i + 1) / n * 100 + "%"; out.style.right = left ? (n - i) / n * 100 + "%" : "auto";
    }
    function off() { cur.hidden = out.hidden = true; }
    pl.addEventListener("pointermove", at);
    pl.addEventListener("pointerdown", at);
    pl.addEventListener("pointerleave", function (e) { if (e.pointerType === "mouse") off(); });   // 手指抬起后读数留着
  });

  // ---------------------------------------------------------------- 矩阵指标切换：换的是格里最大的那个数
  var mxTools = document.querySelector(".mx-tools"), mxEl = document.querySelector(".mx");
  if (mxTools && mxEl) {
    mxTools.hidden = false;
    mxTools.addEventListener("click", function (e) {
      var b = e.target.closest && e.target.closest("button[data-metric]");
      if (!b) return;
      var m = b.getAttribute("data-metric");
      mxEl.setAttribute("data-metric", m);
      Array.prototype.forEach.call(mxTools.querySelectorAll("button[data-metric]"), function (x) { x.setAttribute("aria-pressed", x === b ? "true" : "false"); });
      say("格里最大的数换成" + b.textContent + (m === "share" ? "" : "，后段"));
    });
  }

  // ---------------------------------------------------------------- 转移矩阵：「次数 / 行占比」切换；悬停或聚焦一格时高亮它所在的行头和列头
  var tmTools = document.querySelector(".tm-tools");
  if (tmTools) {
    tmTools.hidden = false;
    tmTools.addEventListener("click", function (e) {
      var b = e.target.closest && e.target.closest("button[data-tm]");
      if (!b) return;
      var k = b.getAttribute("data-tm");
      Array.prototype.forEach.call(tmTools.querySelectorAll("button[data-tm]"), function (x) { x.setAttribute("aria-pressed", x === b ? "true" : "false"); });
      say(k === "p" ? "转移矩阵显示行占比" : "转移矩阵显示次数");
      Array.prototype.forEach.call(document.querySelectorAll(".tm td[data-n]"), function (td) {
        var sr = td.querySelector(".sr");
        // 底色跟着显示的数走：次数模式按次数（生成时写好的 --a），行占比模式按占比
        if (!td.hasAttribute("data-a")) td.setAttribute("data-a", td.style.getPropertyValue("--a"));
        var p = parseFloat(td.getAttribute("data-p"));
        td.style.setProperty("--a", k === "p" ? (p > 0 ? Math.round(10 + 55 * p / 100) + "%" : "0%") : td.getAttribute("data-a"));
        td.firstChild && td.firstChild.nodeType === 3 ? (td.firstChild.nodeValue = td.getAttribute("data-" + k)) : td.insertBefore(document.createTextNode(td.getAttribute("data-" + k)), sr);
      });
    });
    var hlOff = function () { Array.prototype.forEach.call(document.querySelectorAll(".tm .hl"), function (x) { x.classList.remove("hl"); }); };
    document.addEventListener("mouseover", function (e) {
      var td = e.target.closest && e.target.closest(".tm tbody td");
      hlOff();
      if (!td) return;
      var tr = td.parentNode, i = Array.prototype.indexOf.call(tr.children, td);
      tr.children[0].classList.add("hl");
      var th = td.closest("table").querySelector("thead tr").children[i];
      if (th) th.classList.add("hl");
      td.classList.add("hl");
    });
  }

  // ---------------------------------------------------------------- 指标拆解的分段导航：标出吸顶条下面正在看的那一段；宽屏上 A、B 左右并排，两个一起标
  var segLinks = Array.prototype.slice.call(document.querySelectorAll('.seg-links a[href^="#subitems-"]'));
  if (segLinks.length && "IntersectionObserver" in window) {
    var secs = segLinks.map(function (a) { return document.getElementById(a.getAttribute("href").slice(1)); });
    var seen = {}, bar = parseFloat(getComputedStyle(segLinks[0].closest("nav")).top) || 0;   // 顶栏的高度（--top）
    var io = new IntersectionObserver(function (es) {
      es.forEach(function (e) { seen[e.target.id] = e.isIntersecting; });
      var on = secs.filter(function (x) { return x && seen[x.id]; });
      secs.forEach(function (x, i) {
        if (on.length && on.indexOf(x) >= 0 && x.offsetTop === on[0].offsetTop) segLinks[i].setAttribute("aria-current", "true"); else segLinks[i].removeAttribute("aria-current");
      });
    }, { rootMargin: -(bar + 56) + "px 0px -55% 0px" });
    secs.forEach(function (x) { if (x) io.observe(x); });
  }

  // ---------------------------------------------------------------- 术语就地释义：点带虚下划线的术语，就地弹出方法页里的那一条（同一份文字，不另写一份）
  // 浏览器不支持 popover 时，它就是一个跳到方法页的普通链接
  var canPop = typeof HTMLElement !== "undefined" && "popover" in HTMLElement.prototype;
  var tp = null, tpFor = null, tpClosed = 0;
  if (canPop) Array.prototype.forEach.call(document.querySelectorAll("a[data-def]"), function (a) { a.setAttribute("aria-expanded", "false"); });   // 读屏先知道它会就地展开
  function closeDef() { if (tp && tp.matches(":popover-open")) tp.hidePopover(); }
  document.addEventListener("click", function (e) {
    var a = e.target.closest && e.target.closest("a[data-def]");
    if (!a || !canPop) return;
    var src = document.getElementById(a.getAttribute("href").slice(1));
    if (!src) return;
    e.preventDefault();
    if (!tp) {
      tp = document.createElement("div");
      tp.id = "tp"; tp.className = "tp"; tp.tabIndex = -1;
      tp.setAttribute("popover", "auto"); tp.setAttribute("role", "note");
      document.body.appendChild(tp);
      tp.addEventListener("toggle", function (ev) {
        if (ev.newState !== "closed") return;
        tpClosed = Date.now();
        if (tpFor) { tpFor.setAttribute("aria-expanded", "false"); if (tp.contains(document.activeElement)) tpFor.focus({ preventScroll: true }); }
      });
    }
    if (tpFor === a && Date.now() - tpClosed < 300) return;   // 再点同一个术语：刚才那一下已经把它关了，不重新打开
    tp.textContent = "";
    var body = document.createElement("p");
    body.innerHTML = src.innerHTML;
    Array.prototype.forEach.call(body.querySelectorAll("[id]"), function (x) { x.removeAttribute("id"); });
    var more = document.createElement("a");
    more.className = "lk"; more.href = a.getAttribute("href"); more.textContent = "在方法页查看这一条";
    tp.appendChild(body); tp.appendChild(more);
    tp.setAttribute("aria-label", a.textContent.trim() + "的定义");
    tpFor = a;
    a.setAttribute("aria-expanded", "true"); a.setAttribute("aria-controls", "tp");
    tp.showPopover();
    // 弹在术语所在的那一格下面，不盖住它解释的那个数；先读几何，再一次写位置
    var r = (a.closest(".fx-l > div") || a).getBoundingClientRect(), w = tp.offsetWidth, h = tp.offsetHeight;
    var left = Math.max(12, Math.min(window.innerWidth - w - 12, r.left)), top = r.bottom + 8;
    if (top + h > window.innerHeight - 12) top = Math.max(12, r.top - h - 8);
    tp.style.left = left + "px"; tp.style.top = top + "px";
    tp.focus({ preventScroll: true });
  });
  window.addEventListener("hashchange", closeDef);
  window.addEventListener("scroll", closeDef, { passive: true });

  // ---------------------------------------------------------------- ⓘ 提示（12-09）：开关由浏览器原生处理（popovertarget：点、回车、触屏轻点、Esc），
  // 这里只做两件事：打开时贴在按钮旁边；鼠标悬停 120ms 打开、移开 200ms 关（悬停打开的再点一下就钉住，不会被点关）
  function tipBtn(t) { return document.querySelector('[popovertarget="' + t.id + '"]'); }
  function placeTip(b, t, fit) {
    var r = b.getBoundingClientRect(), V = msView(), W = V[0], H = V[1];
    if (V[2]) r = { left: r.top, top: window.innerWidth - r.right, bottom: window.innerWidth - r.left };   // 图横过来时提示也横着弹：先按横过来的方向算，最后换回屏幕坐标
    t.classList.toggle("is-rot", V[2]);
    t.style.inset = "auto"; t.style.margin = "0";
    var w = fit ? t.offsetWidth : 0, h = fit ? t.offsetHeight : 0;
    var left = Math.max(12, Math.min(W - w - 12, r.left - 8)), top = r.bottom + 6;
    if (fit && top + h > H - 12) top = Math.max(12, r.top - h - 6);
    t.style.left = (V[2] ? window.innerWidth - top : left) + "px"; t.style.top = (V[2] ? left : top) + "px";
  }
  document.addEventListener("beforetoggle", function (e) {
    var t = e.target;
    if (!t.classList || !t.classList.contains("tpi")) return;
    var b = tipBtn(t);
    if (b) b.classList.toggle("is-open", e.newState === "open");
    if (e.newState === "open" && b) placeTip(b, t, false);   // 先按按钮位置放好，显示出来以后再按实际大小调一次
  }, true);
  var tipsOpen = 0;   // 开着的提示个数：滚动时只有开着提示才去查、去关（12-09 复核 B：原来每次滚动都查一遍全文）
  document.addEventListener("toggle", function (e) {
    var t = e.target;
    if (!t.classList || !t.classList.contains("tpi")) return;
    if (e.newState === "open") { tipsOpen++; var b = tipBtn(t); if (b) placeTip(b, t, true); }
    else { tipsOpen = Math.max(0, tipsOpen - 1); t.removeAttribute("data-hover"); }
  }, true);
  var tipT = 0;
  function openTips() { if (!canPop) return []; try { return document.querySelectorAll(".tpi:popover-open"); } catch (e) { return []; } }
  document.addEventListener("pointerover", function (e) {
    if (e.pointerType !== "mouse" || !e.target.closest) return;
    var b = e.target.closest(".ti"), t = e.target.closest(".tpi");
    if (t) { clearTimeout(tipT); return; }
    if (!b) return;
    var tp = document.getElementById(b.getAttribute("popovertarget"));
    clearTimeout(tipT);
    if (!canPop || !tp || tp.matches(":popover-open")) return;
    tipT = setTimeout(function () { tp.showPopover(); tp.setAttribute("data-hover", ""); }, 120);
  });
  document.addEventListener("pointerout", function (e) {
    if (e.pointerType !== "mouse" || !e.target.closest) return;
    var from = e.target.closest(".ti, .tpi"), to = e.relatedTarget && e.relatedTarget.closest ? e.relatedTarget.closest(".ti, .tpi") : null;
    if (!from || to) return;
    clearTimeout(tipT);
    tipT = setTimeout(function () {
      Array.prototype.forEach.call(openTips(), function (t) { if (t.hasAttribute("data-hover")) t.hidePopover(); });
    }, 200);
  });
  document.addEventListener("click", function (e) {
    var b = e.target.closest && e.target.closest(".ti");
    if (!b) return;
    var tp = document.getElementById(b.getAttribute("popovertarget"));
    if (tp && tp.hasAttribute("data-hover") && tp.matches(":popover-open")) { e.preventDefault(); tp.removeAttribute("data-hover"); }   // 悬停打开的：点一下钉住
  }, true);
  function closeTips() { Array.prototype.forEach.call(openTips(), function (t) { t.hidePopover(); }); }
  window.addEventListener("hashchange", closeTips);
  window.addEventListener("scroll", function () { if (tipsOpen) closeTips(); }, { passive: true });

  // ---------------------------------------------------------------- 「怎么看」导览（12-09）：顶栏按钮、键盘 ?、地址 #help 都能打开；
  // 原生 <dialog> 圈住焦点、Esc 关；关掉后焦点回到打开它的地方，地址里的 #help 换回当前页（不多留一条历史）
  var guideEl = document.getElementById("help"), guideFrom = null, guideNav = false;
  function openGuide() {
    if (!guideEl || guideEl.open) return;
    guideFrom = document.activeElement;
    closeTips();
    if (guideEl.showModal) guideEl.showModal(); else guideEl.setAttribute("open", "");
  }
  if (guideEl) {
    guideEl.addEventListener("close", function () {
      if (location.hash === "#help") {
        var a = document.querySelector("main > .view.is-active");
        history.replaceState(history.state, "", "#" + (a ? a.id : "today"));
      }
      var back = guideFrom && guideFrom !== document.body && guideFrom.focus && document.contains(guideFrom) ? guideFrom : null;
      if (!back) { var av = document.querySelector("main > .view.is-active"); back = av && av.querySelector("h2"); }   // 带 #help 直接打开、或 Safari 点按钮不给焦点：回到本页标题，不落在页面最前（12-09 复核 B）
      if (!guideNav && back) back.focus({ preventScroll: true });
      guideNav = false;
    });
    guideEl.addEventListener("click", function (e) {
      if (e.target === guideEl) {   // 点在对话框外面（遮罩）才关；点在对话框留白处不关
        var r = guideEl.getBoundingClientRect();
        if (e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom) guideEl.close();
        return;
      }
      if (e.target.closest && e.target.closest('a[href^="#"]')) { guideNav = true; guideEl.close(); }   // 点了某一页：关掉导览，交给路由
    });
  }
  document.addEventListener("click", function (e) {
    var a = e.target.closest && e.target.closest("[data-guide]");
    if (!a || !guideEl) return;
    e.preventDefault();
    openGuide();
  });
  document.addEventListener("keydown", function (e) {
    if (full || e.key !== "?" || e.ctrlKey || e.metaKey || e.altKey || e.defaultPrevented) return;
    var t = e.target;
    if (t && (t.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName))) return;
    e.preventDefault();
    openGuide();
  });

  // ---------------------------------------------------------------- 图表全屏（用户 12-24 要求）：data-full 是要铺满的那一块的 id。
  // 先用样式把它铺满窗口（.is-full），再向浏览器要真正的全屏；不给（iPhone、嵌在别的页面里）就停在铺满窗口的样子，操作都一样。
  // 块不挪地方，按钮、勾选、读数照常用；原处放一个同样高的占位，退出后页面停在原来的位置。图自己听 ms:full 按新大小重画（charts.js、lib.js）
  // 手机、平板竖着拿时图横过来（用户 12-24）：能锁屏幕方向的（安卓）让系统转成横屏；锁不了的（iPhone）把这一块转 90 度铺满（html.full-rot），真把手机横过来就不再转。
  // 三个类都只在全屏时有，按横过来以后的宽高算：full-rot 转了 90 度，full-low 矮（≤520，手机横着），full-nar 窄（≤700，竖着没转）
  var full = null, coarse = !!(window.matchMedia && window.matchMedia("(pointer: coarse)").matches), back = null;
  function msView() { var r = doc.classList.contains("full-rot"), w = window.innerWidth, h = window.innerHeight; return r ? [h, w, true] : [w, h, false]; }
  window.msView = msView;   // charts.js、lib.js 量屏幕也用它
  function turn() {
    var old = doc.className, on = !!full;
    doc.classList.toggle("full-rot", on && !full.wait && coarse && window.innerHeight > window.innerWidth);
    var v = msView();
    doc.classList.toggle("full-low", on && v[1] <= 520);
    doc.classList.toggle("full-nar", on && v[0] <= 700 && v[1] > 520);
    return doc.className !== old;
  }
  // 转了 90 度以后浏览器不替里面的块滚动：手指沿图的上下方向划时自己滚；沿图的左右方向划照旧交给图（平移时间）
  var drag = null;
  function dragOn(e) {
    drag = null;
    if (!doc.classList.contains("full-rot") || e.touches.length !== 1) return;
    for (var n = e.target; n && n !== this.parentNode; n = n.parentNode)
      if (n.scrollHeight > n.clientHeight + 1 && /auto|scroll/.test(getComputedStyle(n).overflowY)) { drag = { el: n, top: n.scrollTop, x: e.touches[0].clientX, y: e.touches[0].clientY, on: 0 }; return; }
  }
  function dragMove(e) {
    if (!drag || e.touches.length !== 1) { drag = null; return; }
    var dx = e.touches[0].clientX - drag.x, dy = e.touches[0].clientY - drag.y;
    if (!drag.on) { if (Math.max(Math.abs(dx), Math.abs(dy)) < 6) return; if (Math.abs(dx) <= Math.abs(dy)) { drag = null; return; } drag.on = 1; }
    e.preventDefault(); e.stopPropagation();
    drag.el.scrollTop = drag.top + dx;
  }
  function dragBind(t, on) { var f = on ? "addEventListener" : "removeEventListener"; t[f]("touchstart", dragOn, { capture: true, passive: true }); t[f]("touchmove", dragMove, { capture: true, passive: false }); }
  function settle(f) { if (full === f && f.wait) { f.wait = false; if (turn()) fullTell(f.el, true); } }   // 锁方向有了结果（成或不成）
  function lockWide(f) {
    try { screen.orientation.lock("landscape").then(function () { f.locked = true; if (full !== f) unlock(f); setTimeout(function () { settle(f); }, 400); }, function () { settle(f); }); } catch (e) { settle(f); }
  }
  function unlock(f) { if (f.locked) try { screen.orientation.unlock(); } catch (e) { /* 退出全屏时系统已经解了 */ } }
  // 退出后回到原来的位置；屏幕方向过一会儿才转回来，转回来时再对一次
  function putBack(f) { if (window.innerWidth === f.w) window.scrollTo(0, f.y); else window.scrollBy(0, f.btn.getBoundingClientRect().top - f.top); }
  window.addEventListener("resize", function () {
    if (full) { if (turn()) { closeTips(); fullTell(full.el, true); } }
    else if (back && Date.now() < back.till) putBack(back);
  }, { passive: true });
  function fsNow() { return document.fullscreenElement || document.webkitFullscreenElement || null; }
  function fsLeave() { var f = document.exitFullscreen || document.webkitExitFullscreen; if (f && fsNow()) { try { var p = f.call(document); if (p && p.catch) p.catch(function () {}); } catch (e) { /* 已经退出 */ } } }
  function fullBtn(b, on) {
    b.querySelector(".fsb-t").textContent = on ? "退出全屏" : "全屏";
    b.querySelector("use").setAttribute("href", on ? "#i-shrink" : "#i-expand");
  }
  function sideOpen(t, on) {
    var b = t.querySelector("[data-side]");
    t.classList.toggle("is-side", on);
    if (b) b.setAttribute("aria-expanded", on ? "true" : "false");
  }
  function fullTell(t, on) { window.dispatchEvent(new CustomEvent("ms:full", { detail: { el: t, on: on } })); }
  function openFull(t, b) {
    if (full) closeFull();
    closeTips();
    var ph = document.createElement("div"), off = [], n, k;
    ph.style.height = t.offsetHeight + "px"; ph.setAttribute("aria-hidden", "true");
    // 背后的内容键盘和读屏都不该走到（播报区除外）
    for (n = t; n && n !== document.body; n = n.parentNode) {
      for (k = n.parentNode.firstElementChild; k; k = k.nextElementSibling) {
        if (k !== n && k !== live && !k.inert && !/^(SCRIPT|STYLE)$/.test(k.tagName) && k.getAttribute("role") !== "status") { k.inert = true; off.push(k); }
      }
    }
    var rq = t.requestFullscreen || t.webkitRequestFullscreen, me1;
    full = me1 = { el: t, btn: b, ph: ph, off: off, y: window.scrollY, w: window.innerWidth, top: b.getBoundingClientRect().top, real: false,
      fs: coarse ? doc : t,   // 触屏上让整页进全屏：浏览器不许全屏的那个元素自己旋转
      wait: !!(coarse && t.requestFullscreen && window.screen && screen.orientation && screen.orientation.lock) };
    t.parentNode.insertBefore(ph, t);
    t.classList.add("is-full");
    if (coarse) dragBind(t, true);
    doc.classList.add("has-full");
    turn();
    fullBtn(b, true);
    fullTell(t, true);
    say("图已全屏，按 Esc 退出");
    if (rq) try {
      var p = rq.call(full.fs);
      if (p && p.then) p.then(function () { if (full !== me1) fsLeave(); else if (me1.wait) lockWide(me1); }, function () { settle(me1); });   // 还没进去就已经退出了
    } catch (e) { settle(me1); /* 不给全屏：停在铺满窗口 */ }
    if (full.wait) setTimeout(function () { settle(me1); }, 2000);   // 一直没有回音：自己转
  }
  function closeFull(moved) {   // moved：换页了，位置和焦点交给路由
    var f = full;
    if (!f) return;
    full = null;
    closeTips();
    f.off.forEach(function (k) { k.inert = false; });
    f.el.classList.remove("is-full");
    if (coarse) dragBind(f.el, false);
    sideOpen(f.el, false);
    doc.classList.remove("has-full");
    turn();
    fullBtn(f.btn, false);
    if (f.ph.parentNode) f.ph.parentNode.removeChild(f.ph);
    unlock(f);
    fsLeave();
    fullTell(f.el, false);
    if (moved) return;
    putBack(f);
    f.till = Date.now() + 1500; back = f;
    f.btn.focus({ preventScroll: true });
    say("已退出全屏");
  }
  document.addEventListener("click", function (e) {
    var b = e.target.closest && e.target.closest("[data-full], [data-side]");
    if (!b) return;
    if (b.hasAttribute("data-side")) { if (full) { sideOpen(full.el, !full.el.classList.contains("is-side")); fullTell(full.el, true); } return; }
    var t = document.getElementById(b.getAttribute("data-full"));
    if (full && full.el === t) closeFull(); else if (t) openFull(t, b);
  });
  ["fullscreenchange", "webkitfullscreenchange"].forEach(function (n) {
    document.addEventListener(n, function () {
      if (!full) return;
      if (fsNow() === full.fs) full.real = true; else if (full.real && !fsNow()) closeFull();   // 浏览器自己退出的（Esc、F11、切走）
    });
  });
  // Esc 先于页面上别的 Esc（收起指标、解除固定）；开着提示时先关提示
  window.addEventListener("keydown", function (e) {
    if (!full || e.key !== "Escape" || openTips().length) return;
    e.preventDefault(); e.stopImmediatePropagation();
    closeFull();
  }, true);
  window.addEventListener("hashchange", function () { closeFull(true); });
  window.addEventListener("popstate", function () { closeFull(true); });

  // ---------------------------------------------------------------- 低频信号：两张单信号表按离阈值 / 按期望换次序（两种名次都写在行上，这里只挪行）；手机上先列几条，点一下看全部
  var lqTabs = Array.prototype.slice.call(document.querySelectorAll(".lq-one"));
  Array.prototype.forEach.call(document.querySelectorAll(".lq-sort button"), function (b) {
    b.addEventListener("click", function () {
      var k = "data-" + b.getAttribute("data-s");
      Array.prototype.forEach.call(b.parentNode.children, function (o) { o.setAttribute("aria-pressed", String(o === b)); });
      lqTabs.forEach(function (t) {
        var body = t.tBodies[0], rows = Array.prototype.slice.call(body.rows);
        rows.sort(function (x, y) { return x.getAttribute(k) - y.getAttribute(k); }).forEach(function (r) { body.appendChild(r); });
      });
      say("已" + b.textContent + "排");
    });
  });
  Array.prototype.forEach.call(document.querySelectorAll(".lq-more"), function (b) {
    b.hidden = false;
    b.addEventListener("click", function () { b.previousElementSibling.classList.add("all"); b.hidden = true; });
  });

  if ("scrollRestoration" in history) history.scrollRestoration = "manual";
  // 浏览器会在加载完后按 #id 自己滚一次；直达视图或矩阵格时回到顶部，直达分区（如 #subitems-confirm）时保留
  window.addEventListener("load", function () {
    var t = null;
    try { t = location.hash ? document.getElementById(decodeURIComponent(location.hash.slice(1))) : null; } catch (e) { t = null; }
    if (!t || t.id === "help" || t.classList.contains("view") || t.classList.contains("mc")) window.scrollTo(0, 0);
  });
  route(false);
  checkScroll();
  window.addEventListener("hashchange", checkScroll);
  document.addEventListener("toggle", function (e) { if (e.target && e.target.tagName === "DETAILS") checkScroll(); }, true);  // 展开 <details> 后表格才有宽度（提示的开关不用重量，12-09 复核 B）
})();
