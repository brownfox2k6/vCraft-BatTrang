/**
 * Homepage exhibition controller (/):
 * 1. Full-bleed Hero cross-fade slideshow with pause-on-hover & reduced-motion support
 * 2. Horizontal scroll-snap carousel navigation buttons (workshops & products)
 * 3. Instant AJAX category filtering on "Featured Ceramics" via apiFetch
 * 4. Interactive "Ngũ Men Cổ Bát Tràng" glaze palette switcher (mouse + roving keyboard)
 * 5. Interactive "5 bước Đất hoá Tinh hoa" sticky craft process switcher
 * 6. Subtle one-shot scroll reveal via IntersectionObserver
 */

import { apiFetch } from "./api.js";

const REDUCED_MOTION = window.matchMedia("(prefers-reduced-motion: reduce)");

function initHeroSlideshow() {
  const hero = document.querySelector("[data-hero-slideshow]");
  if (!(hero instanceof HTMLElement)) {
    return;
  }

  const slides = Array.from(hero.querySelectorAll("[data-hero-slide]"));
  const dots = Array.from(hero.querySelectorAll("[data-hero-dot]"));
  const captionEl = hero.querySelector("[data-hero-caption]");

  if (slides.length <= 1) {
    return;
  }

  let currentIndex = 0;
  let timerId = null;

  function showSlide(nextIndex) {
    const normalized = ((nextIndex % slides.length) + slides.length) % slides.length;
    currentIndex = normalized;

    slides.forEach((slide, idx) => {
      const active = idx === normalized;
      slide.classList.toggle("vcraft-hero-slide-active", active);
      slide.setAttribute("aria-hidden", active ? "false" : "true");
    });

    dots.forEach((dot, idx) => {
      const active = idx === normalized;
      dot.setAttribute("aria-pressed", active ? "true" : "false");
      dot.classList.toggle("w-7", active);
      dot.classList.toggle("bg-on-cobalt", active);
      dot.classList.toggle("w-2", !active);
      dot.classList.toggle("bg-on-cobalt/45", !active);
    });

    const activeSlide = slides[normalized];
    if (captionEl && activeSlide instanceof HTMLElement) {
      captionEl.textContent = activeSlide.dataset.caption || "";
    }
  }

  function stopAutoPlay() {
    if (timerId !== null) {
      window.clearInterval(timerId);
      timerId = null;
    }
  }

  function startAutoPlay() {
    stopAutoPlay();
    if (REDUCED_MOTION.matches || document.hidden) {
      return;
    }
    timerId = window.setInterval(() => {
      showSlide(currentIndex + 1);
    }, 6000);
  }

  dots.forEach((dot, idx) => {
    dot.addEventListener("click", () => {
      showSlide(idx);
      startAutoPlay();
    });
  });

  hero.addEventListener("mouseenter", stopAutoPlay);
  hero.addEventListener("mouseleave", startAutoPlay);
  hero.addEventListener("focusin", stopAutoPlay);
  hero.addEventListener("focusout", (event) => {
    const related = event.relatedTarget;
    if (!(related instanceof Node) || !hero.contains(related)) {
      startAutoPlay();
    }
  });
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) {
      stopAutoPlay();
    } else {
      startAutoPlay();
    }
  });
  REDUCED_MOTION.addEventListener("change", () => {
    if (REDUCED_MOTION.matches) {
      stopAutoPlay();
    } else {
      startAutoPlay();
    }
  });

  showSlide(0);
  startAutoPlay();
}

function syncCarouselButtons(track, prevBtn, nextBtn) {
  if (!(track instanceof HTMLElement)) {
    return;
  }
  const maxScroll = Math.max(0, track.scrollWidth - track.clientWidth);
  if (prevBtn instanceof HTMLButtonElement) {
    prevBtn.disabled = track.scrollLeft <= 4;
  }
  if (nextBtn instanceof HTMLButtonElement) {
    nextBtn.disabled = track.scrollLeft >= maxScroll - 4;
  }
}

