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
  function route(fromUser) {
    var id = "";
    try { id = decodeURIComponent(location.hash.slice(1)); } catch (e) { id = ""; }
    var target = id ? document.getElementById(id) : null;
    var view = viewOf(target) || views[0];
    if (!target || !viewOf(target)) target = view;
    var changed = !view.classList.contains("is-active");
    views.forEach(function (v) { v.classList.toggle("is-active", v === view); });
    links.forEach(function (a) {
      if (a.getAttribute("data-view") === view.id) a.setAttribute("aria-current", "page");
      else a.removeAttribute("aria-current");
    });
    document.title = (view.getAttribute("data-title") || "") + " · " + baseTitle;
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
      target.scrollIntoView({ block: "start" });
    }
  }
  window.addEventListener("hashchange", function () { route(true); });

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
    if (el && focus) el.focus({ preventScroll: true });
  }
  // 用户选格后把地址改成 #grid-cN（不新增历史记录），链接可直接分享到这一格
  function pickCell(n, focus) {
    selectCell(n, focus);
    if (history.replaceState && location.hash !== "#grid-c" + n) history.replaceState(null, "", "#grid-c" + n);
  }
  if (cells.length) {
    var now = document.querySelector(".mx .mc.now");
    selectCell(now ? +now.getAttribute("data-cell") : 1, false);
    cells.forEach(function (c) {
      c.addEventListener("click", function () { pickCell(+c.getAttribute("data-cell"), false); });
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

  // ---------------------------------------------------------------- 时间线读数
  var el = document.getElementById("hover-data");
  var D = null;
  try { D = el ? JSON.parse(el.textContent) : null; } catch (e) { D = null; }
  var tip = document.querySelector("#timeline .tip");
  function fmt(v, d, sign) {
    if (v === null || v === undefined || isNaN(v)) return "—";
    if (Math.abs(v) < 0.5 * Math.pow(10, -d)) { v = 0; sign = false; }
    var s = (sign && v > 0 ? "+" : "") + v.toFixed(d);
    return s.replace("-", "−");
  }
  function row(k, v) {
    var r = document.createElement("div"); r.className = "r";
    var a = document.createElement("span"); a.textContent = k;
    var b = document.createElement("span"); b.textContent = v;
    r.appendChild(a); r.appendChild(b); return r;
  }
  function show(svg, fig, i, n) {
    var g = D.date.length - n + i;
    var L = +svg.dataset.l, R = +svg.dataset.r;
    var x = L + (i + 0.5) * (R - L) / n;
    var xh = svg.querySelector(".xh");
    xh.setAttribute("x1", x); xh.setAttribute("x2", x); xh.setAttribute("visibility", "visible");
    tip.textContent = "";
    var h = document.createElement("b"); h.textContent = D.date[g] + "  " + D.cell[g];
    tip.appendChild(h);
    var s = document.createElement("div"); s.textContent = D.sem[g] + (D.dir[g] ? "（" + D.dir[g] + "）" : ""); tip.appendChild(s);
    tip.appendChild(row("趋势分", fmt(D.trend[g], 2, true)));
    tip.appendChild(row("温度分", fmt(D.temp[g], 2)));
    tip.appendChild(row("置信度", fmt(D.conf[g], 2)));
    tip.appendChild(row("加权全A", fmt(D.wa[g], 1)));
    tip.appendChild(row("等权全A", fmt(D.ew[g], 1)));
    tip.hidden = false;
    var wrap = tip.parentNode;
    var sb = svg.getBoundingClientRect(), wb = wrap.getBoundingClientRect();
    var px = sb.left - wb.left + (x / svg.viewBox.baseVal.width) * sb.width;
    var left = px + 14;
    if (left + tip.offsetWidth > wb.width - 4) left = px - tip.offsetWidth - 14;
    tip.style.left = Math.max(4, left) + "px";
    tip.style.top = "14px";
  }
  function hide(svg) {
    svg.querySelector(".xh").setAttribute("visibility", "hidden");
    tip.hidden = true;
  }
  if (D && tip) {
    Array.prototype.forEach.call(document.querySelectorAll("svg.tl"), function (svg) {
      var fig = svg.parentNode;
      var n = +svg.dataset.n;
      var cur = n - 1;
      var hit = svg.querySelector(".hit");
      svg.setAttribute("tabindex", "0");
      svg.setAttribute("aria-describedby", "tl-help");
      function idx(ev) {
        var pt = svg.createSVGPoint(); pt.x = ev.clientX; pt.y = ev.clientY;
        var p = pt.matrixTransform(svg.getScreenCTM().inverse());
        var L = +svg.dataset.l, R = +svg.dataset.r;
        return Math.max(0, Math.min(n - 1, Math.floor((p.x - L) / (R - L) * n)));
      }
      hit.addEventListener("pointermove", function (ev) { cur = idx(ev); show(svg, fig, cur, n); });
      hit.addEventListener("pointerleave", function () { hide(svg); });
      svg.addEventListener("focus", function () { show(svg, fig, cur, n); });
      svg.addEventListener("blur", function () { hide(svg); });
      fig.addEventListener("scroll", function () { hide(svg); }, { passive: true });
      svg.addEventListener("keydown", function (ev) {
        var step = ev.shiftKey ? 20 : 1;
        if (ev.key === "ArrowLeft") cur = Math.max(0, cur - step);
        else if (ev.key === "ArrowRight") cur = Math.min(n - 1, cur + step);
        else if (ev.key === "Home") cur = 0;
        else if (ev.key === "End") cur = n - 1;
        else return;
        ev.preventDefault(); show(svg, fig, cur, n);
      });
    });
  }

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
      if (tip) tip.hidden = true;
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

  route(false);
})();
