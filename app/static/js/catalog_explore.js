/**
 * AJAX filter, sort, pagination, skeleton loader, and History API sync for /kham-pha.
 * Renders all dynamic cards using XSS-safe DOM node creation and textContent only.
 */

const DEBOUNCE_MS = 250;
const SKELETON_COUNT = 8;

const VERIFIED_CHECK_PATH =
  "M16.704 5.29a1 1 0 0 1 .006 1.414l-7.25 7.3a1 1 0 0 1-1.42-.003L3.29 9.21a1 1 0 1 1 1.42-1.408l4.042 4.075 6.538-6.582a1 1 0 0 1 1.414-.005Z";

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

function buildSkeletonCard() {
  const card = document.createElement("div");
  card.className = "surface-card flex flex-col overflow-hidden animate-pulse";
  card.setAttribute("data-explore-skeleton", "");
  card.setAttribute("aria-hidden", "true");

  const imgBox = document.createElement("div");
  imgBox.className = "aspect-[4/3] w-full bg-cream-deep";

  const body = document.createElement("div");
  body.className = "flex flex-1 flex-col gap-3 p-4 sm:p-5";

  const titleBar = document.createElement("div");
  titleBar.className = "h-4 w-3/4 rounded bg-cream-deep";

  const subBar = document.createElement("div");
  subBar.className = "h-3 w-1/2 rounded bg-cream-deep";

  const priceBar = document.createElement("div");
  priceBar.className = "mt-auto h-5 w-1/3 rounded bg-cream-deep";

  body.append(titleBar, subBar, priceBar);
  card.append(imgBox, body);
  return card;
}

