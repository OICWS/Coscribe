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
    if (el?.matches("details")) { el.open = true; el.scrollIntoView(); }
  }
  window.addEventListener("hashchange", revealAnchor);
  revealAnchor();

  // Only the highlighted parts of each screenshot are interactive. The guided
  // sequence stays short while the other slide thumbnails are free to explore.
  const sequence = ["library", "cover", "sales", "chart", "doc", "doc-selected"];
  const slides = ["cover", "sales", "share", "growth"];
  const labels = {
    library: ["点开 PPT 或 Doc 卡片", "Open the PPT or Doc card"],
    cover: ["点第二张缩略图看销售趋势", "Choose slide 2 to see sales"],
    sales: ["点柱状图查看编辑面板", "Select the chart to see its settings"],
    chart: ["图表属性已展开。下一步看 Doc", "Chart settings. Next up, the Doc"],
    share: ["6 月销售额占全季的 42.7%", "June accounted for 42.7% of sales"],
    growth: ["6 月销售额比 4 月高 75%", "Sales rose 75% from April to June"],
    doc: ["点绿色段落查看文字工具栏", "Select the green callout to see text tools"],
    "doc-selected": ["选中文字后，可以调整格式或批注", "Format or comment on selected text"],
    poster: ["点海报返回作品库", "Select the poster to return to Artifacts"]
  };
  const booth = $("#booth"), projector = $("#projector");
  const tour = $("#tour"), viewer = $("#viewer"), image = $("#capture");
  let current = "library", timer;
  function target(name, label, left, top, width, height, spot = false) {
    const button = document.createElement("button");
    button.setAttribute("aria-label", label);
    button.dataset.target = name;
    if (spot) button.className = "spot";
    if (width > 70) button.className = "dismiss";
    Object.assign(button.style, {
      left: left + "%", top: top + "%", width: width + "%", height: height + "%"
    });
    button.onclick = () => { pause(); show(name); };
    $("#targets").append(button);
  }
  function hotspots() {
    const targets = $("#targets");
    const hadFocus = targets.contains(document.activeElement);
    targets.replaceChildren();
    if (current === "library") {
      target("cover", t("打开 PPT 销售简报", "Open the PPT sales deck"), 3,55,30,36,true);
      target("doc", t("打开 Doc 经营复盘", "Open the Doc review"), 35,55,30,36,true);
      target("poster", t("打开橙冰海报", "View the poster"), 67,55,30,36);
    } else {
      const back = t("返回作品库", "Back to Artifacts");
      target("library", back, 94,0,6,6);
      if (current === "poster") target("library", back, 0,6,100,94);
      if (current === "doc") target("doc-selected", t("选中复盘结论", "Select the conclusion"),17,57,66,8,true);
      if (current === "doc-selected") target("doc", t("取消文字选择", "Clear selection"),12,14,76,78);
      if (current === "sales") target("chart", t("编辑柱状图", "Edit chart"),40,37,51,36,true);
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

  function show(name) {
    const keepZoom = name.startsWith("doc") && current.startsWith("doc");
    if (name !== current && viewer.open && !keepZoom) magnify(false);
    current = name;
    const i = sequence.indexOf(name);
    const type = name.startsWith("doc") ? "doc" : name === "library" || name === "poster" ? "library" : "cover";
    for (const item of all("[data-open]")) item.setAttribute("aria-pressed", !tour.hidden && type === item.dataset.open);
    const [w,h] = name === "library" ? [1056,766] : [name === "chart" ? 1320 : 1040,856];
    $(".shot").style.setProperty("--ratio", w/h);
    image.width = w*2;
    image.height = h*2;
    image.alt = "Coscribe · " + t(...labels[name]);
    image.src = "home/" + name + ".png";
    $("#hint").textContent = t(...labels[name]);
    $("#count").textContent = i >= 0 ? "0"+(i+1)+" / 06" : name === "poster" ? "Design" : "PPT";
    hotspots();
  }
  function pause() {
    clearTimeout(timer);
    timer = undefined;
    $("#play").textContent = "▷";
    $("#play").setAttribute("aria-label", t("播放演示","Play tour"));
  }
  function advance(direction) {
    pause();
    const i = sequence.indexOf(current);
    if (i < 0) return show(current === "poster" ? "library" : "sales");
    show(sequence[(i + direction + sequence.length) % sequence.length]);
  }
  function play() {
    magnify(false);
    if (current === sequence.at(-1) || !sequence.includes(current)) show("library");
    $("#play").textContent = "Ⅱ";
    $("#play").setAttribute("aria-label", t("暂停演示","Pause tour"));
    timer = setTimeout(() => {
      advance(1);
      if (current !== sequence.at(-1)) play();
    }, 3500);
  }
  // At phone width the modal alone barely enlarges a document. Let the reader
  // pan the full screenshot, with the beginning of the page in view.
  function magnify(on) {
    const stage = $(".stage");
    viewer.classList.toggle("magnified", on);
    $("#detail").setAttribute("aria-pressed", on);
    $("#detail").textContent = on ? t("适应窗口", "Fit to window") : t("放大细节", "Zoom in");
    $("#pan").hidden = !on;
    if (on) {
      pause();
      const doc = current.startsWith("doc");
      stage.scrollLeft = doc ? stage.scrollWidth * .15 : (stage.scrollWidth - stage.clientWidth) / 2;
      stage.scrollTop = doc ? stage.scrollHeight * .14 : (stage.scrollHeight - stage.clientHeight) / 2;
    }
  }
  $("#detail").onclick = () => magnify(!viewer.classList.contains("magnified"));
  function setPreview(name) {
    projector.hidden = Boolean(name);
    tour.hidden = !name;
    $(".guide .intro").hidden = !!name;
    show(name || "library");
  }
  $("#show").onclick = () => setPreview("library");
  for (const demo of all('#nav a[href="#examples"]')) {
    demo.onclick = () => setPreview(null);
  }
  $("#shelve").onclick = () => {
    setPreview(null);
    projector.focus({preventScroll: true});
  };

  // Moving the zoom button out of the document loses the native dialog return target.
  let opener;
  function openViewer(autoplay, button) {
    opener = button;
    $(".tour").style.minHeight = $(".tour").offsetHeight + "px";
    viewer.append(tour);
    tour.hidden = false;
    image.loading = "eager";
    $("#play").hidden = false;
    viewer.showModal();
    pause();
    magnify(!autoplay && innerWidth <= 570 && current.startsWith("doc"));
    if (autoplay) { show("library"); play(); }
  }
  $("#prev").onclick = () => advance(-1);
  $("#next").onclick = () => advance(1);
  $("#zoom").onclick = () => openViewer(false, $("#zoom"));
  for (const playTour of [$("#watch"), $("#screening"), projector]) {
    playTour.onclick = () => openViewer(true, playTour);
  }
  $("#play").onclick = () => timer ? pause() : play();
  $("#close").onclick = () => viewer.close();
  viewer.onclose = () => {
    pause();
    magnify(false);
    $("#play").hidden = true;
    booth.append(tour);
    tour.hidden = !projector.hidden;
    show(current);
    $(".tour").style.minHeight = "";
    opener?.focus({preventScroll: true});
  };
  viewer.onclick = e => { if (e.target === viewer) viewer.close(); };
  document.addEventListener("visibilitychange", () => { if (document.hidden) pause(); });
  for (const item of all("[data-open]")) item.onclick = () => setPreview(item.dataset.open);
  document.addEventListener("keydown", e => {
    if (tour.hidden || (!viewer.open && !$(".tour").contains(e.target))) return;
    if (e.key === "ArrowRight" || e.key === "ArrowLeft") {
      e.preventDefault();
      advance(e.key === "ArrowRight" ? 1 : -1);
    }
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
    first.scrollIntoView({block: "center"});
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
    show(current);
    document.dispatchEvent(new Event("languagechange"));
    document.dispatchEvent(new CustomEvent("coscribe:lang"));
  }
  $("#lang").onclick = $("#lang2").onclick = e => {
    root.lang = zh() ? "en" : "zh-CN";
    store("lang",root.lang);
    if (e.currentTarget.id === "lang2") burger.focus();
    translate();
  };
  translate();
})();
