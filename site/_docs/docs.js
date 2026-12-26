(function () {
  "use strict";
  var html = document.documentElement;
  /* docs/ is where this script was loaded from, so links work under any base path. */
  var root = new URL(".", document.currentScript.src).href;
  var lang = html.getAttribute("data-lang") || "en";
  var words = {};
  try { words = JSON.parse(document.getElementById("strings").textContent); } catch (e) {}

  /* A language picked in the menu is remembered, so docs/ opens in it next time. */
  document.querySelectorAll("#lang-menu a[data-lang]").forEach(function (a) {
    a.addEventListener("click", function () {
      try { localStorage.setItem("coscribe-docs-lang", a.getAttribute("data-lang")); } catch (e) {}
    });
  });

  /* Theme: the same stored key as the main site, so a choice made there holds here. */
  function setTheme(theme) {
    if (theme === "system") html.removeAttribute("data-theme");
    else html.setAttribute("data-theme", theme);
    try {
      if (theme === "system") localStorage.removeItem("coscribe-theme");
      else localStorage.setItem("coscribe-theme", theme);
    } catch (e) {}
  }
  document.getElementById("theme").addEventListener("click", function () {
    var cur = html.getAttribute("data-theme");
    var dark = cur ? cur === "dark" : matchMedia("(prefers-color-scheme: dark)").matches;
    setTheme(dark ? "light" : "dark");
  });

  var menu = document.getElementById("menu");
  menu.addEventListener("click", function () {
    var open = !document.body.classList.toggle("side-closed");
    menu.setAttribute("aria-expanded", String(open));
  });

  var narrow = matchMedia("(max-width: 1023px)");
  var drawer = document.getElementById("nav-drawer");
  var drawerOpen = document.getElementById("drawer-open");
  var drawerThemes = drawer.querySelectorAll("input[name='drawer-theme']");
  drawerOpen.addEventListener("click", function () {
    drawerThemes.forEach(function (radio) {
      radio.checked = radio.value === (html.getAttribute("data-theme") || "system");
    });
    // A back navigation can restore the selected destination on the page we left.
    drawer.querySelectorAll("select").forEach(function (select) {
      select.selectedIndex = Array.from(select.options).findIndex(function (o) { return o.defaultSelected; });
    });
    drawer.showModal();
    drawerOpen.setAttribute("aria-expanded", "true");
  });
  document.getElementById("drawer-close").addEventListener("click", function () { drawer.close(); });
  drawer.addEventListener("click", function (event) {
    if (event.target === drawer && event.clientX >= drawer.getBoundingClientRect().right) drawer.close();
  });
  drawer.addEventListener("close", function () {
    drawerOpen.setAttribute("aria-expanded", "false");
    if (narrow.matches) drawerOpen.focus();
  });
  drawerThemes.forEach(function (radio) {
    radio.addEventListener("change", function () { setTheme(radio.value); });
  });
  /* Use the generated routes in option order so editable labels and values never become URLs. */
  document.getElementById("drawer-language").addEventListener("change", function () {
    var target = docsDrawerNavigation.languages[this.selectedIndex];
    if (!target) return;
    try { localStorage.setItem("coscribe-docs-lang", target.code); } catch (e) {}
    location.assign(target.href);
  });
  document.getElementById("drawer-topic").addEventListener("change", function () {
    var href = docsDrawerNavigation.topics[this.selectedIndex];
    if (href) location.assign(href);
  });
  narrow.addEventListener("change", function () {
    if (drawer.open) drawer.close();
  });

  var topics = document.querySelectorAll(".topic-menu");
  function closeTopics(except) {
    topics.forEach(function (topic) {
      if (topic !== except) topic.open = false;
    });
  }
  topics.forEach(function (topic) {
    topic.addEventListener("toggle", function () {
      if (topic.open) closeTopics(topic);
    });
  });
  document.addEventListener("click", function (event) {
    if (!event.target.closest(".topic-menu")) closeTopics(null);
  });

  /* Dropdown menus (language, Markdown): one open at a time, closed by a click outside or Esc. */
  function closeMenus(except) {
    document.querySelectorAll("[aria-haspopup='menu'][aria-expanded='true']").forEach(function (btn) {
      if (btn === except) return;
      btn.setAttribute("aria-expanded", "false");
      document.getElementById(btn.getAttribute("aria-controls")).hidden = true;
    });
  }
  document.querySelectorAll("[aria-haspopup='menu']").forEach(function (btn) {
    btn.addEventListener("click", function (e) {
      e.stopPropagation();
      var open = btn.getAttribute("aria-expanded") === "true";
      closeTopics(null);
      closeMenus(btn);
      btn.setAttribute("aria-expanded", String(!open));
      document.getElementById(btn.getAttribute("aria-controls")).hidden = open;
    });
  });
  document.addEventListener("click", function (e) { if (!e.target.closest(".menu")) closeMenus(null); });

  /* A link icon on each heading, so a section can be sent to a colleague. */
  var link = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M10 13a5 5 0 0 0 7.5.5l3-3a5 5 0 0 0-7-7l-1.7 1.7"/><path d="M14 11a5 5 0 0 0-7.5-.5l-3 3a5 5 0 0 0 7 7l1.7-1.7"/></svg>';
  document.querySelectorAll(".prose h2[id], .prose h3[id]").forEach(function (h) {
    var a = document.createElement("a");
    a.className = "anchor";
    a.href = "#" + h.id;
    a.setAttribute("aria-label", words.anchor || "");
    a.innerHTML = link;
    h.appendChild(a);
  });

  /* Copy the page's Markdown, for pasting into a chat with an AI or a colleague. */
  var copy = document.getElementById("copy-md");
  if (copy) {
    var split = document.getElementById("md");
    var label = copy.querySelector("span");
    var original = label.textContent;
    var copyMarkdown = function () {
      closeMenus(null);
      fetch(copy.getAttribute("data-src"))
        .then(function (r) { if (!r.ok) throw new Error(r.status); return r.text(); })
        .then(function (text) { return navigator.clipboard.writeText(text); })
        .then(function () { split.classList.add("copied"); })
        .catch(function () { label.textContent = words.copy_failed || ""; })
        .finally(function () {
          setTimeout(function () { split.classList.remove("copied"); label.textContent = original; }, 2000);
        });
    };
    copy.addEventListener("click", copyMarkdown);
    split.querySelector("[data-action='copy']").addEventListener("click", copyMarkdown);
  }

  /* Ordinary quotes are requests a reader can reuse. Never copy the button or a callout. */
  document.querySelectorAll(".article .prose blockquote:not(.callout)").forEach(function (quote) {
    var text = quote.innerText.trim();
    var button = document.createElement("button");
    button.type = "button";
    button.className = "example-copy";
    button.textContent = words.copy_example;
    button.setAttribute("aria-live", "polite");
    button.addEventListener("click", async function () {
      try {
        await navigator.clipboard.writeText(text);
        button.textContent = words.copied;
      } catch (error) {
        var range = document.createRange();
        range.selectNodeContents(quote);
        range.setEndBefore(button);
        window.getSelection().removeAllRanges();
        window.getSelection().addRange(range);
        button.textContent = words.select_text;
      }
      setTimeout(function () { button.textContent = words.copy_example; }, 1800);
    });
    quote.appendChild(button);
  });

  /* "In this article": highlight the section being read. */
  var tocLinks = Array.prototype.slice.call(document.querySelectorAll(".toc a"));
  if (tocLinks.length) {
    var heads = tocLinks.map(function (a) { return document.getElementById(a.hash.slice(1)); });
    function followHeading() {
      var top = parseFloat(getComputedStyle(html).scrollPaddingTop) + 2;
      var current = heads.filter(function (h) { return h.getBoundingClientRect().top <= top; }).pop();
      // At the end several headings can share the same scroll position.
      if (scrollY + innerHeight >= html.scrollHeight - 1) {
        var target = heads.find(function (h) { return "#" + h.id === location.hash && h.getBoundingClientRect().top >= top - 4; });
        current = target || heads[heads.length - 1];
      }
      tocLinks.forEach(function (a, i) { a.classList.toggle("active", heads[i] === current); });
    }
    window.addEventListener("scroll", followHeading, { passive: true });
    window.addEventListener("hashchange", followHeading);
    window.addEventListener("resize", followHeading);
    followHeading();
  }

  /* Search: the whole index is small, so it loads on first focus and is searched in the page. */
  var q = document.getElementById("q");
  var box = document.getElementById("results");
  var searchDialog = document.getElementById("search-dialog");
  var searchToggle = document.getElementById("search-toggle");
  var find = document.getElementById("find");
  var previousFocus;
  function openSearch() {
    if (searchDialog.open) return;
    previousFocus = document.activeElement;
    closeTopics(null);
    closeMenus(null);
    searchDialog.showModal();
  }
  searchToggle.addEventListener("click", openSearch);
  if (find) find.addEventListener("click", openSearch);
  document.getElementById("search-close").addEventListener("click", function () { searchDialog.close(); });
  searchDialog.addEventListener("click", function (event) {
    if (event.target !== searchDialog) return;
    var box = searchDialog.getBoundingClientRect();
    if (event.clientX < box.left || event.clientX > box.right ||
        event.clientY < box.top || event.clientY > box.bottom) searchDialog.close();
  });
  searchDialog.addEventListener("close", function () {
    q.value = "";
    q.removeAttribute("aria-activedescendant");
    showResults(false);
    if (previousFocus) previousFocus.focus({ preventScroll: true });
  });
  var index = null;
  var sel = -1;

  function load() {
    if (index) return Promise.resolve(index);
    return fetch(new URL(lang + "/search.json", root).href).then(function (r) { return r.json(); }).then(function (d) { index = d; return d; });
  }
  function escape(s) {
    return s.replace(/[&<>"]/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]; });
  }
  function mark(s, terms) {
    var literal = terms.map(function (t) { return t.replace(/[.*+?^$()|[\]{}\\]/g, "\\$&"); });
    return s.split(new RegExp("(" + literal.join("|") + ")", "i")).map(function (part, i) {
      return i % 2 ? "<mark>" + escape(part) + "</mark>" : escape(part);
    }).join("");
  }
  function snippet(text, terms) {
    var low = text.toLowerCase();
    var at = -1;
    terms.some(function (t) { at = low.indexOf(t); return at >= 0; });
    if (at < 0) return text.slice(0, 120);
    var start = Math.max(0, at - 30);
    return (start ? "…" : "") + text.slice(start, start + 120);
  }
  function score(page, terms) {
    var total = 0;
    var t = page.t.toLowerCase(), h = page.h.join(" ").toLowerCase(), x = page.x.toLowerCase();
    for (var i = 0; i < terms.length; i++) {
      var term = terms[i], s = 0;
      if (t.indexOf(term) >= 0) s += 10;
      if (h.indexOf(term) >= 0) s += 4;
      if (x.indexOf(term) >= 0) s += 1 + Math.min(3, x.split(term).length - 2);
      if (!s) return 0;
      total += s;
    }
    return total;
  }
  function showResults(visible) {
    box.hidden = !visible;
    q.setAttribute("aria-expanded", String(visible));
  }
  function show() {
    var value = q.value.trim().toLowerCase();
    sel = -1;
    q.removeAttribute("aria-activedescendant");
    showResults(false);
    if (!value) return;
    var terms = value.split(/\s+/).filter(Boolean);
    load().then(function (pages) {
      if (!searchDialog.open || q.value.trim().toLowerCase() !== value) return;
      var hits = pages
        .map(function (p) { return { p: p, s: score(p, terms) }; })
        .filter(function (r) { return r.s > 0; })
        .sort(function (a, b) { return b.s - a.s; })
        .slice(0, 8);
      if (!hits.length) {
        var empty = document.createElement("div");
        empty.className = "empty";
        empty.textContent = (words.search_empty || "").replace("{q}", q.value.trim());
        box.replaceChildren(empty);
      } else {
        // The link is set as a property, not spliced into markup; only escaped text goes through innerHTML.
        box.replaceChildren.apply(box, hits.map(function (r, index) {
          var a = document.createElement("a");
          a.setAttribute("role", "option");
          a.setAttribute("aria-selected", "false");
          a.id = "search-result-" + index;
          a.href = new URL(r.p.u, root).href;
          a.innerHTML =
            (r.p.g ? '<div class="r-g">' + escape(r.p.g) + "</div>" : "") +
            '<div class="r-t">' + mark(r.p.t, terms) + "</div>" +
            '<div class="r-x">' + mark(snippet(r.p.x, terms), terms) + "</div>";
          return a;
        }));
      }
      showResults(true);
    });
  }
  function move(step) {
    if (box.hidden) return;
    var items = box.querySelectorAll("a");
    if (!items.length) return;
    if (sel < 0) sel = step > 0 ? 0 : items.length - 1;
    else sel = (sel + step + items.length) % items.length;
    items.forEach(function (a, i) { a.setAttribute("aria-selected", String(i === sel)); });
    q.setAttribute("aria-activedescendant", items[sel].id);
    items[sel].scrollIntoView({ block: "nearest" });
  }
  q.addEventListener("focus", load);
  q.addEventListener("input", show);
  q.addEventListener("keydown", function (e) {
    if (e.isComposing || e.keyCode === 229) return;
    if (e.key === "ArrowDown") { e.preventDefault(); move(1); }
    else if (e.key === "ArrowUp") { e.preventDefault(); move(-1); }
    else if (e.key === "Enter" && !box.hidden) {
      var items = box.querySelectorAll("a");
      var target = items[sel >= 0 ? sel : 0];
      if (target) location.href = target.href;
    }
  });
  document.addEventListener("keydown", function (e) {
    if (e.isComposing || e.keyCode === 229) return;
    var tag = (e.target.tagName || "").toLowerCase();
    if (e.key === "/" && !drawer.open && tag !== "input" && tag !== "textarea" && !e.target.isContentEditable) {
      e.preventDefault();
      openSearch();
    }
    if (e.key === "Escape") {
      var topic = document.querySelector(".topic-menu[open]");
      if (topic) {
        closeTopics(null);
        topic.querySelector("summary").focus();
      }
      var trigger = document.querySelector("[aria-haspopup='menu'][aria-expanded='true']");
      closeMenus(null);
      if (trigger) trigger.focus();
    }
  });
})();