function initCarousels() {
  const tracks = document.querySelectorAll("[data-carousel-track]");
  tracks.forEach((track) => {
    if (!(track instanceof HTMLElement)) {
      return;
    }
    const name = track.dataset.carouselTrack;
    if (!name) {
      return;
    }
    const prevBtn = document.querySelector(`[data-carousel-prev="${name}"]`);
    const nextBtn = document.querySelector(`[data-carousel-next="${name}"]`);

    const stepDistance = () => Math.max(240, Math.round(track.clientWidth * 0.78));

    [
      [prevBtn, -1],
      [nextBtn, 1],
    ].forEach(([btn, direction]) => {
      if (btn instanceof HTMLButtonElement) {
        btn.addEventListener("click", () => {
          track.scrollBy({
            left: direction * stepDistance(),
            behavior: REDUCED_MOTION.matches ? "auto" : "smooth",
          });
        });
      }
    });

    let rafId = 0;
    const scheduleSync = () => {
      if (rafId) {
        return;
      }
      rafId = window.requestAnimationFrame(() => {
        rafId = 0;
        syncCarouselButtons(track, prevBtn, nextBtn);
      });
    };

    track.addEventListener("scroll", scheduleSync, { passive: true });
    window.addEventListener("resize", scheduleSync, { passive: true });
    syncCarouselButtons(track, prevBtn, nextBtn);
  });
}

function buildProductGalleryCard(item, noCoverLabel) {
  const article = document.createElement("article");
  article.className = "group flex w-[72vw] max-w-[276px] shrink-0 snap-start flex-col sm:w-[248px] lg:w-[272px]";

  const mediaLink = document.createElement("a");
  mediaLink.href = item.url;
  mediaLink.className =
    "relative block aspect-[4/5] w-full overflow-hidden rounded-2xl border border-clay-border/80 bg-cream-deep shadow-xs transition-all duration-300 group-hover:-translate-y-1 group-hover:border-cobalt/35 group-hover:shadow-md focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-cobalt";

  if (item.cover_image && item.cover_image.medium_url) {
    const img = document.createElement("img");
    img.src = item.cover_image.medium_url;
    img.srcset = `${item.cover_image.thumb_url} 400w, ${item.cover_image.medium_url} 960w, ${item.cover_image.large_url} 1600w`;
    img.sizes = "(max-width: 640px) 72vw, 272px";
    img.alt = item.name || "";
    img.loading = "lazy";
    img.decoding = "async";
    img.className = "h-full w-full object-cover transition-transform duration-500 group-hover:scale-105";
    mediaLink.append(img);
  } else {
    const fallback = document.createElement("div");
    fallback.className =
      "flex h-full w-full flex-col items-center justify-center gap-1.5 px-4 text-center text-ink-muted";
    const titleSpan = document.createElement("span");
    titleSpan.className = "font-display text-base font-semibold text-cobalt";
    titleSpan.textContent = item.name || "";
    const labelSpan = document.createElement("span");
    labelSpan.className = "text-[11px] font-semibold uppercase tracking-[0.18em] text-terracotta";
    labelSpan.textContent = noCoverLabel;
    fallback.append(titleSpan, labelSpan);
    mediaLink.append(fallback);
  }

  const body = document.createElement("div");
  body.className = "flex flex-1 flex-col pt-3.5";

  const glaze = document.createElement("p");
  glaze.className = "text-[11px] font-semibold uppercase tracking-[0.14em] text-terracotta";
  glaze.textContent = item.glaze_label || "";

  const heading = document.createElement("h3");
  heading.className =
    "mt-1 font-display text-base font-bold leading-snug text-ink transition-colors group-hover:text-cobalt";
  const titleLink = document.createElement("a");
  titleLink.href = item.url;
  titleLink.className = "hover:underline";
  titleLink.textContent = item.name || "";
  heading.append(titleLink);

  const metaRow = document.createElement("div");
  metaRow.className = "mt-2 flex items-baseline justify-between gap-2 text-xs";

  const workshopLink = document.createElement("a");
  workshopLink.href = `/xuong/${item.workshop_slug}`;
  workshopLink.className = "truncate font-medium text-ink-muted transition-colors hover:text-cobalt hover:underline";
  workshopLink.textContent = item.workshop_name || "";

  const price = document.createElement("span");
  price.className = "shrink-0 font-display text-sm font-bold text-cobalt";
  price.textContent = item.price_formatted || "";

  metaRow.append(workshopLink, price);
  body.append(glaze, heading, metaRow);
  article.append(mediaLink, body);
  return article;
}

