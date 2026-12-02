/**
 * Interactive WebP gallery switcher and accessible lightbox zoom for /san-pham/{slug}.
 */

function isSafeMediaUrl(url) {
  return (
    typeof url === "string" &&
    url.startsWith("/") &&
    !url.startsWith("//") &&
    !url.startsWith("/\\")
  );
}

function getFocusableElements(container) {
  const selector =
    'a[href], button:not([disabled]), input:not([disabled]), [tabindex]:not([tabindex="-1"])';
  return Array.from(container.querySelectorAll(selector)).filter(
    (el) => el instanceof HTMLElement && !el.hidden && el.offsetParent !== null,
  );
}

function initProductGallery(root) {
  if (!(root instanceof HTMLElement)) {
    return;
  }

  const mainImg = root.querySelector("[data-gallery-main-img]");
  const zoomBtn = root.querySelector("[data-gallery-zoom]");
  const thumbButtons = Array.from(root.querySelectorAll("[data-gallery-thumb]")).filter(
    (el) => el instanceof HTMLButtonElement,
  );

  if (!(mainImg instanceof HTMLImageElement)) {
    return;
  }

  const photos =
    thumbButtons.length > 0
      ? thumbButtons.map((btn, idx) => ({
          index: idx,
          thumbUrl: btn.dataset.thumbUrl || "",
          mediumUrl: btn.dataset.mediumUrl || "",
          largeUrl: btn.dataset.largeUrl || "",
          width: btn.dataset.width || "",
          height: btn.dataset.height || "",
          alt: btn.dataset.alt || mainImg.alt || "",
          button: btn,
        }))
      : zoomBtn instanceof HTMLElement && zoomBtn.dataset.largeUrl
        ? [
            {
              index: 0,
              thumbUrl: "",
              mediumUrl: mainImg.getAttribute("src") || "",
              largeUrl: zoomBtn.dataset.largeUrl || "",
              width: mainImg.getAttribute("width") || "",
              height: mainImg.getAttribute("height") || "",
              alt: zoomBtn.dataset.alt || mainImg.alt || "",
              button: null,
            },
          ]
        : [];

  if (photos.length === 0) {
    return;
  }

  let activeIndex = 0;

  function selectPhoto(nextIndex) {
    if (photos.length === 0) {
      return;
    }
    const normalized = ((nextIndex % photos.length) + photos.length) % photos.length;
    const photo = photos[normalized];
    if (!photo) {
      return;
    }
    activeIndex = normalized;

    if (
      isSafeMediaUrl(photo.largeUrl) &&
      isSafeMediaUrl(photo.mediumUrl) &&
      isSafeMediaUrl(photo.thumbUrl)
    ) {
      mainImg.src = photo.largeUrl;
      mainImg.srcset = `${photo.thumbUrl} 400w, ${photo.mediumUrl} 960w, ${photo.largeUrl} 1600w`;
    } else if (isSafeMediaUrl(photo.mediumUrl)) {
      mainImg.removeAttribute("srcset");
      mainImg.src = photo.mediumUrl;
    }
    mainImg.alt = photo.alt;
    if (photo.width) mainImg.setAttribute("width", photo.width);
    if (photo.height) mainImg.setAttribute("height", photo.height);

    if (zoomBtn instanceof HTMLElement) {
      zoomBtn.dataset.lightboxIndex = String(activeIndex);
    }

    photos.forEach((item, idx) => {
      if (!(item.button instanceof HTMLButtonElement)) {
        return;
      }
      const isCurrent = idx === activeIndex;
      item.button.setAttribute("aria-current", String(isCurrent));
      item.button.classList.toggle("border-cobalt", isCurrent);
      item.button.classList.toggle("ring-2", isCurrent);
      item.button.classList.toggle("ring-cobalt/25", isCurrent);
      item.button.classList.toggle("border-clay-border", !isCurrent);
      item.button.classList.toggle("hover:border-cobalt/50", !isCurrent);
    });
  }

  thumbButtons.forEach((btn, idx) => {
    btn.addEventListener("click", () => {
      selectPhoto(idx);
    });
  });

  // Lightbox modal
  const modal = root.querySelector("[data-product-lightbox]");
  if (!(modal instanceof HTMLElement)) {
    return;
  }

  const lightboxImg = modal.querySelector("[data-lightbox-image]");
  const counterEl = modal.querySelector("[data-lightbox-counter]");
  const closeBtn = modal.querySelector("[data-lightbox-close]");
  const prevBtn = modal.querySelector("[data-lightbox-prev]");
  const nextBtn = modal.querySelector("[data-lightbox-next]");

  if (!(lightboxImg instanceof HTMLImageElement)) {
    return;
  }

  /** @type {HTMLElement | null} */
  let lastTrigger = null;

  function renderLightboxPhoto() {
    const photo = photos[activeIndex];
    if (!photo) {
      return;
    }
    const targetSrc = isSafeMediaUrl(photo.largeUrl)
      ? photo.largeUrl
      : isSafeMediaUrl(photo.mediumUrl)
        ? photo.mediumUrl
        : "";
    if (targetSrc) {
      lightboxImg.src = targetSrc;
    }
    lightboxImg.alt = photo.alt;
    if (counterEl instanceof HTMLElement) {
      counterEl.textContent = `${activeIndex + 1} / ${photos.length}`;
    }
    const isSingle = photos.length <= 1;
    if (prevBtn instanceof HTMLButtonElement) {
      prevBtn.hidden = isSingle;
    }
    if (nextBtn instanceof HTMLButtonElement) {
      nextBtn.hidden = isSingle;
    }
  }

  function openLightbox(index, trigger) {
    selectPhoto(index);
    lastTrigger = trigger instanceof HTMLElement ? trigger : null;
    renderLightboxPhoto();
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
    lightboxImg.removeAttribute("src");
    lightboxImg.alt = "";
    document.body.style.overflow = "";
    if (lastTrigger instanceof HTMLElement && lastTrigger.offsetParent !== null) {
      lastTrigger.focus();
    }
  }

  function stepLightbox(delta) {
    if (photos.length <= 1) {
      return;
    }
    selectPhoto(activeIndex + delta);
    renderLightboxPhoto();
  }

  if (zoomBtn instanceof HTMLElement) {
    zoomBtn.addEventListener("click", () => {
      const idx = Number(zoomBtn.dataset.lightboxIndex || String(activeIndex));
      openLightbox(Number.isFinite(idx) ? idx : activeIndex, zoomBtn);
    });
  }

  if (closeBtn instanceof HTMLButtonElement) {
    closeBtn.addEventListener("click", closeLightbox);
  }
  if (prevBtn instanceof HTMLButtonElement) {
    prevBtn.addEventListener("click", () => stepLightbox(-1));
  }
  if (nextBtn instanceof HTMLButtonElement) {
    nextBtn.addEventListener("click", () => stepLightbox(1));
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

    if (event.key === "Tab") {
      const focusable = getFocusableElements(modal);
      if (focusable.length === 0) {
        return;
      }
      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      const insideModal =
        document.activeElement instanceof Node && modal.contains(document.activeElement);
      if (!insideModal) {
        event.preventDefault();
        (event.shiftKey ? last : first).focus();
        return;
      }
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
      return;
    }

    if (event.key === "Escape") {
      event.preventDefault();
      event.stopPropagation();
      closeLightbox();
    } else if (event.key === "ArrowLeft") {
      event.preventDefault();
      stepLightbox(-1);
    } else if (event.key === "ArrowRight") {
      event.preventDefault();
      stepLightbox(1);
    }
  });
}

document.querySelectorAll("[data-product-gallery-root]").forEach((root) => {
  initProductGallery(root);
});
