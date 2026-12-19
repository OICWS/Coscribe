// This script runs inside the dashboard so both the panel and a standalone export have the
// same controls. A closing-tag sequence here would end the script element that embeds it.
(function () {
  var c = window.coscribe || { datasets: {}, figures: {} };
  var css = document.createElement("style");
  css.textContent =
    ".cs-why{position:fixed;z-index:2147483646;width:22px;height:22px;padding:0;border-radius:11px;" +
    "border:1px solid rgba(0,0,0,.15);background:#fff;color:#4f6ef7;font:600 13px/20px system-ui," +
    "sans-serif;cursor:pointer;box-shadow:0 1px 4px rgba(0,0,0,.15);display:none}" +
    ".cs-pop{position:fixed;z-index:2147483647;max-width:320px;background:#fff;color:#1f2328;" +
    "border:1px solid rgba(0,0,0,.12);border-radius:10px;box-shadow:0 6px 24px rgba(0,0,0,.18);" +
    "padding:12px 14px;font:13px/1.45 system-ui,'Segoe UI','Microsoft YaHei',sans-serif;display:none}" +
    ".cs-pop b{font-weight:600}.cs-pop .cs-k{color:#6b7280;font-size:12px}" +
    ".cs-pop div+div{margin-top:4px}.cs-pop b+div{margin-top:2px}";
  document.head.appendChild(css);
  var why = document.createElement("button");
  why.className = "cs-why";
  why.textContent = "i";
  why.title = "Where this comes from";
  var pop = document.createElement("div");
  pop.className = "cs-pop";
  pop.setAttribute("role", "dialog");
  // A visible hover button must still precede the data in the tab order.
  document.body.prepend(why);
  document.body.appendChild(pop);
  const bindings = "[data-figure],[data-source]";
  var target = null;
  var anchor = null;

  function add(tag, text, cls) {
    var el = document.createElement(tag);
    if (cls) el.className = cls;
    el.textContent = text;
    pop.appendChild(el);
    return el;
  }
  function line(key, value) {
    var row = document.createElement("div");
    var label = document.createElement("span");
    label.className = "cs-k";
    label.textContent = key + " ";
    row.appendChild(label);
    row.appendChild(document.createTextNode(value));
    pop.appendChild(row);
  }
  function describe(el) {
    pop.textContent = "";
    var ids = [];
    var figure = el.getAttribute("data-figure");
    if (figure) {
      var f = c.figures[figure] || {};
      add("b", f.label || figure);
      if (f.formula) line("Formula", f.formula);
      ids = f.from || [];
    }
    var source = el.getAttribute("data-source");
    if (source) ids = [source];
    ids.forEach(function (id) {
      var d = c.datasets[id] || {};
      add("div", "").appendChild(document.createElement("b")).textContent = d.title || id;
      if (d.source) line("Source", d.source);
      if (d.updated) line("Updated", d.updated);
      line("Rows", String((d.rows || []).length));
    });
    if (!pop.childNodes.length) add("div", "No dataset is named for this.", "cs-k");
  }
  // Only clamp along an edge. If the button cannot fit beyond that edge,
  // switch sides rather than pushing it back over the figure or heading.
  function beside(r, w, h) {
    var gap = 4;
    var right = innerWidth - w - gap;
    var bottom = innerHeight - h - gap;
    var y = Math.max(gap, Math.min(bottom, r.top));
    var x = Math.max(gap, Math.min(right, r.right - w));
    if (r.right + gap <= right) return [r.right + gap, y];
    if (r.left - gap - w >= gap) return [r.left - gap - w, y];
    if (r.top - gap - h >= gap) return [x, r.top - gap - h];
    if (r.bottom + gap <= bottom) return [x, r.bottom + gap];
    return null;
  }
  function place() {
    if (why.style.display !== "block") return;
    var w = why.offsetWidth, h = why.offsetHeight;
    var spot = beside(target.getBoundingClientRect(), w, h);
    // A table can fill the viewport. In that case work around the hovered
    // cell's contents, keeping the table itself as the provenance target.
    if (!spot) {
      var range = document.createRange();
      range.selectNodeContents(anchor);
      spot = beside(range.getBoundingClientRect(), w, h);
    }
    if (!spot) spot = [innerWidth - w - 4, innerHeight - h - 4];
    why.style.left = spot[0] + "px";
    why.style.top = spot[1] + "px";
  }
  function show(el, point) {
    target = el;
    anchor = point;
    why.style.display = "block";
    place();
  }
  document.addEventListener("mouseover", function (e) {
    const t = e.target;
    if (!t.closest || t === why || t.closest(".cs-pop")) return;
    const el = t.closest(bindings);
    if (el) show(el, t);
  });
  document.querySelectorAll(bindings).forEach(function (el) {
    // Leave the page's own controls, editing shortcuts and explicit tab order alone.
    if (el.tabIndex >= 0 || el.hasAttribute("tabindex") || el.isContentEditable) return;
    el.tabIndex = 0;
    if (!el.hasAttribute("aria-description"))
      el.setAttribute("aria-description", "Press Enter to show where this comes from.");
    el.addEventListener("focus", function () {
      pop.style.display = "none";
      // Tabbing below the fold scrolls first, which dismisses the previous button.
      requestAnimationFrame(function () {
        if (document.activeElement === el) show(el, el);
      });
    });
    el.addEventListener("blur", function (e) {
      if (e.relatedTarget === why) return;
      pop.style.display = "none";
      why.style.display = "none";
    });
    el.addEventListener("keydown", function (e) {
      if (e.target !== el || e.defaultPrevented) return;
      if (e.key === "Escape") pop.style.display = "none";
      if (e.key !== "Enter") return;
      e.preventDefault();
      // A mouseover since Tab may have moved the shared button to another source.
      show(el, el);
      why.click();
    });
  });
  addEventListener("resize", place);
  why.addEventListener("click", function (e) {
    e.stopPropagation();
    if (!target) return;
    describe(target);
    pop.style.display = "block";
    var r = why.getBoundingClientRect();
    pop.style.left = Math.max(8, Math.min(innerWidth - pop.offsetWidth - 8, r.right - pop.offsetWidth)) + "px";
    pop.style.top = Math.max(8, Math.min(innerHeight - pop.offsetHeight - 8, r.bottom + 6)) + "px";
  });
  document.addEventListener("click", function (e) {
    if (!pop.contains(e.target) && e.target !== why) pop.style.display = "none";
  });
  addEventListener(
    "scroll",
    function () {
      why.style.display = "none";
      pop.style.display = "none";
    },
    true,
  );
})();