function initCategoryFilter() {
  const section = document.querySelector("[data-home-products-section]");
  if (!(section instanceof HTMLElement)) {
    return;
  }

  const tabs = Array.from(section.querySelectorAll("[data-home-category-tab]"));
  const track = section.querySelector("[data-home-products-track]");
  const statusEl = section.querySelector("[data-home-products-status]");
  const emptyEl = section.querySelector("[data-home-products-empty]");
  const emptyCtaEl = section.querySelector("[data-home-products-empty-cta]");
  const prevBtn = document.querySelector('[data-carousel-prev="products"]');
  const nextBtn = document.querySelector('[data-carousel-next="products"]');

  if (tabs.length === 0 || !(track instanceof HTMLElement)) {
    return;
  }

  const initialCards = Array.from(track.children).map((node) => node.cloneNode(true));
  const noCoverLabel = section.dataset.noCoverLabel || "";
  const loadingLabel = section.dataset.loadingLabel || "Loading...";
  let activeController = null;

  function setActiveTab(selectedTab) {
    tabs.forEach((tab) => {
      if (!(tab instanceof HTMLElement)) {
        return;
      }
      const active = tab === selectedTab;
      tab.setAttribute("aria-current", active ? "true" : "false");
      tab.classList.toggle("border-cobalt", active);
      tab.classList.toggle("text-cobalt", active);
      tab.classList.toggle("font-semibold", active);
      tab.classList.toggle("border-transparent", !active);
      tab.classList.toggle("text-ink-muted", !active);
      tab.classList.toggle("font-medium", !active);
    });
  }

  function showStatus(msg) {
    if (!(statusEl instanceof HTMLElement)) {
      return;
    }
    statusEl.textContent = msg;
    statusEl.hidden = !msg;
  }

  function showEmptyState(categorySlug) {
    if (emptyEl instanceof HTMLElement) {
      emptyEl.hidden = false;
    }
    if (emptyCtaEl instanceof HTMLAnchorElement) {
      emptyCtaEl.href = categorySlug ? `/kham-pha?category=${encodeURIComponent(categorySlug)}` : "/kham-pha";
    }
  }

  function hideEmptyState() {
    if (emptyEl instanceof HTMLElement) {
      emptyEl.hidden = true;
    }
  }

  tabs.forEach((tab) => {
    if (!(tab instanceof HTMLAnchorElement)) {
      return;
    }
    tab.addEventListener("click", async (event) => {
      event.preventDefault();
      const categorySlug = tab.dataset.category || "";
      setActiveTab(tab);

      if (activeController) {
        activeController.abort();
        activeController = null;
      }

      if (!categorySlug) {
        showStatus("");
        track.innerHTML = "";
        initialCards.forEach((node) => track.append(node.cloneNode(true)));
        track.hidden = initialCards.length === 0;
        if (initialCards.length === 0) {
          showEmptyState("");
        } else {
          hideEmptyState();
        }
        track.scrollLeft = 0;
        syncCarouselButtons(track, prevBtn, nextBtn);
        return;
      }

      const controller = new AbortController();
      activeController = controller;
      hideEmptyState();
      showStatus(loadingLabel);

      try {
        const params = new URLSearchParams({
          category: categorySlug,
          page_size: "8",
        });
        const res = await apiFetch(`/api/products?${params.toString()}`, {
          signal: controller.signal,
        });
        if (controller.signal.aborted) {
          return;
        }
        showStatus("");
        const items = Array.isArray(res.data) ? res.data : [];
        track.innerHTML = "";
        if (items.length === 0) {
          track.hidden = true;
          showEmptyState(categorySlug);
        } else {
          track.hidden = false;
          hideEmptyState();
          items.forEach((item) => {
            track.append(buildProductGalleryCard(item, noCoverLabel));
          });
        }
        track.scrollLeft = 0;
        syncCarouselButtons(track, prevBtn, nextBtn);
      } catch (err) {
        if (err && err.name === "AbortError") {
          return;
        }
        showStatus("");
        window.location.assign(tab.href);
      }
    });
  });
}

