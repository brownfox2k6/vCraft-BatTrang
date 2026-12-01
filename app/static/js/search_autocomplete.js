/**
 * Instant header search modal & ARIA combobox autocomplete (Issue #19).
 * Uses 250ms debounce + AbortController and builds all DOM via textContent (XSS-safe).
 */

const DEBOUNCE_MS = 250;
const MAX_QUERY_LENGTH = 100;
const VERIFIED_CHECK_PATH =
  "M16.704 5.29a1 1 0 0 1 .006 1.414l-7.25 7.3a1 1 0 0 1-1.42-.003L3.29 9.21a1 1 0 1 1 1.42-1.408l4.042 4.075 6.538-6.582a1 1 0 0 1 1.414-.005Z";

function isSafeRelativeUrl(url) {
  return (
    typeof url === "string" &&
    url.startsWith("/") &&
    !url.startsWith("//") &&
    !url.startsWith("/\\")
  );
}

function createVerifiedIcon() {
  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns, "svg");
  svg.setAttribute("class", "h-3 w-3 shrink-0");
  svg.setAttribute("viewBox", "0 0 20 20");
  svg.setAttribute("fill", "currentColor");
  svg.setAttribute("aria-hidden", "true");
  const path = document.createElementNS(ns, "path");
  path.setAttribute("fill-rule", "evenodd");
  path.setAttribute("clip-rule", "evenodd");
  path.setAttribute("d", VERIFIED_CHECK_PATH);
  svg.appendChild(path);
  return svg;
}

function buildThumbnail(thumbUrl, fallbackText) {
  const wrap = document.createElement("span");
  wrap.className =
    "flex h-10 w-10 shrink-0 items-center justify-center overflow-hidden rounded-lg border border-clay-border/80 bg-cream-deep";

  if (isSafeRelativeUrl(thumbUrl)) {
    const img = document.createElement("img");
    img.src = thumbUrl;
    img.alt = "";
    img.loading = "lazy";
    img.decoding = "async";
    img.className = "h-full w-full object-cover";
    wrap.appendChild(img);
  } else {
    const initial = document.createElement("span");
    initial.className = "font-display text-sm font-bold text-cobalt";
    initial.textContent = (fallbackText || "V").trim().charAt(0).toUpperCase();
    wrap.appendChild(initial);
  }
  return wrap;
}

function buildGroupHeading(title) {
  const heading = document.createElement("div");
  heading.className =
    "px-3 pb-1 pt-2 text-[11px] font-semibold uppercase tracking-[0.16em] text-terracotta";
  heading.setAttribute("role", "presentation");
  heading.textContent = title;
  return heading;
}

function createOptionAnchor(href, fallbackHref, optionId, extraClasses = "") {
  const link = document.createElement("a");
  link.id = optionId;
  link.href = isSafeRelativeUrl(href) ? href : fallbackHref;
  link.setAttribute("role", "option");
  link.setAttribute("aria-selected", "false");
  link.setAttribute("data-search-option", "");
  link.className =
    `flex items-center gap-3 rounded-xl px-3 py-2 text-left transition-colors hover:bg-cream-deep focus:outline-none ${extraClasses}`.trim();
  return link;
}

function buildProductOption(item, optionId) {
  const link = createOptionAnchor(item.url, "/kham-pha", optionId);
  const thumb = buildThumbnail(item.thumb_url, item.name);

  const meta = document.createElement("span");
  meta.className = "min-w-0 flex-1";

  const nameEl = document.createElement("span");
  nameEl.className = "block truncate text-sm font-semibold text-ink";
  nameEl.textContent = item.name || "";

  const wsEl = document.createElement("span");
  wsEl.className = "block truncate text-xs text-ink-muted";
  wsEl.textContent = item.workshop_name || "";

  meta.append(nameEl, wsEl);

  const priceEl = document.createElement("span");
  priceEl.className = "shrink-0 whitespace-nowrap text-xs font-bold text-cobalt sm:text-sm";
  priceEl.textContent = item.price_formatted || "";

  link.append(thumb, meta, priceEl);
  return link;
}

