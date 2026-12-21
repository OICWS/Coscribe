// The buttons move on springs. Their inner SVGs animate separately on click or keyboard activation.
(() => {
  const html = document.documentElement;
  const hero = document.querySelector(".hero");
  const art = hero.querySelector(".art");
  const stars = art.querySelector("#stars");
  const reduced = matchMedia("(prefers-reduced-motion: reduce)");
  const rest = { x: 0, y: 0, vx: 0, vy: 0, angle: 0, omega: 0 };
  const pieces = Array.from(art.querySelectorAll(".piece"), (el, index) => ({
    el, svg: el.querySelector("svg"), phase: index * 0.92 + 1, suppressUntil: 0, ...rest,
  }));

  let inView = false;
  let active = false;
  let frame = 0;
  let lastTime = 0;
  const introSeconds = 3;
  let time = reduced.matches ? introSeconds : 0;
  let width = 0;
  let pointer = null;
  let drag = null;

  function measure() {
    width = art.getBoundingClientRect().width;
    // Offset coordinates exclude the spring transform, so the attraction never feeds back.
    for (const p of pieces) {
      p.cx = p.el.offsetLeft + p.el.offsetWidth / 2;
      p.cy = p.el.offsetTop + p.el.offsetHeight / 2;
    }
  }

  function parallax() {
    const depth = reduced.matches || innerWidth <= 900 ? 0 : Math.min(210, Math.max(scrollY, 0) * 0.31);
    art.style.translate = `0 ${depth}px`;
  }

  function spring(p, x, y, angle, held, dt) {
    const stiffness = held ? 310 : 165;
    const damping = held ? 29 : 16;
    // Two half steps keep fast releases stable on slower displays.
    const h = dt / 2;
    for (let step = 0; step < 2; step++) {
      p.vx += ((x - p.x) * stiffness - p.vx * damping) * h;
      p.vy += ((y - p.y) * stiffness - p.vy * damping) * h;
      p.omega += ((angle - p.angle) * 120 - p.omega * 14) * h;
      p.x += p.vx * h;
      p.y += p.vy * h;
      p.angle += p.omega * h;
    }
    p.el.style.transform = `translate3d(${p.x.toFixed(2)}px,${p.y.toFixed(2)}px,0) rotate(${p.angle.toFixed(2)}deg)`;
    return Math.max(Math.abs(x - p.x), Math.abs(y - p.y), Math.abs(angle - p.angle)) > 0.02 ||
      Math.max(Math.abs(p.vx), Math.abs(p.vy), Math.abs(p.omega)) > 0.2;
  }

  function wake() {
    if (!active || frame) return;
    lastTime = 0;
    frame = requestAnimationFrame(tick);
  }

  function tick(now) {
    const dt = lastTime ? Math.max(0.001, Math.min(0.033, (now - lastTime) / 1000)) : 0.016;
    lastTime = now;
    // Fade out the opening drift, then leave the page still until the next interaction.
    time = Math.min(introSeconds, time + dt);
    const drift = Math.min(1, introSeconds - time);
    let moving = drift > 0;
    const scale = Math.min(1.3, width / 870);
    const range = 112 * scale + 20;
    const rect = pointer && !drag?.active ? art.getBoundingClientRect() : null;
    const mx = rect ? pointer.x - rect.left : 0;
    const my = rect ? pointer.y - rect.top : 0;
    const shift = ratio => Math.max(-3, Math.min(3, (ratio - 0.5) * 3)) * scale;
    const shiftX = rect && !drag ? shift(mx / rect.width) : 0;
    const shiftY = rect && !drag ? shift(my / rect.height) : 0;
    for (const p of pieces) {
      if (drag?.active && drag.p === p) {
        if (spring(p, drag.dx, drag.dy, drag.dx * 0.22, true, dt)) moving = true;
        continue;
      }
      const dx = mx - p.cx, dy = my - p.cy;
      const force = rect ? Math.exp(-(dx * dx + dy * dy) / (range * range)) * 0.48 : 0;
      const x = dx * force + Math.sin(time * 0.55 + p.phase) * 3 * scale * drift + shiftX;
      const y = dy * force + Math.sin(time * 0.71 + p.phase) * 14 * scale * drift + shiftY;
      if (spring(p, x, y, dx * force * 0.18, false, dt)) moving = true;
    }
    frame = moving ? requestAnimationFrame(tick) : 0;
  }

  function sync() {
    cancelAnimationFrame(frame);
    frame = 0;
    active = inView && !reduced.matches && !document.hidden;
    for (const anim of art.getAnimations({ subtree:true })) {
      if (!active && anim.playState === "running") anim.pause();
      if (active && anim.playState === "paused") anim.play();
    }
    if (!active) {
      endDrag();
      pointer = null;
      return;
    }
    measure();
    parallax();
    wake();
  }

  function stopAnimations(p) {
    for (const animation of p.el.getAnimations({ subtree: true })) animation.cancel();
  }

  function applyPreference() {
    sync();
    if (!reduced.matches) return;
    time = introSeconds;
    parallax();
    for (const p of pieces) {
      stopAnimations(p);
      Object.assign(p, rest);
      p.el.style.transform = "none";
    }
    stars.replaceChildren();
    for (const animation of document.getAnimations()) {
      if (animation.id === "illustration") animation.cancel();
    }
  }

  function sprinkle(p) {
    const box = p.el.getBoundingClientRect(), area = art.getBoundingClientRect();
    const scale = Math.max(0.62, area.width / 820);
    const radius = Math.min(140 * scale, Math.max(box.width, box.height) * 0.54 + 30);
    const colors = ["#24a460", "#141414", "#ff592b", "#ffbd00", "#527cff"];
    for (let i = 0; i < 9; i++) {
      const dot = document.createElement("i");
      dot.style.left = `${box.left - area.left + box.width / 2 - 4}px`;
      dot.style.top = `${box.top - area.top + box.height / 2 - 4}px`;
      dot.style.background = colors[i % colors.length];
      dot.style.borderRadius = i % 2 ? "50%" : "0";
      stars.append(dot);
      const angle = (i + 0.4) * Math.PI * 2 / 9;
      const at = (d, size) => `translate(${d * Math.cos(angle)}px,${d * Math.sin(angle)}px) rotate(${d * 3}deg) scale(${size})`;
      const burst = dot.animate([
        { transform: at(radius * 0.3, 0.3), opacity: 0 },
        { transform: at(radius * 0.72, 1), opacity: 1, offset: 0.27 },
        { transform: at(radius + 32 * scale, 0), opacity: 0 },
      ], { duration: 520 + (i % 3) * 55, easing: "cubic-bezier(.26,.51,.38,1)" });
      burst.onfinish = burst.oncancel = () => dot.remove();
    }
  }

  function trigger(p) {
    if (reduced.matches) {
      p.svg.style.filter = "saturate(.25) brightness(1.45)";
      setTimeout(() => { p.svg.style.filter = ""; }, 180);
      return;
    }
    stopAnimations(p);
    const move = (el, transform, duration = 740, delay = 0) =>
      el.animate({ transform }, { duration, delay, easing: "cubic-bezier(.19,.68,.29,1)" });
    const id = p.el.id;
    if (id === "bars") {
      p.svg.querySelectorAll("rect").forEach((bar, i) =>
        move(bar, ["scaleY(1)", "scaleY(.18)", "scaleY(1.18)", "scaleY(1)"], 880, i * 75));
    } else if (id === "star") {
      move(p.svg, ["rotate(0) scale(1)", "rotate(200deg) scale(1.21)", "rotate(360deg) scale(1)"], 880);
    } else if (id === "rays") {
      move(p.svg, ["scale(1)", "scale(1.4) rotate(-22deg)", "scale(.95) rotate(3deg)", "scale(1)"]);
    } else if (id === "dot") {
      p.vy = -width;
      wake();
      move(p.svg, ["rotate(0)", "rotate(270deg)"], 650);
    } else if (id === "corner") {
      move(p.svg, ["rotate(0)", "rotate(-90deg)", "rotate(12deg)", "rotate(0)"], 1000);
    } else {
      move(p.svg, ["rotate(0)", `rotate(${id === "arc" ? -180 : 180}deg)`, `rotate(${id === "arc" ? -360 : 360}deg)`], 1080);
    }
    sprinkle(p);
  }

  function endDrag(event) {
    if (!drag || (event && drag.id !== event.pointerId)) return;
    const { p, id, active, vx, vy } = drag;
    drag = null;
    p.el.classList.remove("grab");
    if (p.el.hasPointerCapture(id)) p.el.releasePointerCapture(id);
    if (!active) return;
    pointer = null;
    p.suppressUntil = performance.now() + 350;
    p.vx = vx * 0.38;
    p.vy = vy * 0.38;
    p.omega = vx * 0.09;
    wake();
  }

  function track(e) {
    if (!active) return;
    wake();
    if (e.pointerType === "mouse" || e.pointerType === "pen") pointer = { x: e.clientX, y: e.clientY };
    if (drag?.id !== e.pointerId) return;
    const x = e.clientX - drag.x, y = e.clientY - drag.y;
    const distance = Math.hypot(x, y);
    if (!drag.active && distance < 6) return;
    drag.active = true;
    drag.p.el.classList.add("grab");
    const limit = width * 0.21;
    const weight = distance ? Math.tanh(distance / limit) * limit / distance : 1;
    const dx = drag.ox + x * weight, dy = drag.oy + y * weight;
    const now = performance.now(), dt = Math.max(12, now - drag.time);
    drag.vx = (dx - drag.dx) * 1000 / dt;
    drag.vy = (dy - drag.dy) * 1000 / dt;
    Object.assign(drag, { dx, dy, time: now });
  }

  for (const p of pieces) {
    p.el.addEventListener("pointerdown", e => {
      if (e.button !== 0 || !active || drag || !e.isPrimary) return;
      p.suppressUntil = 0;
      drag = { p, id: e.pointerId, x: e.clientX, y: e.clientY, dx: p.x, dy: p.y,
        ox: p.x, oy: p.y, vx: 0, vy: 0, time: performance.now(), active: false };
      p.el.setPointerCapture(e.pointerId);
    });
    p.el.addEventListener("lostpointercapture", endDrag);
    p.el.addEventListener("click", e => {
      // Native keyboard clicks have detail zero and must still work after a drag.
      if (e.detail === 0 || performance.now() >= p.suppressUntil) trigger(p);
    });
  }
  window.addEventListener("pointermove", track, { passive: true });
  window.addEventListener("pointerup", endDrag);
  window.addEventListener("pointercancel", endDrag);
  html.addEventListener("pointerleave", () => { pointer = null; wake(); });
  window.addEventListener("blur", () => { pointer = null; endDrag(); wake(); });
  window.addEventListener("scroll", () => {
    if (!active) return;
    parallax();
    if (pointer) wake();
  }, { passive: true });
  window.addEventListener("resize", sync);
  reduced.addEventListener("change", applyPreference);
  document.addEventListener("languagechange", sync);
  document.addEventListener("visibilitychange", sync);
  new IntersectionObserver(([entry]) => { inView = entry.isIntersecting; sync(); }).observe(hero);
  applyPreference();
})();

