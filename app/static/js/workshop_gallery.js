/**
 * Accessible lightbox viewer for public workshop gallery and certificate photos (/xuong/{slug}).
 */

function initWorkshopGalleryLightbox() {
  const modal = document.querySelector("[data-gallery-lightbox]");
  if (!(modal instanceof HTMLElement)) {
    return;
  }

  const imageEl = modal.querySelector("[data-lightbox-image]");
  const counterEl = modal.querySelector("[data-lightbox-counter]");
  const closeBtn = modal.querySelector("[data-lightbox-close]");
  const prevBtn = modal.querySelector("[data-lightbox-prev]");
  const nextBtn = modal.querySelector("[data-lightbox-next]");

  if (!(imageEl instanceof HTMLImageElement)) {
    return;
  }

  /** @type {Array<{src: string, alt: string}>} */
  let currentItems = [];
  let currentIndex = 0;
  /** @type {HTMLElement | null} */
  let lastTrigger = null;

  function renderCurrent() {
    const item = currentItems[currentIndex];
    if (!item) {
      return;
    }
    imageEl.src = item.src;
    imageEl.alt = item.alt;
    if (counterEl) {
      counterEl.textContent = `${currentIndex + 1} / ${currentItems.length}`;
    }
    const single = currentItems.length <= 1;
    if (prevBtn instanceof HTMLButtonElement) {
      prevBtn.hidden = single;
    }
    if (nextBtn instanceof HTMLButtonElement) {
      nextBtn.hidden = single;
    }
  }

  function openLightbox(group, index, trigger) {
    const triggers = Array.from(
      document.querySelectorAll(`[data-lightbox-trigger][data-lightbox-group="${CSS.escape(group)}"]`),
    ).filter((el) => el instanceof HTMLElement);

    // Deduplicate hero + thumbnail index 0 when both reference the same photo index
    /** @type {Map<number, {src: string, alt: string}>} */
    const byIndex = new Map();
    for (const el of triggers) {
      const idx = Number(el.dataset.lightboxIndex || "0");
      const src = el.dataset.lightboxSrc || "";
      if (src && !byIndex.has(idx)) {
        byIndex.set(idx, { src, alt: el.dataset.lightboxAlt || "" });
      }
    }

    const sortedKeys = Array.from(byIndex.keys()).sort((a, b) => a - b);
    currentItems = sortedKeys.map((k) => byIndex.get(k)).filter(Boolean);
    if (currentItems.length === 0) {
      return;
    }

    const pos = sortedKeys.indexOf(index);
    currentIndex = pos >= 0 ? pos : 0;
    lastTrigger = trigger instanceof HTMLElement ? trigger : null;

    renderCurrent();
    modal.hidden = false;
    document.body.style.overflow = "hidden";
    if (closeBtn instanceof HTMLButtonElement) {
      closeBtn.focus();
    }
  }

  function closeLightbox() {
    if (modal.hidden) {
      return;
    }
    modal.hidden = true;
    imageEl.removeAttribute("src");
    imageEl.alt = "";
    document.body.style.overflow = "";
    if (lastTrigger instanceof HTMLElement) {
      lastTrigger.focus();
    }
  }

  function step(delta) {
    if (currentItems.length <= 1) {
      return;
    }
    currentIndex = (currentIndex + delta + currentItems.length) % currentItems.length;
    renderCurrent();
  }

  document.addEventListener("click", (event) => {
    const target = event.target;
    if (!(target instanceof Element)) {
      return;
    }
    const trigger = target.closest("[data-lightbox-trigger]");
    if (trigger instanceof HTMLElement) {
      const group = trigger.dataset.lightboxGroup || "workshop";
      const idx = Number(trigger.dataset.lightboxIndex || "0");
      openLightbox(group, idx, trigger);
    }
  });

  if (closeBtn instanceof HTMLButtonElement) {
    closeBtn.addEventListener("click", closeLightbox);
  }
  if (prevBtn instanceof HTMLButtonElement) {
    prevBtn.addEventListener("click", () => step(-1));
  }
  if (nextBtn instanceof HTMLButtonElement) {
    nextBtn.addEventListener("click", () => step(1));
  }

  modal.addEventListener("click", (event) => {
    if (event.target === modal) {
      closeLightbox();
    }
  });

  document.addEventListener("keydown", (event) => {
    if (modal.hidden) {
      return;
    }
    if (event.key === "Escape") {
      event.preventDefault();
      closeLightbox();
    } else if (event.key === "ArrowLeft") {
      event.preventDefault();
      step(-1);
    } else if (event.key === "ArrowRight") {
      event.preventDefault();
      step(1);
    }
  });
}

initWorkshopGalleryLightbox();