function buildWorkshopOption(item, optionId, verifiedLabel) {
  const link = createOptionAnchor(item.url, "/xuong", optionId);
  const thumb = buildThumbnail(item.thumb_url, item.name);

  const meta = document.createElement("span");
  meta.className = "min-w-0 flex-1";

  const titleRow = document.createElement("span");
  titleRow.className = "flex items-center gap-1.5";

  const nameEl = document.createElement("span");
  nameEl.className = "truncate text-sm font-semibold text-ink";
  nameEl.textContent = item.name || "";
  titleRow.appendChild(nameEl);

  if (item.is_verified) {
    const badge = document.createElement("span");
    badge.className =
      "inline-flex shrink-0 items-center gap-0.5 rounded-full bg-cobalt-soft px-1.5 py-0.5 text-[10px] font-semibold text-cobalt";
    badge.title = verifiedLabel;
    const badgeText = document.createElement("span");
    badgeText.textContent = verifiedLabel;
    badge.append(createVerifiedIcon(), badgeText);
    titleRow.appendChild(badge);
  }

  const artisanEl = document.createElement("span");
  artisanEl.className = "block truncate text-xs text-ink-muted";
  artisanEl.textContent = item.artisan_name || "";

  meta.append(titleRow, artisanEl);
  link.append(thumb, meta);
  return link;
}

function buildViewAllOption(query, exploreUrl, labelTpl, optionId) {
  const safeBase = isSafeRelativeUrl(exploreUrl) ? exploreUrl : "/kham-pha";
  const link = createOptionAnchor(
    `${safeBase}?q=${encodeURIComponent(query)}`,
    "/kham-pha",
    optionId,
    "mt-1 justify-between gap-2 border-t border-clay-border/70 py-2.5 text-xs font-semibold text-cobalt sm:text-sm",
  );

  const text = document.createElement("span");
  text.className = "truncate";
  text.textContent = labelTpl.replace("__QUERY__", () => query);

  const arrow = document.createElement("span");
  arrow.setAttribute("aria-hidden", "true");
  arrow.textContent = "→";

  link.append(text, arrow);
  return link;
}

