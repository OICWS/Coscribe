(() => {
  const desk = document.getElementById("desk");
  if (!desk) return;
  const $ = selector => desk.querySelector(selector);
  const root = document.documentElement;
  const t = (zh, en) => root.lang.startsWith("zh") ? zh : en;
  const reduced = matchMedia("(prefers-reduced-motion: reduce)");
  const paused = () => reduced.matches || root.classList.contains("paused");

  // Each pair shows the screen before and after the highlighted action.
  // The monitor uses full-window captures where the gallery shows a closer crop.
  const stories = [
    {
      tag: ["晨岛咖啡 · 第二季度", "Morning Isle Coffee · Q2"],
      headline: ["131 万元，\n是怎么算的？", "How did sales\nreach ¥1.31M?"],
      intro: ["点开销售额，\n看计算公式和数据来源。", "Check the formula and the source\nbehind the quarterly total."],
      detail: ["32 + 43 + 56 = 131 万元。\n三个数字来自同一张销售表。", "April, May and June sales add up to\n¥320,000 + ¥430,000 + ¥560,000."],
      action: ["查看数字来源", "View source"],
      back: ["回到销售看板", "Back to dashboard"],
      screens: ["dash", "source"],
      pin: [31, 51], area: [3, 37, 41, 26], color: "#ffcc28"
    },
    {
      tag: ["晨岛咖啡 · 门店订货", "Morning Isle Coffee · Supplies"],
      headline: ["这笔订货，\n合计多少钱？", "What’s the\norder total?"],
      intro: ["在订货页标出总价，\n对照清单逐项核算。", "Highlight the total on the order page\nand check it against the items."],
      detail: ["合计 1,840 元。\n示例订单没有提交。", "The total is ¥1,840.\nNo order was placed."],
      action: ["标出合计金额", "Highlight total"],
      back: ["回到订货页", "Back to order"],
      screens: ["web", "select"],
      pin: [74, 80], area: [72, 72, 15, 16], color: "#91d4f3"
    },
    {
      tag: ["晨岛咖啡 · 季度汇报", "Morning Isle Coffee · Q2 report"],
      headline: ["会上讲趋势，\n会后看明细。", "Present in PPT.\nReview in Doc."],
      intro: ["用 PPT 看变化，\n用 Doc 查每月销售额。", "Show the trend in a slide deck.\nCheck monthly sales in a Doc."],
      detail: ["6 月销售额为 56 万元，\n占整个季度的 42.7%。", "June sales reached ¥560,000,\nor 42.7% of the quarter’s total."],
      action: ["打开 Doc", "Open Doc"],
      back: ["回到 PPT", "Back to PPT"],
      screens: ["cover-full", "doc-full"], gallery: ["cover", "sales", "doc"],
      pin: [89, 77], area: [65, 54, 32, 41], color: "#ffc32a"
    }
  ];
  const photos = {
    dash: [["季度销售看板", "Q2 sales dashboard"], ["4 月到 6 月，销售额分别是 32、43、56 万元。", "Sales rose from ¥320,000 in April to ¥430,000 in May and ¥560,000 in June."]],
    source: [["销售额的来源", "Sales data source"], ["这张看板列出了计算公式和销售表的文件名。", "This dashboard shows the formula and the name of the sales file."]],
    web: [["门店订货页", "Store order"], ["核对咖啡豆和燕麦奶的订货金额。", "Check the prices for coffee beans and oat milk."]],
    select: [["订货总价", "Order total"], ["示例订单合计 1,840 元，未提交。", "This sample order totals ¥1,840. No order was placed."]],
    cover: [["季度销售简报", "Q2 sales presentation"], ["用 PPT 介绍本季度的销售情况。", "Use the slides to present quarterly sales."]],
    sales: [["月度销售趋势", "Monthly sales trend"], ["把三个月的销售额放在一起比较。", "Compare all three months side by side."]],
    doc: [["经营复盘文档", "Business review"], ["在 Doc 里查看月度明细和下一步计划。", "Review monthly figures and next steps in a Doc."]]
  };

  const tabs = [...desk.querySelectorAll(".desk-switch button")];
  const pin = $(".desk-pin");
  const area = $("#desk-area");
  const dialog = $("#desk-dialog");
  const viewer = $(".desk-viewer");
  let current = 0;
  let detail = false;
  let picture = 0;

  function render() {
    const story = stories[current];
    const key = story.screens[Number(detail)];
    const action = t(...(detail ? story.back : story.action));
    desk.style.setProperty("--desk-accent", story.color);
    $("#desk-tag").textContent = t(...story.tag);
    $("#desk-headline").textContent = t(...story.headline);
    $("#desk-lead").textContent = t(...(detail ? story.detail : story.intro));
    $("#desk-act span").textContent = action;
    $("#desk-index").textContent = String(current + 1).padStart(2, "0");
    tabs.forEach((button, i) => button.setAttribute("aria-pressed", i === current));

    const scene = $("#desk-scene");
    scene.src = "home/" + key + ".png";
    scene.alt = t(...photos[key.replace("-full", "")][0]);
    scene.classList.toggle("desk-fit", key === "web" || key === "select");
    area.hidden = pin.hidden = detail;
    pin.setAttribute("aria-label", action);
    pin.title = action;
    [pin.style.left, pin.style.top] = story.pin.map(n => n + "%");
    [area.style.left, area.style.top, area.style.width, area.style.height] = story.area.map(n => n + "%");
  }

  function choose(i) {
    current = (i + stories.length) % stories.length;
    detail = false;
    render();
  }
  tabs.forEach((button, i) => button.onclick = () => choose(i));
  $(".desk-switch").onkeydown = event => {
    const index = tabs.indexOf(event.target);
    const keys = { ArrowRight: index + 1, ArrowLeft: index - 1, Home: 0, End: tabs.length - 1 };
    if (!Object.hasOwn(keys, event.key)) return;
    event.preventDefault();
    choose(keys[event.key]);
    tabs[current].focus();
  };
  $("#desk-back").onclick = () => choose(current - 1);
  $("#desk-ahead").onclick = () => choose(current + 1);
  $("#desk-act").onclick = pin.onclick = area.onclick = () => {
    const moveFocus = document.activeElement === pin;
    detail = !detail;
    render();
    if (moveFocus) $("#desk-act").focus({ preventScroll: true });
  };

  function zoom(expand) {
    viewer.classList.toggle("desk-expanded", expand);
    $("#desk-size").textContent = expand ? t("适应窗口", "Fit image") : t("放大细看", "Zoom in");
    $("#desk-size").setAttribute("aria-pressed", expand);
  }

  function showPicture(i, reset = true) {
    const story = stories[current];
    const list = story.gallery || story.screens;
    picture = (i + list.length) % list.length;
    const key = list[picture];
    const [title, caption] = photos[key];
    $("#desk-enlarged").src = "home/" + key + ".png";
    $("#desk-enlarged").alt = $("#desk-modalTitle").textContent = t(...title);
    $("#desk-memo").textContent = t(...caption);
    $("#desk-step").textContent = (picture + 1) + " / " + list.length;
    zoom(!reset && viewer.classList.contains("desk-expanded"));
    if (reset) viewer.scrollTo(0, 0);
  }

  $("#desk-zoom").onclick = $("#desk-screenButton").onclick = () => {
    showPicture(detail ? -1 : 0);
    dialog.showModal();
  };
  $("#desk-size").onclick = () => {
    zoom(!viewer.classList.contains("desk-expanded"));
    viewer.scrollTo(0, 0);
  };
  $("#desk-prevPic").onclick = () => showPicture(picture - 1);
  $("#desk-nextPic").onclick = () => showPicture(picture + 1);
  $("#desk-close").onclick = () => dialog.close();
  dialog.onclick = event => { if (event.target === dialog) dialog.close(); };
  dialog.onkeydown = event => {
    if (viewer.classList.contains("desk-expanded")) return;
    if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
    event.preventDefault();
    showPicture(picture + (event.key === "ArrowRight" ? 1 : -1));
  };

  let angle = 0;
  const star = $(".desk-sticker");
  const cup = $(".desk-cup");
  star.onclick = () => {
    if (!paused()) star.style.setProperty("--desk-turn", (angle += 112) + "deg");
  };
  cup.onclick = () => {
    if (!paused()) cup.classList.add("desk-lift");
  };
  cup.onanimationend = () => cup.classList.remove("desk-lift");
  cup.addEventListener("animationcancel", cup.onanimationend);

  const labels = [...desk.querySelectorAll("[data-zh]")].map(el => [el, el.getAttribute("aria-label")]);
  function translate() {
    for (const [el, en] of labels) el.setAttribute("aria-label", t(el.dataset.zh, en));
    render();
    if (dialog.open) showPicture(picture, false);
  }
  document.addEventListener("languagechange", translate);
  for (const link of document.querySelectorAll('#day a[href="#desk"]')) {
    link.addEventListener("click", () => choose(0));
  }
  translate();
})();
