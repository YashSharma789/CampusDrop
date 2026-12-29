// One frame per input update. No animation loop when the pointer is idle.
const motion = (() => {
  const fine = matchMedia("(any-hover: hover) and (any-pointer: fine)");
  const reducedMotion = matchMedia("(prefers-reduced-motion: reduce)");
  const root = document.documentElement;
  const light = document.createElement("div");
  light.className = "ambient";
  light.setAttribute("aria-hidden", "true");
  document.body.prepend(light);
  const progress = document.createElement("div");
  progress.className = "readingLine";
  progress.setAttribute("aria-hidden", "true");
  document.body.append(progress);

  let x = -1,
    y = -1,
    raf = 0,
    card,
    linked,
    keyboard = false;
  const panels =
    ".hero, article[data-parcel], aside .panel, .metrics .panel, .login";
  const deskSelector = "article[data-parcel],aside .location";
  const canMove = () => !reducedMotion.matches && !document.hidden;
  const observe =
    "IntersectionObserver" in window
      ? new IntersectionObserver(
          (entries) => {
            let order = 0;
            for (const entry of entries) {
              if (!entry.isIntersecting) continue;
              observe.unobserve(entry.target);
              if (
                !canMove() ||
                !entry.target.isConnected ||
                !entry.target.animate
              )
                continue;
              entry.target.animate(
                [
                  { opacity: 0.34, translate: "0 13px" },
                  { opacity: 1, translate: "0 0" },
                ],
                {
                  duration: 390,
                  delay: Math.min(3, order++) * 47,
                  easing: "cubic-bezier(.18,.75,.24,1)",
                  fill: "backwards",
                },
              );
            }
          },
          { rootMargin: "0px 0px -6px 0px" },
        )
      : null;

  function pair(el) {
    if (linked === el) return;
    linked = el;
    document
      .querySelectorAll(".paired")
      .forEach((item) => item.classList.remove("paired"));
    if (!el) return;
    const isDesk = el.matches(".location");
    const point = isDesk ? el.dataset.id : el.dataset.desk;
    if (!point) return;
    document
      .querySelectorAll(isDesk ? "article[data-desk]" : "aside .location")
      .forEach((item) => {
        if ((isDesk ? item.dataset.desk : item.dataset.id) === point)
          item.classList.add("paired");
      });
  }
  function schedule() {
    if (!raf && !document.hidden) raf = requestAnimationFrame(draw);
  }
  function draw() {
    raf = 0;
    const enabled = canMove();
    const limit = root.scrollHeight - innerHeight;
    const amount =
      enabled && limit > 2 ? Math.max(0, Math.min(1, scrollY / limit)) : 0;
    const open = !!document.querySelector("dialog[open]");
    const mouse =
      enabled && fine.matches && x >= 0 && y >= 0 && !open && !keyboard;
    const target = mouse ? document.elementFromPoint(x, y) : null;
    const panel = target?.closest(panels);
    const rect = panel?.getBoundingClientRect();
    const map = document.querySelector(".hero .art");
    if (map) {
      const depth = enabled ? Math.min(10, Math.max(0, scrollY * 0.06)) : 0;
      map.style.setProperty("--depth", depth.toFixed(1) + "px");
    }
    progress.style.transform = "scaleX(" + amount + ")";
    if (card !== panel) {
      card?.classList.remove("lit");
      card = panel;
      card?.classList.add("lit");
    }
    if (mouse)
      light.style.transform =
        "translate3d(" + (x - 270) + "px," + (y - 270) + "px,0)";
    light.classList.toggle("visible", mouse);
    if (rect && rect.width && rect.height) {
      const dx = x - rect.left,
        dy = y - rect.top;
      panel.style.setProperty("--mx", Math.round(dx) + "px");
      panel.style.setProperty("--my", Math.round(dy) + "px");
      if (panel.matches(".hero")) {
        panel.style.setProperty(
          "--pan-x",
          ((dx / rect.width - 0.5) * 16).toFixed(2) + "px",
        );
        panel.style.setProperty(
          "--pan-y",
          ((dy / rect.height - 0.5) * 10).toFixed(2) + "px",
        );
      }
    }
    const active = keyboard ? document.activeElement : target;
    pair(open ? null : active?.closest(deskSelector));
  }
  function reset() {
    x = y = -1;
    card?.classList.remove("lit");
    card = null;
    light.classList.remove("visible");
    pair(null);
  }
  function sync(first = false) {
    observe?.disconnect();
    if (observe && first && canMove()) {
      document
        .querySelectorAll(
          ".columns>.grow,aside>.panel,.metrics>.panel,#list>article",
        )
        .forEach((el) => {
          // The list has its own entrance. Only reveal individual rows below the fold.
          if (
            !el.matches("article") ||
            el.getBoundingClientRect().top >= innerHeight
          )
            observe.observe(el);
        });
    }
    // A new list can replace the source or its counterpart under a stationary pointer.
    pair(null);
    schedule();
  }
  document.addEventListener(
    "pointermove",
    (e) => {
      if (e.pointerType === "touch" || !fine.matches || !canMove()) return;
      keyboard = false;
      x = e.clientX;
      y = e.clientY;
      schedule();
    },
    { passive: true },
  );
  document.addEventListener(
    "pointerdown",
    (e) => {
      keyboard = false;
      if (e.pointerType === "touch") reset();
    },
    { passive: true },
  );
  document.addEventListener("keydown", (e) => {
    if (e.key === "Tab") {
      keyboard = true;
      schedule();
    }
  });
  document.addEventListener("focusin", schedule);
  document.addEventListener("focusout", schedule);
  document.querySelector("dialog").addEventListener("close", schedule);
  document.addEventListener("visibilitychange", () =>
    document.hidden ? reset() : schedule(),
  );
  window.addEventListener("scroll", schedule, { passive: true });
  window.addEventListener("resize", schedule);
  window.addEventListener("blur", reset);
  root.addEventListener("pointerleave", reset);
  reducedMotion.addEventListener("change", () => {
    reset();
    sync();
    if (reducedMotion.matches)
      document.getAnimations().forEach((a) => a.cancel());
  });
  if ("ResizeObserver" in window)
    new ResizeObserver(schedule).observe(document.body);
  return { sync };
})();