function initSearchAutocomplete(container) {
  if (!(container instanceof HTMLElement)) {
    return null;
  }

  const form = container.querySelector("[data-search-form]");
  const input = container.querySelector("[data-search-input]");
  const listbox = container.querySelector("[data-search-listbox]");
  const statusEl = container.querySelector("[data-search-status]");
  const clearBtn = container.querySelector("[data-search-clear]");

  if (
    !(form instanceof HTMLFormElement) ||
    !(input instanceof HTMLInputElement) ||
    !(listbox instanceof HTMLElement)
  ) {
    return null;
  }

  const suggestEndpoint = isSafeRelativeUrl(container.dataset.suggestEndpoint)
    ? container.dataset.suggestEndpoint
    : "/api/search/suggest";
  const exploreUrl = isSafeRelativeUrl(container.dataset.exploreUrl)
    ? container.dataset.exploreUrl
    : "/kham-pha";
  const labels = {
    products: container.dataset.labelProducts || "Tác phẩm",
    workshops: container.dataset.labelWorkshops || "Xưởng gốm",
    verified: container.dataset.labelVerified || "Xưởng đã xác minh",
    empty: container.dataset.labelEmpty || "Không tìm thấy gợi ý phù hợp.",
    viewAll: container.dataset.labelViewAll || 'Xem tất cả kết quả cho "__QUERY__"',
    loading: container.dataset.labelLoading || "Đang tìm gợi ý...",
    error: container.dataset.labelError || "Không thể tải gợi ý lúc này.",
  };

  const idPrefix = listbox.id || "search-listbox";

  /** @type {AbortController | null} */
  let activeController = null;
  /** @type {number | null} */
  let debounceTimer = null;
  /** @type {HTMLElement[]} */
  let optionEls = [];
  let activeIndex = -1;

  function cancelPending() {
    if (debounceTimer !== null) {
      window.clearTimeout(debounceTimer);
      debounceTimer = null;
    }
    if (activeController) {
      activeController.abort();
      activeController = null;
    }
  }

  function syncClearButton() {
    if (clearBtn instanceof HTMLElement) {
      clearBtn.hidden = input.value.length === 0;
    }
  }

  function setStatusMessage(message) {
    if (!(statusEl instanceof HTMLElement)) {
      return;
    }
    statusEl.textContent = message || "";
    statusEl.hidden = !message;
  }

  function setActiveIndex(nextIndex) {
    optionEls.forEach((el, idx) => {
      const selected = idx === nextIndex;
      el.setAttribute("aria-selected", String(selected));
      el.classList.toggle("bg-cobalt-soft/80", selected);
    });
    activeIndex = nextIndex;
    if (activeIndex >= 0 && activeIndex < optionEls.length) {
      const activeEl = optionEls[activeIndex];
      input.setAttribute("aria-activedescendant", activeEl.id);
      activeEl.scrollIntoView({ block: "nearest" });
    } else {
      input.removeAttribute("aria-activedescendant");
    }
  }

  function closeListbox() {
    cancelPending();
    setStatusMessage("");
    listbox.hidden = true;
    listbox.replaceChildren();
    optionEls = [];
    activeIndex = -1;
    input.setAttribute("aria-expanded", "false");
    input.removeAttribute("aria-activedescendant");
  }

  function isDropdownVisible() {
    const statusVisible = statusEl instanceof HTMLElement && !statusEl.hidden;
    return !listbox.hidden || statusVisible;
  }

  function renderSuggestions(query, payload) {
    const products = Array.isArray(payload?.products) ? payload.products : [];
    const workshops = Array.isArray(payload?.workshops) ? payload.workshops : [];
    const fragment = document.createDocumentFragment();
    const collectedOptions = [];
    let optionCounter = 0;

    if (products.length > 0) {
      const group = document.createElement("div");
      group.setAttribute("role", "group");
      group.setAttribute("aria-label", labels.products);
      group.appendChild(buildGroupHeading(labels.products));
      for (const item of products) {
        const el = buildProductOption(item, `${idPrefix}-opt-${optionCounter}`);
        optionCounter += 1;
        collectedOptions.push(el);
        group.appendChild(el);
      }
      fragment.appendChild(group);
    }

    if (workshops.length > 0) {
      const group = document.createElement("div");
      group.setAttribute("role", "group");
      group.setAttribute("aria-label", labels.workshops);
      group.appendChild(buildGroupHeading(labels.workshops));
      for (const item of workshops) {
        const el = buildWorkshopOption(item, `${idPrefix}-opt-${optionCounter}`, labels.verified);
        optionCounter += 1;
        collectedOptions.push(el);
        group.appendChild(el);
      }
      fragment.appendChild(group);
    }

    if (products.length === 0 && workshops.length === 0) {
      setStatusMessage(labels.empty);
    } else {
      setStatusMessage("");
    }

    const viewAllEl = buildViewAllOption(
      query,
      exploreUrl,
      labels.viewAll,
      `${idPrefix}-opt-${optionCounter}`,
    );
    collectedOptions.push(viewAllEl);
    fragment.appendChild(viewAllEl);

    listbox.replaceChildren(fragment);
    optionEls = collectedOptions;
    activeIndex = -1;
    listbox.hidden = false;
    input.setAttribute("aria-expanded", "true");
    input.removeAttribute("aria-activedescendant");

    optionEls.forEach((el, idx) => {
      el.addEventListener("mouseenter", () => {
        setActiveIndex(idx);
      });
    });
  }

  async function fetchSuggestions(query) {
    if (activeController) {
      activeController.abort();
    }
    const controller = new AbortController();
    activeController = controller;

    listbox.hidden = true;
    listbox.replaceChildren();
    optionEls = [];
    activeIndex = -1;
    input.removeAttribute("aria-activedescendant");
    input.setAttribute("aria-expanded", "true");
    setStatusMessage(labels.loading);

    try {
      const url = `${suggestEndpoint}?q=${encodeURIComponent(query)}`;
      const response = await fetch(url, {
        headers: { Accept: "application/json" },
        credentials: "same-origin",
        signal: controller.signal,
      });
      if (controller.signal.aborted || activeController !== controller) {
        return;
      }
      if (!response.ok) {
        throw new Error(`HTTP ${response.status}`);
      }
      const body = await response.json();
      if (controller.signal.aborted || activeController !== controller) {
        return;
      }
      renderSuggestions(query, body?.data || { products: [], workshops: [] });
    } catch (error) {
      if (
        controller.signal.aborted ||
        activeController !== controller ||
        (error instanceof DOMException && error.name === "AbortError")
      ) {
        return;
      }
      listbox.hidden = true;
      listbox.replaceChildren();
      optionEls = [];
      activeIndex = -1;
      setStatusMessage(labels.error);
    } finally {
      if (activeController === controller) {
        activeController = null;
      }
    }
  }

  function navigateActiveOrExplore() {
    if (activeIndex >= 0 && activeIndex < optionEls.length) {
      const href = optionEls[activeIndex].getAttribute("href");
      if (isSafeRelativeUrl(href)) {
        window.location.assign(href);
        return;
      }
    }
    const cleaned = input.value.trim();
    if (!cleaned) {
      return;
    }
    window.location.assign(`${exploreUrl}?q=${encodeURIComponent(cleaned)}`);
  }

  function refreshFromCurrentInput() {
    syncClearButton();
    const cleaned = input.value.trim();
    if (cleaned.length >= 1 && cleaned.length <= MAX_QUERY_LENGTH) {
      void fetchSuggestions(cleaned);
    }
  }

  listbox.addEventListener("mouseleave", () => {
    setActiveIndex(-1);
  });

  input.addEventListener("input", () => {
    syncClearButton();
    setActiveIndex(-1);
    const cleaned = input.value.trim();
    cancelPending();
    if (cleaned.length < 1 || cleaned.length > MAX_QUERY_LENGTH) {
      closeListbox();
      return;
    }
    debounceTimer = window.setTimeout(() => {
      debounceTimer = null;
      void fetchSuggestions(cleaned);
    }, DEBOUNCE_MS);
  });

  input.addEventListener("keydown", (event) => {
    if (event.isComposing) {
      return;
    }

    if (event.key === "ArrowDown") {
      if (optionEls.length === 0) {
        return;
      }
      event.preventDefault();
      const next = activeIndex + 1 >= optionEls.length ? 0 : activeIndex + 1;
      setActiveIndex(next);
      return;
    }

    if (event.key === "ArrowUp") {
      if (optionEls.length === 0) {
        return;
      }
      event.preventDefault();
      const prev = activeIndex <= 0 ? optionEls.length - 1 : activeIndex - 1;
      setActiveIndex(prev);
      return;
    }

    if (event.key === "Escape") {
      if (isDropdownVisible()) {
        event.preventDefault();
        event.stopPropagation();
        closeListbox();
      }
      return;
    }

    if (event.key === "Enter") {
      event.preventDefault();
      navigateActiveOrExplore();
    }
  });

  form.addEventListener("submit", (event) => {
    event.preventDefault();
    navigateActiveOrExplore();
  });

  if (clearBtn instanceof HTMLButtonElement) {
    clearBtn.addEventListener("click", () => {
      input.value = "";
      syncClearButton();
      closeListbox();
      input.focus();
    });
  }

  document.addEventListener("click", (event) => {
    const target = event.target instanceof Node ? event.target : null;
    if (target && !container.contains(target) && isDropdownVisible()) {
      closeListbox();
    }
  });

  return {
    input,
    closeListbox,
    refreshFromCurrentInput,
  };
}