function buildProductCard(product, labels) {
  const article = document.createElement("article");
  article.className = "group surface-card-interactive flex flex-col overflow-hidden";

  const mediaLink = document.createElement("a");
  mediaLink.href = product.url || `/san-pham/${encodeURIComponent(product.slug || "")}`;
  mediaLink.className = "relative block aspect-[4/3] w-full overflow-hidden bg-cream-deep";

  if (product.cover_image && product.cover_image.medium_url) {
    const img = document.createElement("img");
    img.src = product.cover_image.medium_url;
    img.srcset = `${product.cover_image.thumb_url} 400w, ${product.cover_image.medium_url} 960w, ${product.cover_image.large_url} 1600w`;
    img.sizes =
      "(max-width: 640px) 100vw, (max-width: 1024px) 50vw, (max-width: 1280px) 33vw, 25vw";
    img.alt = product.name || "";
    img.loading = "lazy";
    img.decoding = "async";
    img.className =
      "h-full w-full object-cover transition-transform duration-500 group-hover:scale-105";
    mediaLink.appendChild(img);
  } else {
    const placeholder = document.createElement("div");
    placeholder.className =
      "flex h-full w-full flex-col items-center justify-center gap-1.5 px-4 text-center text-ink-muted";
    const phTitle = document.createElement("span");
    phTitle.className = "font-display text-base font-semibold text-cobalt";
    phTitle.textContent = product.name || "";
    const phSub = document.createElement("span");
    phSub.className = "text-[11px] font-semibold uppercase tracking-[0.18em] text-terracotta";
    phSub.textContent = labels.noCover;
    placeholder.append(phTitle, phSub);
    mediaLink.appendChild(placeholder);
  }

  const badgeWrap = document.createElement("div");
  badgeWrap.className =
    "pointer-events-none absolute left-2.5 top-2.5 flex flex-wrap items-center gap-1.5";

  if (product.category_name) {
    const catBadge = document.createElement("span");
    catBadge.className =
      "rounded-full border border-clay-border/80 bg-surface/90 px-2.5 py-0.5 text-[11px] font-semibold text-ink shadow-xs backdrop-blur-xs";
    catBadge.textContent = product.category_name;
    badgeWrap.appendChild(catBadge);
  }
  if (product.glaze_label) {
    const glazeBadge = document.createElement("span");
    glazeBadge.className =
      "rounded-full bg-cobalt-soft/95 px-2.5 py-0.5 text-[11px] font-semibold text-cobalt shadow-xs backdrop-blur-xs";
    glazeBadge.textContent = product.glaze_label;
    badgeWrap.appendChild(glazeBadge);
  }
  mediaLink.appendChild(badgeWrap);

  const body = document.createElement("div");
  body.className = "flex flex-1 flex-col p-4 sm:p-5";

  const heading = document.createElement("h2");
  heading.className =
    "font-display text-base font-bold leading-snug text-ink transition-colors group-hover:text-cobalt";
  const titleLink = document.createElement("a");
  titleLink.href = mediaLink.href;
  titleLink.className = "hover:underline";
  titleLink.textContent = product.name || "";
  heading.appendChild(titleLink);

  const workshopRow = document.createElement("div");
  workshopRow.className = "mt-2 flex flex-wrap items-center gap-1.5 text-xs text-ink-muted";

  const workshopLink = document.createElement("a");
  workshopLink.href = `/xuong/${encodeURIComponent(product.workshop_slug || "")}`;
  workshopLink.className = "font-medium text-ink-muted transition-colors hover:text-cobalt hover:underline";
  workshopLink.textContent = product.workshop_name || "";

  const verifiedBadge = document.createElement("span");
  verifiedBadge.className =
    "inline-flex shrink-0 items-center gap-1 rounded-full bg-cobalt-soft px-2 py-0.5 text-[11px] font-semibold text-cobalt";
  verifiedBadge.title = labels.verified;
  const verifiedText = document.createElement("span");
  verifiedText.textContent = labels.verified;
  verifiedBadge.append(createVerifiedIcon(), verifiedText);

  workshopRow.append(workshopLink, verifiedBadge);

  const topContent = document.createElement("div");
  topContent.className = "pb-4 max-lg:pb-[16px]";
  topContent.append(heading, workshopRow);

  const priceWrap = document.createElement("div");
  priceWrap.className = "mt-auto border-t border-clay-border/70 pt-3.5";
  const priceEl = document.createElement("p");
  priceEl.className = "mt-1 font-display text-base font-bold text-cobalt";
  priceEl.textContent = product.price_formatted || "";
  priceWrap.appendChild(priceEl);

  body.append(topContent, priceWrap);
  article.append(mediaLink, body);
  return article;
}