function initGlazeShowcase() {
  const root = document.querySelector("[data-glaze-showcase]");
  if (!(root instanceof HTMLElement)) {
    return;
  }

  const tabs = Array.from(root.querySelectorAll("[data-glaze-tab]"));
  const panels = Array.from(root.querySelectorAll("[data-glaze-panel]"));

  if (tabs.length === 0 || panels.length === 0) {
    return;
  }

  function selectGlaze(targetIndex, { moveFocus = false } = {}) {
    const normalized = ((targetIndex % tabs.length) + tabs.length) % tabs.length;
    const activeTab = tabs[normalized];
    if (!(activeTab instanceof HTMLButtonElement)) {
      return;
    }
    const activeCode = activeTab.dataset.glazeTab || "";

    tabs.forEach((tab, idx) => {
      if (!(tab instanceof HTMLButtonElement)) {
        return;
      }
      const isSelected = idx === normalized;
      tab.setAttribute("aria-checked", isSelected ? "true" : "false");
      tab.tabIndex = isSelected ? 0 : -1;
    });

    panels.forEach((panel) => {
      if (!(panel instanceof HTMLElement)) {
        return;
      }
      panel.hidden = panel.dataset.glazePanel !== activeCode;
    });

    if (moveFocus) {
      activeTab.focus();
    }
  }

  tabs.forEach((tab, idx) => {
    if (!(tab instanceof HTMLButtonElement)) {
      return;
    }
    tab.addEventListener("click", () => selectGlaze(idx));
    tab.addEventListener("keydown", (event) => {
      let nextIdx = null;
      if (event.key === "ArrowRight" || event.key === "ArrowDown") {
        nextIdx = idx + 1;
      } else if (event.key === "ArrowLeft" || event.key === "ArrowUp") {
        nextIdx = idx - 1;
      } else if (event.key === "Home") {
        nextIdx = 0;
      } else if (event.key === "End") {
        nextIdx = tabs.length - 1;
      }

      if (nextIdx !== null) {
        event.preventDefault();
        selectGlaze(nextIdx, { moveFocus: true });
      }
    });
  });

  selectGlaze(0);
}

function initCraftProcess() {
  const root = document.querySelector("[data-craft-process]");
  if (!(root instanceof HTMLElement)) {
    return;
  }

  const buttons = Array.from(root.querySelectorAll("[data-craft-step]"));
  const images = Array.from(root.querySelectorAll("[data-craft-step-img]"));
  const kickerEl = root.querySelector("[data-craft-caption-kicker]");
  const captionEl = root.querySelector("[data-craft-caption-text]");

  if (buttons.length === 0) {
    return;
  }

  function activateStep(stepIndex) {
    const activeBtn = buttons[stepIndex];
    buttons.forEach((btn, idx) => {
      if (!(btn instanceof HTMLButtonElement)) {
        return;
      }
      const active = idx === stepIndex;
      if (active) {
        btn.setAttribute("aria-current", "step");
      } else {
        btn.removeAttribute("aria-current");
      }
      btn.classList.toggle("border-cobalt/55", active);
      btn.classList.toggle("bg-surface", active);
      btn.classList.toggle("shadow-xs", active);
      btn.classList.toggle("border-clay-border/70", !active);
      btn.classList.toggle("bg-surface/40", !active);

      const badge = btn.querySelector("[data-craft-step-num]");
      if (badge instanceof HTMLElement) {
        badge.classList.toggle("bg-cobalt-action", active);
        badge.classList.toggle("text-on-cobalt", active);
        badge.classList.toggle("bg-cobalt-soft", !active);
        badge.classList.toggle("text-cobalt", !active);
      }
    });

    images.forEach((img, idx) => {
      if (!(img instanceof HTMLElement)) {
        return;
      }
      const active = idx === stepIndex;
      img.classList.toggle("opacity-100", active);
      img.classList.toggle("opacity-0", !active);
      img.classList.toggle("z-10", active);
      img.setAttribute("aria-hidden", active ? "false" : "true");
    });

    if (activeBtn instanceof HTMLButtonElement) {
      if (kickerEl instanceof HTMLElement) {
        kickerEl.textContent = activeBtn.dataset.stepKicker || "";
      }
      if (captionEl instanceof HTMLElement) {
        captionEl.textContent = activeBtn.dataset.stepCaption || "";
      }
    }
  }

  buttons.forEach((btn, idx) => {
    btn.addEventListener("click", () => activateStep(idx));
  });

  activateStep(0);
}

function initScrollReveal() {
  if (REDUCED_MOTION.matches || typeof IntersectionObserver === "undefined") {
    return;
  }
  const targets = Array.from(document.querySelectorAll("[data-reveal]"));
  if (targets.length === 0) {
    return;
  }
  document.documentElement.classList.add("vcraft-reveal-ready");

  const observer = new IntersectionObserver(
    (entries) => {
      entries.forEach((entry) => {
        if (entry.isIntersecting) {
          entry.target.classList.add("vcraft-reveal-visible");
          observer.unobserve(entry.target);
        }
      });
    },
    { threshold: 0.08, rootMargin: "0px 0px -24px 0px" },
  );

  targets.forEach((el) => observer.observe(el));
}

initHeroSlideshow();
initCarousels();
initCategoryFilter();
initGlazeShowcase();
initCraftProcess();
initScrollReveal();