// Only the illustrations move. The photographed controls stay under the pointer.
(() => {
  const reduced = matchMedia("(prefers-reduced-motion: reduce)");
  function animate(element, keyframes, duration, delay = 0) {
    if (reduced.matches) return;
    for (const animation of element.getAnimations()) {
      if (animation.id === "illustration") animation.cancel();
    }
    element.animate(keyframes, {id: "illustration", duration, delay, easing: "cubic-bezier(.23,.73,.29,1)"});
  }
  // Keep all content in the normal layout when the page loads at a deep link.
  const arrivals = new IntersectionObserver(entries => {
    for (const entry of entries) {
      if (!entry.isIntersecting) continue;
      arrivals.unobserve(entry.target);
      const delay = entry.target.matches(".drawing") ? drawings.indexOf(entry.target) * 85 : 0;
      animate(entry.target, [
        {translate: "0 18px", opacity: .65},
        {translate: "0 0", opacity: 1}
      ], 550, delay);
    }
  });
  const drawings = Array.from(document.querySelectorAll(".drawing"));
  for (const item of [...drawings, ...document.querySelectorAll(".collage, .portrait, .desk-stage")]) {
    arrivals.observe(item);
  }
  function bind(button, part, transform) {
    const trigger = document.querySelector(button);
    trigger.onclick = () => animate(trigger.querySelector(part), {transform}, 690);
  }
  bind("#day .shine", "svg", ["rotate(0deg)", "rotate(185deg)", "rotate(180deg)"]);
  bind("#day .twinkle", "svg", ["scale(1)", "scale(.65)", "scale(1.2)", "scale(1)"]);
  document.querySelector("#day .steam").onclick = event => {
    event.currentTarget.querySelectorAll("path").forEach((path, i) =>
      animate(path, [
        {transform: "translateY(0)", opacity: 1},
        {transform: "translateY(-17px)", opacity: 0, offset: .43},
        {transform: "translateY(7px)", opacity: 0, offset: .47},
        {transform: "translateY(0)", opacity: 1}
      ], 720, i * 65));
  };
  bind(".choice:nth-child(1) button", ".print2",
    ["none", "translate(-15px,-20px) rotate(-9deg)", "rotate(4deg)", "none"]);
  bind(".choice:nth-child(2) button", ".flare",
    ["scale(1)", "rotate(180deg) scale(1.4)", "rotate(360deg)"]);
  bind(".choice:nth-child(3) button", ".plane",
    ["none", "translate(-13px,8px)", "translate(46px,-22px) rotate(-7deg)", "none"]);
})();
