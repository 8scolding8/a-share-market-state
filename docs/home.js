/* 01 市场总览的联动：日带选中哪一天，答案、条件、两个分数、状态平面、侧栏的环、圆盘和水位一起换成那一天。
   每一天的文字和图形片段由 mstate/site/home.py 算好（home-data.js），这里只换上去，不做任何判断。没有这段脚本时页面停在截止日，照样完整可读。
   换日子只有 render(i, how) 一个入口。how：point 点选（数字滚动、大字短促模糊）、drag 拖动（只走位移，数字直接换）、key 键盘和 init 打开页面（直接到位）。ES2017。 */
(function boot(again) {
  "use strict";
  var H = window.MSHome, U = window.__MSU || {}, say = U.say || function () {}, doc = document.documentElement, me = document.querySelector("script[data-nf]");
  var $ = function (id) { return document.getElementById(id); }, all = function (s, r) { return Array.prototype.slice.call((r || document).querySelectorAll(s)); };
  var today = $("today"), grid = $("hx-grid"), tape = $("hx-tape");
  if (!today || !grid) { doc.classList.remove("hx-wait"); return; }
  if (!again) fixed();
  if (!H) { doc.classList.remove("hx-wait"); if (!again) noDays(); return; }   // 往日数据没读到：页面停在截止日，写清楚，给「再读一次」

  // ---------------------------------------------------------------- 不靠往日数据的几样：读没读到都要能用，只接一次
  function keep(move) { var f = document.activeElement; move(); if (f && f !== document.activeElement && f !== document.body) f.focus({ preventScroll: true }); }   // 挪节点会丢焦点，挪完放回
  function fixed() {
    $("hx-more").addEventListener("click", function () { var on = tape.classList.toggle("open"); this.setAttribute("aria-expanded", String(on)); this.firstElementChild.textContent = on ? "收起明细" : "逐日明细"; });

    // 手机上把日带挪到答案正下方：拖日子时手指上面就是会变的答案。挪的是节点，Tab 和读屏的顺序跟着对
    var narrow = window.matchMedia("screen and (max-width: 960px)"), slot = $("hx-slot");   // 日带在宽屏的位置；窄屏第一次挪动写在页面里（home.py 的 TAPE_UP）
    function place() { keep(function () { if (narrow.matches) $("hx-ans").after(tape); else slot.before(tape); }); }
    if (narrow.addEventListener) narrow.addEventListener("change", place); else narrow.addListener(place);
    place();

    // 主图：勾选排不到图旁边时（正文不到 1053 宽，同 style.css 的 .mc-grid），读数和图排到勾选前面（同「历史时间线」）：勾完抬眼就是图，点图时读数紧挨着图。挪的也是节点。
    // 看正文宽不看窗口：侧栏收放也会变，shell.js 收放完会补发一次 resize
    var side = document.querySelector("#ovm-pane .mc-side"), fig = document.querySelector("#ovm-pane .mc-box"), read = $("ovm-read");
    function stack() {
      if (!side || !fig || !read) return;
      var one = (U.pageW ? U.pageW() : window.innerWidth) < 1053;
      if (one !== (side.previousElementSibling === fig)) keep(function () { if (one) side.before(read, fig); else { side.append(read); side.after(fig); } });
    }
    stack(); window.addEventListener("resize", stack, { passive: true });
  }

  // ---------------------------------------------------------------- 往日数据没读到：截止日的结论写在页面里，照样能看；只是换不了日子
  function noDays() {
    var src = document.querySelector('script[src*="home-data"]'), prev = $("hx-prev"), txt = $("hx-day").textContent.slice(0, 5) + " 的结论可用 · 暂时换不了日子";
    var f = document.createElement("div"), m = f.appendChild(document.createElement("span")), b = f.appendChild(document.createElement("button"));
    f.className = "hx-fail"; m.setAttribute("role", "status"); m.textContent = txt; b.type = "button"; b.textContent = "再读一次";
    tape.classList.add("nodata"); prev.setAttribute("aria-disabled", "true"); tape.querySelector("header").after(f);
    function tell() { if (tape.classList.contains("nodata")) say(txt); }
    function bad() { m.textContent = txt; b.removeAttribute("aria-disabled"); }
    prev.addEventListener("click", tell);
    b.addEventListener("click", function () {
      if (!src || b.getAttribute("aria-disabled") === "true") return;
      m.style.minWidth = m.getBoundingClientRect().width + "px";   // 字变短时按钮不跟着跑
      m.textContent = "正在再读一次"; b.setAttribute("aria-disabled", "true");
      var s = document.createElement("script"), u = src.getAttribute("src");
      s.src = u + (u.indexOf("?") < 0 ? "?" : "&") + "r=" + Date.now();
      s.onerror = function () { s.remove(); bad(); };
      s.onload = function () {
        s.remove();
        if (!window.MSHome) { bad(); return; }   // 读到了，但内容不完整
        var had = f.contains(document.activeElement);
        f.remove(); tape.classList.remove("nodata"); prev.removeAttribute("aria-disabled");
        boot(true);
        if (had) grid.focus({ preventScroll: true });
        say("往日数据读到了，可以换日子");
      };
      document.head.appendChild(s);
    });
  }

  var N = H.days.length, cur = N - 1, side = H.days[N - 1], marks = all("[data-i]", grid), html = {};
  var reduce = window.matchMedia("(prefers-reduced-motion: reduce)"), fine = window.matchMedia("(hover: hover) and (pointer: fine)");
  function md(d) { return d.slice(5); }
  function onHome() { return today.classList.contains("is-active"); }

  // ---------------------------------------------------------------- 数字滚动：Number Flow（docs/vendor/）。只有点选另一天才滚；库没读到、减少动效、键盘和拖动时直接换字
  // 滚完就换回普通文字：平时页面上没有自定义元素，复制、查找、读屏读到的都是那个数本身
  var NF = null, asked = false;
  function loadNF() {
    if (asked || reduce.matches || !me || !me.getAttribute("data-nf")) return;
    asked = true;
    var s = document.createElement("script"); s.src = me.getAttribute("data-nf"); s.onload = function () { NF = window.NumberFlow && window.NumberFlow.canAnimate !== false ? window.NumberFlow : null; };
    document.head.appendChild(s);
  }
  // 位数、正负号都照页面上写好的那串字拆，不另外格式化：滚完和不滚看到的是同一串字
  function split(t) {
    var m = /^([−+]?)(\d+)(?:\.(\d+))?$/.exec(t), p = [];
    if (!m) return null;
    if (m[1]) p.push({ type: m[1] === "+" ? "plusSign" : "minusSign", value: m[1] });
    p.push({ type: "integer", value: m[2] });
    if (m[3]) p.push({ type: "decimal", value: "." }, { type: "fraction", value: m[3] });
    return NF.formatToData(+t.replace("−", "-"), { formatToParts: function () { return p; } });
  }
  // 新的数先按普通文字写好，排版、读屏、复制用的都是它；滚动的那份叠在上面，放进尺寸定死的小层里，它自己反复量宽度时不会牵动整页重排。
  // roll 只记下要滚哪几个，flush 一次量完、一次滚起来
  var rolls = [];
  function roll(el, old, txt, how) {
    if (!el) return;
    if (el._r) el._r();
    el.textContent = txt;
    if (how === "point" && NF && !reduce.matches && old !== txt) rolls.push([el, old, txt]);
  }
  function flush() {
    var q = rolls.map(function (x) { var r = x[0].getBoundingClientRect(); return { el: x[0], a: split(x[1]), b: split(x[2]), w: r.width, h: r.height, on: r.width && r.bottom > 0 && r.top < innerHeight }; }).filter(function (x) { return x.on && x.a && x.b; });
    rolls = [];
    q.forEach(function (x) {
      var box = document.createElement("span"), nf = document.createElement("number-flow"), k = { duration: 240, easing: "cubic-bezier(.23, 1, .32, 1)" };
      box.className = "hx-nf"; box.setAttribute("aria-hidden", "true"); box.style.cssText = "width:" + x.w + "px;height:" + x.h + "px;line-height:" + x.h + "px";
      nf.transformTiming = k; nf.spinTiming = k; nf.opacityTiming = { duration: 160, easing: "ease-out" }; nf.batched = true;
      box.appendChild(nf); nf.data = x.a; x.nf = nf;
      x.el.classList.add("hx-rolling"); x.el.appendChild(box);
      var end = function () { clearTimeout(t); x.el._r = null; box.remove(); x.el.classList.remove("hx-rolling"); }, t = setTimeout(end, 330);
      x.el._r = end;
    });
    q.forEach(function (x) { x.nf.willUpdate(); });
    q.forEach(function (x) { x.nf.data = x.b; });
    q.forEach(function (x) { x.nf.didUpdate(); });
  }

  // ---------------------------------------------------------------- 换字、换块
  function word(el, h, how) {
    if (el.innerHTML === h) return;
    el.innerHTML = h;
    if (how === "point" && !reduce.matches && el.animate) el.animate([{ filter: "blur(5px)", opacity: 0.25 }, { filter: "none", opacity: 1 }], { duration: 180, easing: "cubic-bezier(.23, 1, .32, 1)" });
  }
  // 整块换：内容没变就不动；键盘焦点在里面时，换完放回同一个控件，控件没了交给日带
  function block(el, h) {
    if (!el || html[el.id] === h) return;
    var f = el.contains(document.activeElement) ? document.activeElement : null, key = f && (f.getAttribute("popovertarget") || f.getAttribute("href") || f.id);
    html[el.id] = h; el.innerHTML = h;
    if (f) {
      var to = all("a[href], button", el).filter(function (x) { return (x.getAttribute("popovertarget") || x.getAttribute("href") || x.id) === key; })[0];
      (to || grid).focus({ preventScroll: true });
    }
  }
  function score(k, s, o, how) {
    var box = $("hx-" + k + "r");
    roll($("hx-" + k + "v"), o.v, s.v, how);
    $("hx-" + k + "l").innerHTML = s.l; $("hx-" + k + "d").textContent = s.d;
    box.style.setProperty("--m", s.m);
    all("li", box).forEach(function (li, i) {
      var q = s.q[i];
      li.classList.toggle("na", q == null); li.children[1].style.setProperty("--q", q == null ? 0 : q); li.lastElementChild.textContent = s.t[i];
    });
  }

  // ---------------------------------------------------------------- 水位：点标签换指标，水涨落过去。清单、每天的数和字都由 mstate/site/tide.py 给
  // w[i] = [水面 0–1, 数, 名字, 名字下的小字, 说明]；H.tide[i] = 编号、单位、顶线、底线。读的人点过哪个，记在 localStorage 的 hx-tide（存编号，清单换了顺序也对得上）
  var tide = $("hx-tide"), tank = $("hx-tank"), water = $("hx-water"), tabs = tide ? all("[data-w]", tide) : [], TD = H.tide || [], railB = $("hx-rail"), pin = 0, seen = [0, null];
  function rail() { return parseFloat(getComputedStyle(doc).getPropertyValue("--side")) < 100; }
  // 名字、数、单位、两条线的字在同一下换掉，水随后走到位：任何时候看到的名字和数都是同一个指标
  function level(d, how) {
    if (!tide) return;
    var i = rail() ? 0 : pin, x = d.w[i], c = TD[i], none = x[0] == null, same = seen[0] === i, old = same && seen[1] ? seen[1] : x[1];
    seen = [i, x[1]];
    $("hx-tn").textContent = x[2]; $("hx-ts").textContent = x[3]; $("hx-tu").textContent = c.u; $("hx-hi").textContent = c.hi; $("hx-lo").textContent = c.lo; $("hx-tip-tide").textContent = x[4];
    roll($("hx-br"), old, x[1], how);
    tide.setAttribute("data-tip", x[2]); tide.setAttribute("data-tipv", none ? "没有读数" : x[1] + "% · " + c.u);
    tabs.forEach(function (b, j) { b.setAttribute("aria-pressed", String(j === i)); });
    tank.style.setProperty("--wt", how === "swap" ? ".9s" : how === "init" ? "0s" : "");   // 换指标时水走得慢，看得见它涨落；换日子按样式表的 0.32 秒；打开页面、改窗口宽度时直接到位
    tank.classList.toggle("none", none); water.style.setProperty("--w", none ? 0 : x[0]);
    window.dispatchEvent(new CustomEvent("hx:tide"));   // 鱼跟着水面走（fish.js）
  }
  if (tabs.length) {
    try { var k = localStorage.getItem("hx-tide"); TD.forEach(function (c, i) { if (c.c === k) pin = i; }); } catch (e) { /* 读不到就从第一个开始 */ }
    tide.querySelector(".hx-tb").addEventListener("click", function (e) {
      var b = e.target.closest("[data-w]");
      if (!b) return;
      pin = +b.getAttribute("data-w"); level(side, "swap");
      var x = side.w[pin]; say(x[2] + " " + (x[0] == null ? "没有读数" : x[1] + "%，" + TD[pin].u + (x[3] ? "，" + x[3] : "")));
      try { localStorage.setItem("hx-tide", TD[pin].c); } catch (x2) { /* 存不下就只管这一次 */ }
    });
    var railNow = function () { if ((rail() ? 0 : pin) !== seen[0]) level(side, "init"); };   // 窄栏写不下名字，只写站上 20 日线
    if (railB) railB.addEventListener("click", railNow);
    window.addEventListener("resize", railNow, { passive: true });
  }
  // 圆盘：侧栏和手机上各一份，一起换
  function dial(d) {
    var q = d.q;
    if (!q) return;
    all(".hx-er").forEach(function (a) {
      var s = a.querySelector(".hx-dial"), none = q[0] == null;
      a.classList.toggle("hot", !!q[2]); s.classList.toggle("hot", !!q[2]); a.classList.toggle("none", none); s.classList.toggle("none", none);
      s.style.setProperty("--v", none ? 0 : q[0]); s.querySelector(".rv").textContent = none ? "—" : Math.round(q[0] * 100);
      a.querySelector(".hx-ev").textContent = q[1]; a.querySelector(".hx-ed").textContent = q[3];
      var e = a.querySelector(".hx-es"); e.textContent = q[5]; e.classList.toggle("stop", !!q[6]);
      a.setAttribute("data-tipv", none ? "没有读数" : q[1] + "% · " + H.win + (q[5] ? " · " + q[5] : ""));
    });
    $("hx-el").textContent = q[4];
  }
  // 侧栏（九页共用）：只在总览跟着选中的那天走，到别的页就回到截止日
  function aside(d, how) { side = d; block($("hx-due"), d.due); level(d, how); dial(d); }

  // ---------------------------------------------------------------- 换一天
  var shown = H.days[N - 1];
  function still(on) { [tape, today.querySelector(".hx-hero"), $("hx-side")].forEach(function (x) { if (x) x.classList.toggle("hx-now", on); }); }
  // 分两步：pick 只动日带上的选中列和那一行日期，按下就有反应；整页的字和图放到下一帧（render），连着点、按住拖时只画最后一次
  function pick(i) {
    var d = H.days[i], late = i === N - 1;
    grid.style.setProperty("--i", i);
    marks.forEach(function (x) { x.classList.toggle("on", +x.getAttribute("data-i") === i); });
    grid.setAttribute("aria-valuenow", i + 1); grid.setAttribute("aria-valuetext", d.sayv);
    $("hx-day").textContent = md(d.d) + " 周" + d.wd;
    $("hx-prev").setAttribute("aria-disabled", String(!i)); $("hx-next").setAttribute("aria-disabled", String(late)); $("hx-back").hidden = late;
  }
  var due = 0;
  function later(how) {
    var id = ++due;
    requestAnimationFrame(function () { setTimeout(function () { if (id === due) render(cur, how); }, 0); });
  }
  function render(i, how) {
    var d = H.days[i], o = shown, late = i === N - 1, wait = d.k === "wait", cf = $("hx-cf");
    due++; rolls = [];
    $("hx-qs").textContent = late ? "今天在哪一格，确认了吗？" : md(d.d) + " 在哪一格，确认了吗？"; $("hx-asof").hidden = late;
    var pn = $("hx-note-p"); if (pn) pn.hidden = !late;   // 「少一项」说的是截止日

    word($("hx-no"), d.no, how); word($("hx-nm"), d.nm, how); cf.className = "hx-cf is-" + d.k; word(cf, d.cf, how);
    block($("hx-facts"), d.facts); if (U.markDefs) U.markDefs($("hx-facts"));
    roll($("hx-run"), o.run, d.run, how); roll($("hx-conf"), o.conf, d.conf, how); delete html["hx-facts"];
    block($("hx-due-m"), d.due); block($("hx-conds"), d.conds); $("hx-conds").classList.toggle("one", d.one);
    $("hx-tip-conf").textContent = d.tip[0]; $("hx-tip-sem").textContent = d.tip[1];
    score("t", d.t, o.t, how); score("m", d.m, o.m, how);
    var mt = $("hx-mt"); if (mt) { mt.style.setProperty("--w", d.br == null ? 0 : d.br); mt.querySelector("b").firstChild.nodeValue = d.br == null ? "—" : (d.br * 100).toFixed(1); }

    var p = d.p, dot = $("hx-dot");
    $("hx-buf").innerHTML = p.buf; $("hx-lab").innerHTML = H.labs[p.lab]; $("hx-dims").innerHTML = p.dims; $("hx-pd").textContent = p.desc;
    $("hx-trail").style.setProperty("--i", i);
    dot.style.transform = "translate(" + p.x + "px," + p.y + "px)"; dot.firstElementChild.classList.toggle("wait", wait);
    if (how === "point" && !reduce.matches && dot.animate) dot.firstElementChild.animate([{ transform: "scale(1.7)", opacity: 0.3 }, { transform: "none", opacity: 1 }], { duration: 300, easing: "cubic-bezier(.23, 1, .32, 1)" });
    all(".sp-a", today).forEach(function (a) { a.classList.toggle("now", +a.getAttribute("data-c") === d.c); });

    aside(d, how); shown = d;
    resetCopy(); flush();
    doc.classList.remove("hx-wait");
  }
  function write() {   // 地址里带着日期：刷新、转发都还是那一天。只改当前这条历史，不新增
    try {
      var u = new URLSearchParams(location.search), was = u.toString();
      if (cur === N - 1) u.delete("d"); else u.set("d", H.days[cur].d);
      var s = u.toString();
      if (s !== was) history.replaceState(history.state, "", location.pathname + (s ? "?" + s : "") + location.hash);
    } catch (e) { /* 双击打开时有的浏览器不让改地址栏，不影响看 */ }
  }
  function fromUrl() {
    var d = null;
    try { d = new URLSearchParams(location.search).get("d"); } catch (e) { d = null; }
    for (var i = 0; i < N; i++) if (H.days[i].d === d) return i;
    return N - 1;
  }
  function go(i, how) {
    i = Math.min(Math.max(i, 0), N - 1);
    if (i === cur) return;
    cur = i; still(how === "key"); pick(i); later(how); write();
    if (how === "key" ? document.activeElement !== grid : how === "point") say(H.days[i].say);   // 焦点在日带上时，滑块的取值自己会念
  }

  // ---------------------------------------------------------------- 日带：一整条是一个滑块，只占一个 Tab 停留点
  grid.tabIndex = 0;
  [["role", "slider"], ["aria-labelledby", "hx-tape-t"], ["aria-valuemin", 1], ["aria-valuemax", N], ["aria-valuenow", N], ["aria-valuetext", shown.sayv]].forEach(function (x) { grid.setAttribute(x[0], x[1]); });
  function at(e) { var c = marks[0].getBoundingClientRect(), z = marks[N - 1].getBoundingClientRect(), i = Math.floor((e.clientX - c.left) / ((z.right - c.left) / N)); return i < 0 ? -1 : Math.min(i, N - 1); }
  var press = null;
  grid.addEventListener("pointerdown", function (e) {
    if (e.button || !e.isPrimary) return;
    var i = at(e);
    if (i < 0) return;
    // 手指按下先不换：可能只是想往下滚。横着拖过 6px 或原地抬手才算；鼠标按下就换
    press = { id: e.pointerId, x: e.clientX, on: e.pointerType === "mouse" };
    if (press.on) { try { grid.setPointerCapture(e.pointerId); } catch (x) { /* 抓不住也不影响点选 */ } go(i, "point"); }
  });
  grid.addEventListener("pointermove", function (e) {
    var i = at(e);
    if (press && e.pointerId === press.id) {
      if (!press.on && Math.abs(e.clientX - press.x) > 6) { press.on = true; try { grid.setPointerCapture(e.pointerId); } catch (x) { /* 同上 */ } }
      if (press.on && i >= 0) go(i, "drag");
    }
    if (fine.matches && e.pointerType === "mouse") { grid.classList.toggle("hov", i >= 0 && i !== cur); grid.style.setProperty("--h", Math.max(i, 0)); }
  });
  grid.addEventListener("pointerup", function (e) { if (press && e.pointerId === press.id && !press.on) { var i = at(e); if (i >= 0) go(i, "point"); } press = null; });
  ["pointercancel", "lostpointercapture"].forEach(function (t) { grid.addEventListener(t, function () { press = null; }); });
  grid.addEventListener("pointerleave", function () { grid.classList.remove("hov"); });
  grid.addEventListener("keydown", function (e) {
    if (e.ctrlKey || e.metaKey || e.altKey) return;
    var k = { ArrowLeft: cur - 1, ArrowDown: cur - 1, ArrowRight: cur + 1, ArrowUp: cur + 1, PageDown: cur - 5, PageUp: cur + 5, Home: 0, End: N - 1 }[e.key];
    if (k == null) return;
    e.preventDefault(); go(k, "key");
  });
  tape.addEventListener("keydown", function (e) { if (e.key === "Escape" && cur !== N - 1 && !tape.querySelector(":popover-open")) { e.preventDefault(); go(N - 1, "key"); grid.focus({ preventScroll: true }); } });
  $("hx-prev").addEventListener("click", function (e) { go(cur - 1, e.detail ? "point" : "key"); });
  $("hx-next").addEventListener("click", function (e) { go(cur + 1, e.detail ? "point" : "key"); });
  $("hx-back").addEventListener("click", function (e) { go(N - 1, e.detail ? "point" : "key"); grid.focus({ preventScroll: true }); });   // 这颗按钮马上就藏起来，焦点交给日带

  // ---------------------------------------------------------------- 复制结论：跟着选中的那天
  var ct = 0;
  function resetCopy() { clearTimeout(ct); var b = $("hx-cp"); if (b) { b.classList.remove("on"); b.lastElementChild.textContent = "复制结论"; } }
  $("hx-conds").addEventListener("click", function (e) {
    var b = e.target.closest("#hx-cp"), i = cur;
    if (!b) return;
    var done = function (ok) { if (i !== cur) return; clearTimeout(ct); b.classList.toggle("on", ok); b.lastElementChild.textContent = ok ? "已复制" : "没复制上"; say(ok ? "已复制" + md(H.days[i].d) + "的结论" : "没复制上，浏览器没有允许"); ct = setTimeout(resetCopy, 1600); };
    if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(H.days[i].copy).then(function () { done(true); }, function () { done(false); }); else done(false);
  });

  // ---------------------------------------------------------------- 换页：侧栏在别的页写截止日；地址里的 d 时间线也用（它固定的那天），各写各的，离开和回来时交接
  var view = onHome() ? "today" : "", back = false;
  window.addEventListener("popstate", function (e) { back = !!(e.state && typeof e.state.y === "number"); });
  window.addEventListener("ms:view", function (e) {
    var id = e.detail.id, was = view, b = back;
    view = id; back = false;
    if (id === "today") {
      if (was === "today" && !b) return;
      var i = b ? fromUrl() : cur;   // 后退回来：听那条历史里的日期
      if (H.days[i] !== shown) { cur = i; still(true); pick(i); render(i, "init"); } else aside(H.days[cur], "init");
      write(); media();
    } else if (was === "today") {
      if (!b && cur !== N - 1) { var c = cur; cur = N - 1; write(); cur = c; }
      still(true); aside(H.days[N - 1], "init");
    }
  });

  // ---------------------------------------------------------------- 主图：时间段的选中底块；图在读、没读出来时图框里写清楚
  (function () {
    var s = document.querySelector("#ovm-bar .seg");
    if (!s || !window.MutationObserver) return;
    var t = document.createElement("i"); t.className = "hx-thumb"; t.setAttribute("aria-hidden", "true"); t.hidden = true; s.insertBefore(t, s.firstChild);
    var put = function () {
      var b = s.querySelector('[aria-pressed="true"]'), first = t.hidden;
      t.hidden = !b || !b.offsetWidth; s.classList.toggle("has-thumb", !t.hidden);
      if (t.hidden) return;
      t.style.transition = first || reduce.matches ? "none" : ""; t.style.setProperty("--x", b.offsetLeft + "px"); t.style.top = b.offsetTop + "px"; t.style.setProperty("--tw", b.offsetWidth + "px");
    };
    new MutationObserver(put).observe(s, { subtree: true, attributes: true, attributeFilter: ["aria-pressed"] });
    if (window.ResizeObserver) new ResizeObserver(put).observe(s);
    put();
  })();
  var box = document.querySelector("#ovm-pane .mc-box"), chart = $("ovm-chart"), load = null, failed = null;
  function drawn() { return !!(chart && chart.querySelector("canvas")); }
  function media() {
    if (!box || drawn() || !doc.classList.contains("ec")) { if (load) load.hidden = true; return; }
    if (!load) { load = document.createElement("div"); load.className = "hx-load"; load.appendChild(document.createElement("div")).textContent = "正在读 2007 年以来的走势"; box.appendChild(load); }
    load.hidden = false;
  }
  window.addEventListener("ms:win", function (e) { if (e.detail.view === "today" && load) load.hidden = true; });
  window.addEventListener("ms:ec", function () { if (failed) { var f = failed.contains(document.activeElement); failed.remove(); failed = null; if (f && chart) { chart.tabIndex < 0 ? grid.focus({ preventScroll: true }) : chart.focus({ preventScroll: true }); } } });
  window.addEventListener("ms:noec", function () {
    if (load) load.hidden = true;
    var fig = document.querySelector("#ovm-pane .mc-static");
    if (!fig) return;
    if (!failed) {
      failed = document.createElement("div"); failed.className = "hx-fail"; failed.setAttribute("role", "status");
      failed.appendChild(document.createElement("span")); var b = failed.appendChild(document.createElement("button")); b.type = "button";
      b.addEventListener("click", function () { if (!U.retryCharts || b.getAttribute("aria-disabled") === "true") return; failed.firstChild.textContent = "正在再读一次"; b.setAttribute("aria-disabled", "true"); setTimeout(function () { U.retryCharts(); media(); }, 60); });
      fig.parentNode.insertBefore(failed, fig);
    }
    failed.firstChild.textContent = "图没读出来 · 数字不受影响"; failed.lastChild.textContent = "再读一次"; failed.lastChild.removeAttribute("aria-disabled");
  });

  // ---------------------------------------------------------------- 开始
  if (onHome()) { var i0 = fromUrl(); if (i0 !== cur) { cur = i0; still(true); pick(i0); render(i0, "init"); } write(); media(); }
  if (pin && side === H.days[N - 1]) level(side, "init");   // 上次看的不是第一个：一打开就换过去
  doc.classList.remove("hx-wait");
  if (document.readyState === "complete") setTimeout(loadNF, 200); else window.addEventListener("load", function () { setTimeout(loadNF, 200); });
  grid.addEventListener("pointerenter", loadNF, { once: true });
})();
