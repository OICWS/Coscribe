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

  // Each action belongs to the object on screen. Nothing advances on a timer.
  const slides = ["cover", "sales", "share", "growth"];
  const labels = {
    library: ["挑一张卡片，打开简报、复盘或海报。", "Pick a card to open the slides, report or poster."],
    cover: ["点第二页，看看三个月的销售变化。", "Choose slide 2 to compare three months of sales."],
    sales: ["点一下柱状图，看看能调整哪些细节。", "Select the chart to see its settings."],
    chart: ["在这里可以换图表类型，也可以调整配色。", "The panel shows chart types and colour options."],
    share: ["六月贡献了整个季度 42.7% 的销售额。", "June accounted for 42.7% of sales."],
    growth: ["六月销售额比四月高出 75%。", "Sales rose 75% from April to June."],
    doc: ["点绿色段落，选中本季度的关键结论。", "Select the highlighted finding in the report."],
    "doc-selected": ["选中文字后，就能改格式、加批注。", "The toolbar offers formatting and comments."],
    poster: ["同一家咖啡店，夏天还上了一款橙冰。", "The café’s summer special gets its own poster."]
  };
  const actions = {
    library: ["cover", "打开销售简报", "Open sales deck"],
    cover: ["sales", "看销售趋势", "Show sales trend"],
    sales: ["chart", "查看图表设置", "Show settings"],
    chart: ["sales", "收起设置", "Hide settings"],
    share: ["growth", "看增长幅度", "Show growth"],
    growth: ["sales", "看销售趋势", "Show sales trend"],
    doc: ["doc-selected", "选中结论", "Select finding"],
    "doc-selected": ["doc", "取消选中", "Clear selection"],
    poster: ["library", "返回作品库", "Back to Artifacts"]
  };
  const projector = $("#projector"), tour = $("#tour"), shot = $(".shot");
  const targets = $("#targets"), action = $("#action");
  const intro = $(".guide .intro");
  const invitation = Array.from(intro.children, el => el.textContent);
  let current = null;
  function target(name, label, left, top, width, height, spot = false) {
    const button = document.createElement("button");
    button.setAttribute("aria-label", label);
    button.dataset.target = name;
    if (spot) button.className = "spot";
    if (width > 70) button.className = "dismiss";
    Object.assign(button.style, {
      left: left + "%", top: top + "%", width: width + "%", height: height + "%"
    });
    button.onclick = () => show(name);
    $("#targets").append(button);
  }
  function hotspots() {
    const hadFocus = targets.contains(document.activeElement) || document.activeElement === projector;
    targets.replaceChildren();
    if (current === "library") {
      target("cover", t("打开销售简报", "Open the sales deck"), 3,55,30,36,true);
      target("doc", t("打开经营复盘文档", "Open the Doc review"), 35,55,30,36,true);
      target("poster", t("打开橙冰海报", "View the poster"), 67,55,30,36,true);
    } else {
      const back = t("返回作品库", "Back to Artifacts");
      target("library", back, 94,0,6,6);
      if (current === "poster") target("library", back, 0,6,100,94);
      if (current === "doc") target("doc-selected", t("选中复盘结论", "Select the conclusion"),17,57,66,8,true);
      if (current === "doc-selected") target("doc", t("取消文字选择", "Clear selection"),12,14,76,78);
      if (current === "sales") target("chart", t("查看图表设置", "Show chart settings"),40,37,51,36,true);
      if (current === "chart") target("sales", t("收起图表属性", "Hide chart settings"),2,14,75,65);
      if (slides.includes(current) || current === "chart") {
        const scale = current === "chart" ? 1040/1320 : 1;
        slides.forEach((name,i) => {
          if (name !== current) target(name, t("第 "+(i+1)+" 页","Slide "+(i+1)),
            (1.25+i*15.96)*scale,88,15*scale,10.5,current === "cover" && i === 1);
        });
      }
    }
    if (hadFocus) (targets.querySelector(".spot") || targets.firstChild).focus({preventScroll:true});
  }

  function describe() {
    intro.textContent = t(...(current ? labels[current] : invitation));
    const tab = !current ? null : current.startsWith("doc") ? "doc"
      : current === "library" || current === "poster" ? "library" : "cover";
    for (const item of all("[data-open]")) item.setAttribute("aria-pressed", item.dataset.open === tab);
    projector.setAttribute("aria-label", t("打开作品库", "Open Artifacts"));
    if (!current) return;
    const [,cn,en] = actions[current];
    action.querySelector("span").textContent = t(cn,en);
    $("#capture").alt = "Coscribe · " + t(...labels[current]);
    hotspots();
  }

  // Keep the previous view until the chosen capture is ready. A later click
  // supersedes pending work, including a return to the projector.
  let pending;
  function show(name) {
    pending = null;
    if (name === current) { describe(); return; }
    if (!name) {
      current = null;
      tour.hidden = true;
      projector.inert = false;
      describe();
      return;
    }

    const next = new Image();
    pending = next;
    next.dataset.page = name;
    next.onload = () => {
      if (pending !== next) return;
      pending = null;
      const from = current;
      current = name;
      const [w,h] = name === "library" ? [1056,766] : [name === "chart" ? 1320 : 1040,856];
      shot.style.setProperty("--ratio", w/h);
      next.width = w*2;
      next.height = h*2;
      next.id = "capture";
      if (slides.includes(from) && slides.includes(name) && name !== "sales") next.className = "turn";
      $("#capture").replaceWith(next);
      shot.dataset.page = name;
      shot.dataset.from = from || "projector";
      tour.hidden = false;
      describe();
      projector.inert = true;
    };
    next.onerror = () => {
      if (pending !== next) return;
      pending = null;
      intro.textContent = t("未能加载作品，请再试一次。", "Couldn’t load this work. Try again.");
    };
    next.src = "home/" + name + ".png";
  }
  projector.onclick = () => show("library");
  $("#show").onclick = () => show("library");
  for (const demo of all('#nav a[href="#examples"]')) demo.onclick = () => show(null);
  for (const item of all("[data-open]")) item.onclick = () => show(item.dataset.open);
  action.onclick = () => show(actions[current][0]);
  function closeGallery() {
    show(null);
    projector.focus({preventScroll: true});
  }
  $("#shelve").onclick = closeGallery;
  $("#examples").addEventListener("keydown", e => {
    if (e.key === "Escape") return closeGallery();
    if (e.key !== "ArrowRight" && e.key !== "ArrowLeft") return;
    const page = pending?.dataset.page || current;
    const i = slides.indexOf(page === "chart" ? "sales" : page);
    if (i < 0) return;
    e.preventDefault();
    show(slides[(i + (e.key === "ArrowRight" ? 1 : -1) + slides.length) % slides.length]);
  });

  // The inputs are in tens of thousands of yuan. English labels use thousands.
  function calculate() {
    const values = all("#inputs input").map(el => el.valueAsNumber);
    const columns = all(".column"), amounts = all("#inputs output");
    values.forEach((v,i) => {
      amounts[i].textContent = t(v+" 万元", "¥"+v*10+"k");
      columns[i].style.setProperty("--val", v*1.15+"%");
      columns[i].firstElementChild.textContent = t(v,v*10);
    });
    const total = values.reduce((a,b) => a+b);
    const delta = (values[2]-values[0])/values[0]*100;
    const percent = Number(Math.abs(delta).toFixed(1))+"%";
    $(".number").textContent = t(total,(total*10).toLocaleString("en"));
    $("#summary").textContent = delta === 0 ? t("六月销售额与四月持平","June sales matched April")
      : t("六月销售额比四月"+(delta>0?"增长 ":"下降 ")+percent, "June sales "+(delta>0?"rose ":"fell ")+percent+" from April");
    $(".increase").textContent = t("六月对比四月　","Jun vs Apr　")+(delta>0?"+":delta<0?"−":"")+percent;
    $(".increase").style.color = delta < 0 ? "#b43826" : "";
  }
  $("#figures").oninput = calculate;
  $("#figures").onreset = () => requestAnimationFrame(calculate);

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
    $("#day img").alt = t("晨岛咖啡的店长端着黄色咖啡杯，低头看月报。",
      "The Morning Isle café owner reads the monthly report over coffee.");
    document.title = t("Coscribe · 从一张表，到一份汇报", "Coscribe — From a spreadsheet to a report");
    $(".woman").alt = t("一位翻阅图表汇报的办公人员", "A professional reading a printed report");
    $("#theme").setAttribute("aria-label", t("切换深色主题", "Toggle dark mode"));
    $("#copy").textContent = t("复制","Copy");
    all(".docs").forEach(el => el.href = t("docs/zh/", "docs/en/"));
    all(".replay").forEach((el,i) => {
      el.href = "demo/?scene="+(i+1)+t("&lang=zh","");
      el.setAttribute("aria-label", t("早期演示 ","Previous demo ")+(i+1));
    });
    calculate();
    describe();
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
