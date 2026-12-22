(() => {
  const desk = document.getElementById("desk");
  if (!desk) return;
  const $ = selector => desk.querySelector(selector);
  const t = (zh, en) => document.documentElement.lang.startsWith("zh") ? zh : en;
  const reduced = matchMedia("(prefers-reduced-motion: reduce)");

  const stories = [
    {
      tag: ["晨岛咖啡 · 第二季度", "Morning Isle Coffee · Q2"],
      headline: ["131 万元，\n是怎么算的？", "How did sales\nreach ¥1.31M?"],
      intro: ["点开销售额，\n看计算公式和数据来源。", "Check the formula and the source\nbehind the quarterly total."],
      detail: ["32 + 43 + 56 = 131 万元。\n三个数字来自同一张销售表。", "April, May and June sales came to\n¥320,000, ¥430,000 and ¥560,000."],
      action: ["查看数字来源", "View source"],
      back: ["回到销售看板", "Back to dashboard"],
      screens: ["dash", "source"],
      pin: [31, 51], color: "#ffcc28"
    },
    {
      tag: ["晨岛咖啡 · 门店订货", "Morning Isle Coffee · Supplies"],
      headline: ["这笔订货，\n合计多少钱？", "What’s the\norder total?"],
      intro: ["在订货页标出总价，\n对照清单逐项核算。", "Highlight the order total and\ncheck it against the items."],
      detail: ["合计 1,840 元。\n订单尚未提交。", "The total is ¥1,840.\nNo order was placed."],
      action: ["标出合计金额", "Highlight total"],
      back: ["回到订货页", "Back to order"],
      screens: ["web", "select"],
      pin: [74, 80], color: "#91d4f3"
    },
    {
      tag: ["晨岛咖啡 · 季度汇报", "Morning Isle Coffee · Q2 report"],
      headline: ["会上讲趋势，\n会后看明细。", "Share the trend.\nKeep the details."],
      intro: ["用幻灯片展示销售趋势，\n在复盘文档里查每月销售额。", "Present the trend in slides.\nFind monthly sales in the report."],
      detail: ["6 月销售额为 56 万元，\n占整个季度的 42.7%。", "June sales reached ¥560,000,\nor 42.7% of the quarter’s total."],
      action: ["打开复盘文档", "Open report"],
      back: ["回到幻灯片", "Back to slides"],
      screens: ["cover-full", "doc-full"],
      pin: [89, 77], color: "#ffc32a"
    }
  ];

  const tabs = [...desk.querySelectorAll(".desk-switch button")];
  const screen = $("#desk-screenButton");
  const scene = $("#desk-scene");
  const pin = $(".desk-pin");
  let current = 0;
  let detail = false;

  // Start the transition when the new image is ready, including on slow connections.
  scene.addEventListener("load", () => {
    if (!reduced.matches) {
      scene.animate({ opacity: [.72, 1] }, { duration: 200, easing: "ease-out" });
    }
  });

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

    const src = "home/" + key + ".png";
    if (scene.getAttribute("src") !== src) scene.src = src;
    scene.classList.toggle("desk-fit", key === "web" || key === "select");
    screen.classList.toggle("desk-detail", detail);
    screen.setAttribute("aria-label", action);
    [pin.style.left, pin.style.top] = story.pin.map(n => n + "%");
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
  $("#desk-act").onclick = screen.onclick = () => {
    detail = !detail;
    render();
  };

  let angle = 0;
  const star = $(".desk-sticker");
  const cup = $(".desk-cup");
  star.onclick = () => {
    if (!reduced.matches) star.style.setProperty("--desk-turn", (angle += 112) + "deg");
  };
  cup.onclick = () => {
    if (!reduced.matches) cup.classList.add("desk-lift");
  };
  cup.onanimationend = () => cup.classList.remove("desk-lift");
  cup.addEventListener("animationcancel", cup.onanimationend);

  const labels = [...desk.querySelectorAll("[data-zh]")].map(el => [el, el.getAttribute("aria-label")]);
  function translate() {
    for (const [el, en] of labels) el.setAttribute("aria-label", t(el.dataset.zh, en));
    render();
  }
  document.addEventListener("languagechange", translate);
  for (const link of document.querySelectorAll('#day a[href="#desk"]')) {
    link.addEventListener("click", () => choose(0));
  }
  translate();
})();
