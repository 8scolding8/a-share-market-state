/* 研究工作台的交互：视图路由、时间线读数与键盘、区间页签、矩阵选格。
   没有这段脚本时页面照样完整可读（六个视图依次显示，两张时间线、九个格子的详情都显示）。ES2017，无依赖。 */
(function () {
  "use strict";
  var doc = document.documentElement;
  doc.classList.add("js");
  var views = Array.prototype.slice.call(document.querySelectorAll("main > .view"));
  var links = Array.prototype.slice.call(document.querySelectorAll("a[data-view]"));
  var baseTitle = document.title;

  // ---------------------------------------------------------------- 视图路由（hash 驱动，前进后退天然可用）
  function viewOf(el) {
    while (el && !(el.classList && el.classList.contains("view"))) el = el.parentNode;
    return el && el.classList ? el : null;
  }
  var firstRoute = true;
  function route(fromUser) {
    var id = "";
    try { id = decodeURIComponent(location.hash.slice(1)); } catch (e) { id = ""; }
    var target = id ? document.getElementById(id) : null;
    if (id && !target) history.replaceState(history.state, "", "#today");   // 链接里的位置不存在：落到总览，地址栏不留错的锚点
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
    document.title = (view.getAttribute("data-title") || "") + " · " + baseTitle;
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
  }
  // 后退 / 前进时回到离开那一页时的位置：每条历史记录在 state 里记下滚动位置
  var backY = null, sv = 0;
  function saveY() { if (history.replaceState) history.replaceState({ y: Math.round(window.scrollY) }, ""); }
  window.addEventListener("popstate", function (e) { backY = e.state && typeof e.state.y === "number" ? e.state.y : null; });
  window.addEventListener("scroll", function () { clearTimeout(sv); sv = setTimeout(saveY, 200); }, { passive: true });
  document.addEventListener("click", function (e) {
    var a = e.target.closest && e.target.closest('a[href^="#"]');
    if (a) saveY();
  }, true);
  window.addEventListener("hashchange", function () { route(true); });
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
  function selectCell(n, focus) {
    var el = null;
    cells.forEach(function (c) {
      var on = +c.getAttribute("data-cell") === n;
      c.setAttribute("aria-checked", on ? "true" : "false");
      c.tabIndex = on ? 0 : -1;
      if (on) el = c;
    });
    details.forEach(function (d) { d.classList.toggle("is-sel", +d.getAttribute("data-cell") === n); });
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
    if (history.replaceState && location.hash !== "#grid-c" + n) history.replaceState(null, "", "#grid-c" + n);
  }
  // 窄屏（详情排在网格下方）点选后，详情若在可视区外就滚进来；减少动效时直接跳
  var reduce = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  function revealDetail() {
    var d = document.querySelector(".mx-detail .md.is-sel");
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
        ["加权全A", fmt(wa, 1) + "（起点 = 100：" + fmt(wa / wa0 * 100, 1) + "）"],
        ["等权全A", fmt(ew, 1) + "（起点 = 100：" + fmt(ew / ew0 * 100, 1) + "）"]]
    };
  }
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
        var o = readout(g0 + i, g0);
        svg.setAttribute("aria-valuenow", String(i + 1));
        var g = g0 + i, nm = D.cell[g].slice(2), sem = D.sem[g];
        sem = sem.indexOf(nm) === 0 ? sem.slice(nm.length) : "，" + sem;
        svg.setAttribute("aria-valuetext", D.date[g] + " " + D.cell[g] + sem + (D.dir[g] ? "，过渡方向 " + D.dir[g] : "")
          + "；趋势分 " + fmt(D.trend[g], 2, true) + "，温度分 " + fmt(D.temp[g], 2));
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

  // ---------------------------------------------------------------- 表格与图的滚动容器：不需要横滑时不占 Tab 停留点
  var scrollers = Array.prototype.slice.call(document.querySelectorAll(".tw[tabindex]"));
  function checkScroll() {
    if (!scrollers) return;  // 初次选格时还没取到容器列表
    // 先把所有容器的尺寸读完，再统一改属性，避免读写交错触发多次布局
    var over = scrollers.map(function (w) { return w.scrollWidth > w.clientWidth + 1; });
    scrollers.forEach(function (w, i) {
      if (over[i]) { w.setAttribute("tabindex", "0"); w.setAttribute("role", "region"); }
      else { w.removeAttribute("tabindex"); w.removeAttribute("role"); w.removeAttribute("aria-label"); }
    });
  }
  var rs = 0;
  window.addEventListener("resize", function () { clearTimeout(rs); rs = setTimeout(checkScroll, 150); }, { passive: true });

  if ("scrollRestoration" in history) history.scrollRestoration = "manual";
  // 浏览器会在加载完后按 #id 自己滚一次；直达视图或矩阵格时回到顶部，直达分区（如 #subitems-confirm）时保留
  window.addEventListener("load", function () {
    var t = null;
    try { t = location.hash ? document.getElementById(decodeURIComponent(location.hash.slice(1))) : null; } catch (e) { t = null; }
    if (!t || t.classList.contains("view") || t.classList.contains("mc")) window.scrollTo(0, 0);
  });
  route(false);
  checkScroll();
  window.addEventListener("hashchange", checkScroll);
  document.addEventListener("toggle", checkScroll, true);  // 展开 <details> 后表格才有宽度
})();
