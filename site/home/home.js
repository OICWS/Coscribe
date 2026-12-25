(() => {
  const $ = selector => document.querySelector(selector);
  const all = selector => Array.from(document.querySelectorAll(selector));
  const zh = () => root.lang === "zh-CN";
  const t = (cn, en) => zh() ? cn : en;

  function store(key, value) {
    try { localStorage.setItem("coscribe-" + key, value); } catch {}
  }
  function setTheme(dark) {
    root.dataset.theme = dark ? "dark" : "light";
    $("#theme").setAttribute("aria-pressed", dark);
  }
  setTheme(root.dataset.theme === "dark");
  systemTheme.onchange = () => { if (!theme) setTheme(systemTheme.matches); };
  $("#theme").onclick = () => {
    setTheme(root.dataset.theme !== "dark");
    theme = root.dataset.theme;
    store("theme", theme);
  };

  const menu = $("#menu"), burger = $(".burger"), nav = $("#nav");
  function toggleMenu(open) {
    menu.hidden = !open;
    burger.setAttribute("aria-expanded", open);
  }
  burger.onclick = () => toggleMenu(menu.hidden);
  menu.onclick = () => toggleMenu(false);
  document.addEventListener("pointerdown", e => { if (!nav.contains(e.target)) toggleMenu(false); });
  nav.addEventListener("focusout", e => { if (!nav.contains(e.relatedTarget)) toggleMenu(false); });
  document.addEventListener("keydown", e => {
    if (e.key === "Escape" && !menu.hidden) { toggleMenu(false); burger.focus(); }
  });
  let lastY = 0;
  window.addEventListener("scroll", () => {
    if (Math.abs(scrollY - lastY) < 6) return;
    nav.classList.toggle("hide", scrollY > lastY && scrollY > 125 && menu.hidden);
    lastY = scrollY;
  }, {passive: true});
  function revealAnchor() {
    const el = document.getElementById(location.hash.slice(1));
    if (el?.matches("details")) {
      el.open = true;
      // In the shared answer grid the details element has no box of its own.
      el.querySelector("summary").scrollIntoView();
    }
  }
  window.addEventListener("hashchange", revealAnchor);
  // Revisiting a collapsed section at the same URL won't fire hashchange.
  for (const link of all('a[href^="#"]')) {
    const section = document.getElementById(link.hash.slice(1));
    if (section?.matches("details")) link.addEventListener("click", () => { section.open = true; });
  }
  revealAnchor();

  $("#copy").onclick = async () => {
    const cmds = $("#cmds-win");
    try {
      await navigator.clipboard.writeText(cmds.textContent);
      $("#copy").textContent = t("已复制", "Copied");
    } catch {
      const range = document.createRange();
      range.selectNodeContents(cmds);
      getSelection().removeAllRanges();
      getSelection().addRange(range);
      $("#copy").textContent = t("请手动复制", "Copy selection");
    }
  };

  $("#folder").onclick = () => {
    const first = $("#install");
    first.open = true;
    first.querySelector("summary").focus({preventScroll: true});
    first.closest(".chapters").scrollIntoView({block: "nearest"});
  };

  function translate() {
    $("#day img").alt = t("一位端着刚出炉的披萨的厨师插画。", "Illustration of a chef with a freshly baked pizza.");
    document.title = t("Coscribe · 从一张表，到一份汇报", "Coscribe — From a spreadsheet to a report");
    $(".woman").alt = t("一位正在看图表的短发女士插画", "Illustration of a woman reading a chart");
    $("#theme").setAttribute("aria-label", t("切换深色主题", "Toggle dark mode"));
    $("#copy").textContent = t("复制","Copy");
    all(".docs").forEach(el => el.href = t("docs/zh/", "docs/en/"));
    all(".replay").forEach((el,i) => {
      el.href = "demo/?scene="+(i+1)+t("&lang=zh","");
      el.setAttribute("aria-label", t("早期演示 ","Previous demo ")+(i+1));
    });
    document.dispatchEvent(new Event("languagechange"));
  }
  $("#lang").onclick = $("#lang2").onclick = e => {
    root.lang = zh() ? "en" : "zh-CN";
    store("lang",root.lang);
    if (e.currentTarget.id === "lang2") burger.focus();
    translate();
  };
  translate();
})();
