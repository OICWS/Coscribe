(() => {
  const guide = document.getElementById("guide");
  if (!guide.showModal) return;
  const title = guide.querySelector("#guide-title");
  const view = guide.querySelector(".guide-body");
  const article = view.querySelector("article");
  const rail = guide.querySelector(".guide-rail");
  const thumb = rail.firstElementChild;

  // Use the built guide as the only source of copy. Keep the original links
  // usable for new tabs, disabled JavaScript, and sites without built docs.
  async function loadGuide(url) {
    const response = await fetch(url);
    if (!response.ok) throw new Error("Guide unavailable");
    return new DOMParser().parseFromString(await response.text(), "text/html");
  }

  function goTo(hash) {
    const target = hash && document.getElementById("guide-" + hash.slice(1));
    view.scrollTop = target && article.contains(target) ? target.offsetTop - 8 : 0;
  }

  let request = 0;
  async function openGuide(event) {
    const link = event.currentTarget;
    if (event.defaultPrevented || event.button || event.ctrlKey || event.metaKey ||
        event.altKey || event.shiftKey) return;
    event.preventDefault();
    const url = new URL(link.href);
    const current = ++request;
    try {
      const doc = await loadGuide(url);
      if (request !== current) return;
      const body = doc.querySelector(".prose");
      const heading = document.createElement("h2");
      heading.className = "guide-heading";
      heading.textContent = doc.querySelector("h1").textContent;
      for (const el of body.querySelectorAll("[id]")) el.id = "guide-" + el.id;
      for (const a of body.querySelectorAll("a[href]")) {
        a.href = new URL(a.getAttribute("href"), url).href;
      }
      article.replaceChildren(heading, ...body.childNodes);
      const zh = document.documentElement.lang === "zh-CN";
      title.href = link.href;
      title.querySelector("span").textContent = url.pathname.includes("/coscribe-mcp/") ?
        "Coscribe MCP" : (zh ? "工作流" : "Workflows");
      const close = guide.querySelector(".guide-close");
      close.setAttribute("aria-label", zh ? "关闭并返回首页" : "Close and return to homepage");
      guide.showModal();
      goTo(url.hash);
      sizeThumb();
    } catch {
      if (request === current) location.assign(link.href);
    }
  }
  const links = 'a[href$="/workflows/workflows/#autonomy"], a[href*="/customize/coscribe-mcp/"]';
  for (const link of document.querySelectorAll(links)) {
    link.addEventListener("click", openGuide);
  }
  article.addEventListener("click", event => {
    const link = event.target.closest("a[href]");
    if (!link || !link.hash || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    if (link.origin !== title.origin || link.pathname !== title.pathname) return;
    event.preventDefault();
    goTo(link.hash);
  });

  // Keep native scrolling for touch, wheel and keyboard. Only the floating
  // thumb needs custom pointer handling on systems with a permanent gutter.
  let ratio = 0, fade, grab = 0;
  function sizeThumb() {
    if (!guide.open) return;
    const range = view.scrollHeight - view.clientHeight;
    rail.hidden = range <= 0;
    const height = rail.clientHeight;
    if (!height) return;
    const length = Math.max(32, height * view.clientHeight / view.scrollHeight);
    ratio = (height - length) / range;
    thumb.style.height = length + "px";
    moveThumb();
  }
  function moveThumb() {
    thumb.style.transform = "translateY(" + view.scrollTop * ratio + "px)";
  }
  const resize = new ResizeObserver(sizeThumb);
  resize.observe(view);
  resize.observe(article);
  view.addEventListener("scroll", () => {
    moveThumb();
    rail.classList.add("active");
    clearTimeout(fade);
    fade = setTimeout(() => rail.classList.remove("active"), 950);
  });
  function drag(event) {
    if (!rail.hasPointerCapture(event.pointerId) || !ratio) return;
    view.scrollTop = (event.clientY - rail.getBoundingClientRect().top - grab) / ratio;
  }
  rail.addEventListener("pointerdown", event => {
    if (event.button !== 0 || !event.isPrimary) return;
    const rect = thumb.getBoundingClientRect();
    const offset = event.clientY - rect.top;
    grab = offset >= 0 && offset <= rect.height ? offset : rect.height / 2;
    rail.setPointerCapture(event.pointerId);
    drag(event);
  });
  rail.addEventListener("pointermove", drag);
  rail.addEventListener("wheel", event => {
    if (event.ctrlKey) return;
    event.preventDefault();
    const unit = event.deltaMode === 1 ? 24 : event.deltaMode === 2 ? view.clientHeight : 1;
    view.scrollTop += event.deltaY * unit;
  }, {passive: false});
})();
