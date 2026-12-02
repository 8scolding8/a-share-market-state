/* 时间线悬停读数与时间范围页签。没有这段脚本时页面照样完整可读（两张图都显示）。ES2017。 */
(function () {
  "use strict";
  document.documentElement.classList.add("js");
  // 吸顶页头的实际高度（手机上会折成两三行），供锚点跳转留出位置
  function setTop() {
    var t = document.querySelector(".top");
    if (t) document.documentElement.style.setProperty("--toph", t.offsetHeight + "px");
  }
  setTop();
  window.addEventListener("resize", setTop);
  if (location.hash) {
    var target = document.getElementById(location.hash.slice(1));
    if (target) target.scrollIntoView();
  }
  var el = document.getElementById("hover-data");
  if (!el) return;
  var D;
  try { D = JSON.parse(el.textContent); } catch (e) { return; }
  var N = D.date.length;
  var tip = document.querySelector("#timeline .tip");

  function fmt(v, d, sign) {
    if (v === null || v === undefined || isNaN(v)) return "—";
    var s = (sign && v > 0 ? "+" : "") + v.toFixed(d);
    return s.replace("-", "−");
  }
  function row(k, v) {
    var r = document.createElement("div"); r.className = "r";
    var a = document.createElement("span"); a.textContent = k;
    var b = document.createElement("span"); b.textContent = v;
    r.appendChild(a); r.appendChild(b); return r;
  }
  function show(svg, fig, i, n, clientX) {
    var off = N - n;
    var g = off + i;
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
    if (tip.parentNode !== fig) fig.appendChild(tip);
    var sw = svg.getBoundingClientRect().width;
    var px = (x / +svg.viewBox.baseVal.width) * sw;   // 图在可横向滚动的容器里，用内容坐标
    var lo = fig.scrollLeft, hi = fig.scrollLeft + fig.clientWidth;
    var left = px + 14;
    if (left + tip.offsetWidth > hi) left = px - tip.offsetWidth - 14;
    tip.style.left = Math.max(lo, left) + "px";
    tip.style.top = "8px";
  }
  function hide(svg) {
    svg.querySelector(".xh").setAttribute("visibility", "hidden");
    tip.hidden = true;
  }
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
  var help = document.createElement("p");
  help.id = "tl-help"; help.className = "small muted";
  help.textContent = "鼠标移到图上看每日读数；键盘聚焦图后用 ← → 逐日移动，Shift 加速，Home / End 到两端。";
  var leg = document.querySelector("#timeline .legend");
  if (leg) leg.parentNode.insertBefore(help, leg.nextSibling);

  // 页签：全部 / 近 250 个交易日
  var tabs = document.querySelector("#timeline .tabs");
  if (tabs) {
    tabs.hidden = false;
    var btns = tabs.querySelectorAll("[role=tab]");
    function sel(b) {
      Array.prototype.forEach.call(btns, function (x) {
        var on = x === b;
        x.setAttribute("aria-selected", on ? "true" : "false");
        x.tabIndex = on ? 0 : -1;
        document.getElementById(x.getAttribute("aria-controls")).classList.toggle("js-hide", !on);
      });
      tip.hidden = true;
    }
    Array.prototype.forEach.call(btns, function (b, i) {
      b.addEventListener("click", function () { sel(b); });
      b.addEventListener("keydown", function (ev) {
        var j = ev.key === "ArrowRight" ? (i + 1) % btns.length : ev.key === "ArrowLeft" ? (i + btns.length - 1) % btns.length :
          ev.key === "Home" ? 0 : ev.key === "End" ? btns.length - 1 : -1;
        if (j < 0) return;
        ev.preventDefault(); btns[j].focus(); sel(btns[j]);
      });
    });
  }
})();