function isEditableElement(target) {
  if (!(target instanceof HTMLElement)) {
    return false;
  }
  const tag = target.tagName;
  return (
    tag === "INPUT" ||
    tag === "TEXTAREA" ||
    tag === "SELECT" ||
    target.isContentEditable
  );
}

function getFocusableElements(container) {
  const selector =
    'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';
  return Array.from(container.querySelectorAll(selector)).filter(
    (el) => el instanceof HTMLElement && !el.hidden && el.offsetParent !== null,
  );
}

function initHeaderSearchModal() {
  const modal = document.querySelector("[data-search-modal]");
  const mobileDrawer = document.getElementById("mobile-nav");
  const openers = document.querySelectorAll("[data-search-modal-open]");
  const closers = document.querySelectorAll("[data-search-modal-close]");

  /** @type {ReturnType<typeof initSearchAutocomplete>} */
  let modalController = null;
  /** @type {ReturnType<typeof initSearchAutocomplete>} */
  let mobileController = null;

  document.querySelectorAll("[data-search-autocomplete]").forEach((root) => {
    const ctrl = initSearchAutocomplete(root);
    if (modal instanceof HTMLElement && modal.contains(root)) {
      modalController = ctrl;
    } else if (mobileDrawer instanceof HTMLElement && mobileDrawer.contains(root)) {
      mobileController = ctrl;
    }
  });

  if (!(modal instanceof HTMLElement)) {
    return;
  }

  /** @type {HTMLElement | null} */
  let lastTrigger = null;
  let suppressNextSlash = false;

  if (modalController) {
    modalController.input.addEventListener("beforeinput", (event) => {
      if (suppressNextSlash && event.data === "/") {
        event.preventDefault();
        suppressNextSlash = false;
      }
    });
  }

  document.addEventListener("keyup", (event) => {
    if (event.key === "/") {
      suppressNextSlash = false;
    }
  });

  function setModalOpen(open, { restoreFocus = false } = {}) {
    modal.hidden = !open;
    openers.forEach((btn) => {
      btn.setAttribute("aria-expanded", String(open));
    });
    if (open) {
      if (modalController) {
        modalController.input.focus();
        modalController.input.select();
        modalController.refreshFromCurrentInput();
      }
    } else {
      suppressNextSlash = false;
      modalController?.closeListbox();
      if (restoreFocus && lastTrigger instanceof HTMLElement && lastTrigger.offsetParent !== null) {
        lastTrigger.focus();
      }
    }
  }

  openers.forEach((btn) => {
    btn.addEventListener("click", () => {
      lastTrigger = btn instanceof HTMLElement ? btn : null;
      setModalOpen(true);
    });
  });

  closers.forEach((btn) => {
    btn.addEventListener("click", () => {
      setModalOpen(false, { restoreFocus: true });
    });
  });

  document.addEventListener("keydown", (event) => {
    if (!modal.hidden && event.key === "Tab") {
      const focusable = getFocusableElements(modal);
      if (focusable.length === 0) {
        return;
      }
      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
      return;
    }

    if (event.key === "Escape" && !modal.hidden) {
      event.preventDefault();
      setModalOpen(false, { restoreFocus: true });
      return;
    }

    if (
      event.key === "/" &&
      !event.ctrlKey &&
      !event.metaKey &&
      !event.altKey &&
      modal.hidden &&
      !isEditableElement(event.target)
    ) {
      event.preventDefault();
      if (mobileDrawer instanceof HTMLElement && !mobileDrawer.hidden && mobileController) {
        window.requestAnimationFrame(() => {
          mobileController?.input.focus();
        });
        return;
      }
      const visibleOpener = Array.from(openers).find(
        (el) => el instanceof HTMLElement && el.offsetParent !== null,
      );
      lastTrigger =
        document.activeElement instanceof HTMLElement &&
        document.activeElement !== document.body &&
        document.activeElement.offsetParent !== null
          ? document.activeElement
          : visibleOpener instanceof HTMLElement
            ? visibleOpener
            : null;
      suppressNextSlash = true;
      window.setTimeout(() => {
        suppressNextSlash = false;
      }, 150);
      setModalOpen(true);
    }
  });
}

initHeaderSearchModal();