function initExploreCatalog(root) {
  if (!(root instanceof HTMLElement)) {
    return;
  }

  const form = root.querySelector("[data-explore-form]");
  const gridEl = root.querySelector("[data-explore-grid]");
  const emptyEl = root.querySelector("[data-explore-empty]");
  const emptyBodyEl = root.querySelector("[data-explore-empty-body]");
  const alertEl = root.querySelector("[data-explore-alert]");
  const countEl = root.querySelector("[data-explore-count]");
  const pageStatusEl = root.querySelector("[data-explore-page-status]");
  const paginationEl = root.querySelector("[data-explore-pagination]");

  if (
    !(form instanceof HTMLFormElement) ||
    !(gridEl instanceof HTMLElement) ||
    !(emptyEl instanceof HTMLElement) ||
    !(paginationEl instanceof HTMLElement)
  ) {
    return;
  }

  const qInput = form.querySelector('input[name="q"]');
  const workshopSelect = form.querySelector('select[name="workshop"]');
  const categorySelect = form.querySelector('select[name="category"]');
  const glazeSelect = form.querySelector('select[name="glaze"]');
  const sortSelect = form.querySelector('select[name="sort"]');
  const topResetBtn = form.querySelector("[data-explore-reset]");
  const emptyActionsEl = root.querySelector("[data-explore-empty-actions]");

  const apiEndpoint = root.dataset.apiEndpoint || "/api/products";
  const pageSize = Number(root.dataset.pageSize || "12") || 12;

  const labels = {
    resultsCountTpl: root.dataset.labelResultsCount || "__TOTAL__",
    pageStatusTpl: root.dataset.labelPageStatus || "__PAGE__ / __TOTAL_PAGES__",
    verified: root.dataset.labelVerified || "Verified Workshop",
    noCover: root.dataset.labelNoCover || "Bát Tràng Ceramic",
    prev: root.dataset.labelPrev || "Previous",
    next: root.dataset.labelNext || "Next",
    emptyFiltered: root.dataset.labelEmptyFiltered || "",
    emptyDefault: root.dataset.labelEmptyDefault || "",
    loadError: root.dataset.labelLoadError || "Unable to load products.",
    loading: root.dataset.labelLoading || "Loading...",
  };

  /** @type {AbortController | null} */
  let activeController = null;
  /** @type {number | null} */
  let debounceTimer = null;

  function readStateFromForm(page = 1) {
    return {
      q: qInput instanceof HTMLInputElement ? qInput.value.trim() : "",
      workshop: workshopSelect instanceof HTMLSelectElement ? workshopSelect.value.trim() : "",
      category: categorySelect instanceof HTMLSelectElement ? categorySelect.value.trim() : "",
      glaze: glazeSelect instanceof HTMLSelectElement ? glazeSelect.value.trim() : "",
      sort: sortSelect instanceof HTMLSelectElement ? sortSelect.value.trim() || "newest" : "newest",
      page: Math.max(1, page),
    };
  }

  function readStateFromUrl() {
    const params = new URLSearchParams(window.location.search);
    const parsedPage = Number(params.get("page") || "1");
    return {
      q: (params.get("q") || "").trim(),
      workshop: (params.get("workshop") || "").trim(),
      category: (params.get("category") || "").trim(),
      glaze: (params.get("glaze") || "").trim(),
      sort: (params.get("sort") || "newest").trim() || "newest",
      page: Number.isFinite(parsedPage) && parsedPage >= 1 ? Math.floor(parsedPage) : 1,
    };
  }

  function syncFormFromState(state) {
    if (qInput instanceof HTMLInputElement) qInput.value = state.q;
    if (workshopSelect instanceof HTMLSelectElement) workshopSelect.value = state.workshop;
    if (categorySelect instanceof HTMLSelectElement) categorySelect.value = state.category;
    if (glazeSelect instanceof HTMLSelectElement) glazeSelect.value = state.glaze;
    if (sortSelect instanceof HTMLSelectElement) sortSelect.value = state.sort || "newest";
    updateResetVisibility(state);
  }

  function hasActiveFilters(state) {
    return Boolean(
      state.q ||
        state.workshop ||
        state.category ||
        state.glaze ||
        (state.sort && state.sort !== "newest"),
    );
  }

  function cancelDebounce() {
    if (debounceTimer !== null) {
      window.clearTimeout(debounceTimer);
      debounceTimer = null;
    }
  }

  function updateResetVisibility(state) {
    const active = hasActiveFilters(state);
    if (topResetBtn instanceof HTMLElement) {
      topResetBtn.hidden = !active;
    }
    if (emptyActionsEl instanceof HTMLElement) {
      emptyActionsEl.hidden = !active;
    }
  }

  function buildUrlSearchParams(state, { includePageSize = false } = {}) {
    const params = new URLSearchParams();
    if (state.q) params.set("q", state.q);
    if (state.workshop) params.set("workshop", state.workshop);
    if (state.category) params.set("category", state.category);
    if (state.glaze) params.set("glaze", state.glaze);
    if (state.sort && state.sort !== "newest") params.set("sort", state.sort);
    if (state.page > 1) params.set("page", String(state.page));
    if (includePageSize) params.set("page_size", String(pageSize));
    return params;
  }

  function buildBrowserUrl(state) {
    const query = buildUrlSearchParams(state).toString();
    return query ? `${window.location.pathname}?${query}` : window.location.pathname;
  }

  function setAlert(message) {
    if (!(alertEl instanceof HTMLElement)) {
      return;
    }
    alertEl.textContent = message || "";
    alertEl.hidden = !message;
  }

  function renderSkeletons() {
    setAlert("");
    emptyEl.hidden = true;
    paginationEl.hidden = true;
    if (pageStatusEl instanceof HTMLElement) {
      pageStatusEl.hidden = true;
    }
    gridEl.hidden = false;
    gridEl.setAttribute("aria-busy", "true");
    gridEl.setAttribute("aria-label", labels.loading);
    const fragment = document.createDocumentFragment();
    for (let i = 0; i < SKELETON_COUNT; i += 1) {
      fragment.appendChild(buildSkeletonCard());
    }
    gridEl.replaceChildren(fragment);
  }

  function renderPagination(state, meta) {
    const totalPages = Number(meta.total_pages || 1);
    const currentPage = Number(meta.page || 1);

    if (pageStatusEl instanceof HTMLElement) {
      pageStatusEl.textContent = labels.pageStatusTpl
        .replace("__PAGE__", String(currentPage))
        .replace("__TOTAL_PAGES__", String(totalPages));
      pageStatusEl.hidden = totalPages <= 1;
    }

    if (totalPages <= 1) {
      paginationEl.hidden = true;
      paginationEl.replaceChildren();
      return;
    }

    const fragment = document.createDocumentFragment();
    if (currentPage > 1) {
      const prevState = { ...state, page: currentPage - 1 };
      const prevLink = document.createElement("a");
      prevLink.href = buildBrowserUrl(prevState);
      prevLink.setAttribute("data-explore-page", String(currentPage - 1));
      prevLink.className = "btn-secondary";
      prevLink.textContent = labels.prev;
      fragment.appendChild(prevLink);
    }

    const statusSpan = document.createElement("span");
    statusSpan.setAttribute("data-explore-pagination-label", "");
    statusSpan.className = "px-3 text-sm font-medium text-ink-muted";
    statusSpan.textContent = labels.pageStatusTpl
      .replace("__PAGE__", String(currentPage))
      .replace("__TOTAL_PAGES__", String(totalPages));
    fragment.appendChild(statusSpan);

    if (currentPage < totalPages) {
      const nextState = { ...state, page: currentPage + 1 };
      const nextLink = document.createElement("a");
      nextLink.href = buildBrowserUrl(nextState);
      nextLink.setAttribute("data-explore-page", String(currentPage + 1));
      nextLink.className = "btn-secondary";
      nextLink.textContent = labels.next;
      fragment.appendChild(nextLink);
    }

    paginationEl.replaceChildren(fragment);
    paginationEl.hidden = false;
  }

  function renderResults(state, items, meta) {
    gridEl.removeAttribute("aria-busy");
    gridEl.removeAttribute("aria-label");

    const total = Number(meta.total || 0);
    if (countEl instanceof HTMLElement) {
      countEl.textContent = labels.resultsCountTpl.replace("__TOTAL__", String(total));
    }

    if (!Array.isArray(items) || items.length === 0) {
      gridEl.replaceChildren();
      gridEl.hidden = true;
      if (emptyBodyEl instanceof HTMLElement) {
        emptyBodyEl.textContent = hasActiveFilters(state)
          ? labels.emptyFiltered
          : labels.emptyDefault;
      }
      emptyEl.hidden = false;
      renderPagination(state, meta);
      return;
    }

    emptyEl.hidden = true;
    const fragment = document.createDocumentFragment();
    for (const item of items) {
      fragment.appendChild(buildProductCard(item, labels));
    }
    gridEl.replaceChildren(fragment);
    gridEl.hidden = false;
    renderPagination(state, meta);
  }

  async function fetchProducts(state, { pushHistory = true, scrollTop = false } = {}) {
    cancelDebounce();
    if (activeController) {
      activeController.abort();
    }
    activeController = new AbortController();
    updateResetVisibility(state);

    if (pushHistory) {
      const nextUrl = buildBrowserUrl(state);
      if (nextUrl !== `${window.location.pathname}${window.location.search}`) {
        window.history.pushState(state, "", nextUrl);
      }
    }

    renderSkeletons();

    const apiParams = buildUrlSearchParams(state, { includePageSize: true });
    if (state.sort) {
      apiParams.set("sort", state.sort);
    }
    apiParams.set("page", String(state.page));

    try {
      const response = await fetch(`${apiEndpoint}?${apiParams.toString()}`, {
        headers: { Accept: "application/json" },
        credentials: "same-origin",
        signal: activeController.signal,
      });
      if (!response.ok) {
        throw new Error(`HTTP ${response.status}`);
      }
      const payload = await response.json();
      const items = Array.isArray(payload.data) ? payload.data : [];
      const meta = payload.meta || {
        page: state.page,
        page_size: pageSize,
        total: items.length,
        total_pages: 1,
      };
      renderResults(state, items, meta);
      if (scrollTop) {
        countEl?.scrollIntoView({ behavior: "smooth", block: "nearest" });
      }
    } catch (error) {
      if (error instanceof DOMException && error.name === "AbortError") {
        return;
      }
      gridEl.removeAttribute("aria-busy");
      gridEl.replaceChildren();
      gridEl.hidden = true;
      paginationEl.hidden = true;
      if (pageStatusEl instanceof HTMLElement) {
        pageStatusEl.hidden = true;
      }
      setAlert(labels.loadError);
    }
  }

  function resetAllFilters() {
    cancelDebounce();
    const cleanState = { q: "", workshop: "", category: "", glaze: "", sort: "newest", page: 1 };
    syncFormFromState(cleanState);
    void fetchProducts(cleanState, { pushHistory: true });
  }

  form.addEventListener("submit", (event) => {
    event.preventDefault();
    cancelDebounce();
    void fetchProducts(readStateFromForm(1), { pushHistory: true });
  });

  [workshopSelect, categorySelect, glazeSelect, sortSelect].forEach((sel) => {
    if (sel instanceof HTMLSelectElement) {
      sel.addEventListener("change", () => {
        void fetchProducts(readStateFromForm(1), { pushHistory: true });
      });
    }
  });

  if (qInput instanceof HTMLInputElement) {
    qInput.addEventListener("input", () => {
      if (debounceTimer !== null) {
        window.clearTimeout(debounceTimer);
      }
      debounceTimer = window.setTimeout(() => {
        debounceTimer = null;
        void fetchProducts(readStateFromForm(1), { pushHistory: true });
      }, DEBOUNCE_MS);
    });
  }

  root.addEventListener("click", (event) => {
    const target = event.target;
    if (!(target instanceof Element)) {
      return;
    }

    const resetTrigger = target.closest("[data-explore-reset]");
    if (resetTrigger) {
      event.preventDefault();
      resetAllFilters();
      return;
    }

    const pageLink = target.closest("[data-explore-page]");
    if (pageLink instanceof HTMLElement) {
      event.preventDefault();
      const targetPage = Number(pageLink.dataset.explorePage || "1");
      if (Number.isFinite(targetPage) && targetPage >= 1) {
        void fetchProducts(readStateFromForm(targetPage), { pushHistory: true, scrollTop: true });
      }
    }
  });

  window.addEventListener("popstate", () => {
    const urlState = readStateFromUrl();
    syncFormFromState(urlState);
    void fetchProducts(urlState, { pushHistory: false });
  });
}

document.querySelectorAll("[data-explore-root]").forEach((el) => {
  initExploreCatalog(el);
});
