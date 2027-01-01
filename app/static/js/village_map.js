/**
 * Interactive Bát Tràng Village Map powered by self-hosted Leaflet.
 * Renders real OSM GeoJSON boundaries (commune + historic core), bilingual cultural landmarks,
 * custom cobalt ceramic-vase workshop pins, XSS-safe DOM popups, live 2-way AJAX filtering
 * (debounced search + switches + reset + History URL sync), and Light/Dark theme sync.
 */

const DEBOUNCE_MS = 250;

const PIN_SVG_MARKUP = `
<svg viewBox="0 0 40 50" width="40" height="50" fill="none" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
  <path d="M20 48C20 48 36 33.4 36 19.8C36 10.5 28.8 3 20 3C11.2 3 4 10.5 4 19.8C4 33.4 20 48 20 48Z" fill="var(--color-cobalt-action)" stroke="var(--color-surface)" stroke-width="2.4"/>
  <path d="M16 11.5h8l-.8 2.8c2.2 1.5 3.5 3.7 3.5 6.3 0 3.3-1.9 5.9-3.4 7.4h-6.6c-1.5-1.5-3.4-4.1-3.4-7.4 0-2.6 1.3-4.8 3.5-6.3L16 11.5Z" fill="var(--color-on-cobalt)"/>
  <path d="M14.2 19.8c1.9 1 3.8 1 5.8 0 2-1 3.9-1 5.8 0" stroke="var(--color-cobalt-action)" stroke-width="1.4" stroke-linecap="round"/>
</svg>
`.trim();

const PLACEHOLDER_VASE_SVG = `
<svg viewBox="0 0 32 32" class="h-7 w-7" fill="none" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
  <path d="M12 5h8l-1 3.5c2.8 2 4.5 5 4.5 8.5 0 4.5-2.6 8-4.5 10H13c-1.9-2-4.5-5.5-4.5-10 0-3.5 1.7-6.5 4.5-8.5L12 5Z" fill="currentColor" fill-opacity="0.14" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round"/>
  <path d="M9.5 15.5c2.2 1.2 4.3 1.2 6.5 0 2.2-1.2 4.3-1.2 6.5 0" class="text-cobalt" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"/>
</svg>
`.trim();

const CLOCK_SVG = `
<svg class="h-3.5 w-3.5 shrink-0 text-cobalt/75" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
  <circle cx="12" cy="12" r="9" />
  <path d="M12 7v5l3 2" />
</svg>
`.trim();

function createWorkshopIcon(isSelected) {
  return window.L.divIcon({
    className: isSelected ? "vcraft-map-pin vcraft-map-pin-active" : "vcraft-map-pin",
    html: PIN_SVG_MARKUP,
    iconSize: [40, 50],
    iconAnchor: [20, 48],
    popupAnchor: [0, -44],
  });
}

function createLandmarkIcon(label) {
  const wrapper = document.createElement("span");
  wrapper.className = "vcraft-landmark-pill";
  const dot = document.createElement("span");
  dot.className = "vcraft-landmark-dot";
  dot.setAttribute("aria-hidden", "true");
  const text = document.createElement("span");
  text.textContent = label;
  wrapper.append(dot, text);

  return window.L.divIcon({
    className: "vcraft-landmark-marker",
    html: wrapper.outerHTML,
    iconSize: null,
    iconAnchor: [0, 12],
  });
}

function buildPopupNode(workshop, labels) {
  const root = document.createElement("div");
  root.className = "vcraft-popup-card";

  if (workshop.thumb_url) {
    const thumbWrap = document.createElement("div");
    thumbWrap.className = "vcraft-popup-thumb";
    const img = document.createElement("img");
    img.src = workshop.thumb_url;
    img.alt = workshop.name || "";
    img.loading = "lazy";
    thumbWrap.appendChild(img);
    root.appendChild(thumbWrap);
  }

  const body = document.createElement("div");
  body.className = "vcraft-popup-body";

  const title = document.createElement("p");
  title.className = "vcraft-popup-title";
  title.textContent = workshop.name || "";
  body.appendChild(title);

  const status = document.createElement("p");
  status.className = workshop.is_open_now
    ? "vcraft-popup-status vcraft-popup-status-open"
    : "vcraft-popup-status vcraft-popup-status-closed";
  const dot = document.createElement("span");
  dot.className = "vcraft-popup-status-dot";
  dot.setAttribute("aria-hidden", "true");
  const statusText = document.createElement("span");
  statusText.textContent = workshop.is_open_now ? labels.open : labels.closed;
  status.append(dot, statusText);
  body.appendChild(status);

  if (workshop.has_experience) {
    const exp = document.createElement("p");
    exp.className = "vcraft-popup-meta";
    exp.textContent = workshop.experience_desc || labels.experience;
    body.appendChild(exp);
  } else if (workshop.opening_hours) {
    const hours = document.createElement("p");
    hours.className = "vcraft-popup-meta";
    hours.textContent = workshop.opening_hours;
    body.appendChild(hours);
  }

  const cta = document.createElement("a");
  cta.className = "vcraft-popup-cta";
  cta.href = workshop.profile_url || `/xuong/${encodeURIComponent(workshop.slug || "")}`;
  cta.textContent = `${labels.viewWorkshop} →`;
  body.appendChild(cta);
  if (workshop.has_experience && labels.book) {
    const book = document.createElement("a");
    book.className = "vcraft-popup-cta";
    book.href = `/xuong/${encodeURIComponent(workshop.slug)}#dat-lich-trai-nghiem`;
    book.textContent = `${labels.book} →`;
    body.appendChild(book);
  }

  root.appendChild(body);
  return root;
}

function buildWorkshopCardNode(workshop, labels, isSelected, onSelect) {
  const button = document.createElement("button");
  button.type = "button";
  button.setAttribute("data-map-card", workshop.slug);
  if (isSelected) {
    button.setAttribute("aria-current", "true");
  }
  button.className =
    "group surface-card flex w-full cursor-pointer items-center gap-3.5 p-3 text-left transition-all hover:border-cobalt/50 hover:bg-surface focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-cobalt" +
    (isSelected ? " border-cobalt ring-2 ring-cobalt/20" : "");

  const thumbBox = document.createElement("div");
  thumbBox.className =
    "h-20 w-20 shrink-0 overflow-hidden rounded-lg border border-clay-border/80 bg-cream-deep";

  if (workshop.thumb_url) {
    const img = document.createElement("img");
    img.src = workshop.thumb_url;
    img.alt = workshop.name || "";
    img.loading = "lazy";
    img.className =
      "h-full w-full object-cover transition-transform duration-300 group-hover:scale-105";
    thumbBox.appendChild(img);
  } else {
    const ph = document.createElement("div");
    ph.className = "flex h-full w-full items-center justify-center text-terracotta/75";
    ph.setAttribute("aria-hidden", "true");
    ph.innerHTML = PLACEHOLDER_VASE_SVG;
    thumbBox.appendChild(ph);
  }

  const content = document.createElement("div");
  content.className = "min-w-0 flex-1 space-y-1";

  const titleRow = document.createElement("div");
  titleRow.className = "flex items-center justify-between gap-2";
  const titleText = document.createElement("span");
  titleText.className =
    "truncate font-display text-base font-bold text-ink transition-colors group-hover:text-cobalt";
  titleText.textContent = workshop.name || "";
  const chevron = document.createElement("span");
  chevron.className = "shrink-0 text-xs font-semibold text-cobalt";
  chevron.setAttribute("aria-hidden", "true");
  chevron.textContent = "›";
  titleRow.append(titleText, chevron);
  content.appendChild(titleRow);

  const badgeRow = document.createElement("div");
  badgeRow.className = "flex flex-wrap items-center gap-1.5 text-[11px] font-semibold";
  const badge = document.createElement("span");
  badge.className = workshop.is_open_now
    ? "inline-flex items-center gap-1 rounded-full bg-sage-soft px-2 py-0.5 text-sage"
    : "inline-flex items-center gap-1 rounded-full bg-cream-deep px-2 py-0.5 text-ink-muted";
  const badgeDot = document.createElement("span");
  badgeDot.className = workshop.is_open_now
    ? "h-1.5 w-1.5 rounded-full bg-sage"
    : "h-1.5 w-1.5 rounded-full bg-ink-muted/60";
  badgeDot.setAttribute("aria-hidden", "true");
  const badgeText = document.createElement("span");
  badgeText.textContent = workshop.is_open_now ? labels.open : labels.closed;
  badge.append(badgeDot, badgeText);
  badgeRow.appendChild(badge);
  content.appendChild(badgeRow);

  const hoursRow = document.createElement("p");
  hoursRow.className = "flex items-center gap-1.5 truncate text-xs text-ink-muted";
  const clockWrap = document.createElement("span");
  clockWrap.className = "inline-flex shrink-0";
  clockWrap.innerHTML = CLOCK_SVG;
  const hoursText = document.createElement("span");
  hoursText.className = "truncate";
  hoursText.textContent = workshop.opening_hours || "";
  hoursRow.append(clockWrap, hoursText);
  content.appendChild(hoursRow);

  if (workshop.has_experience) {
    const expRow = document.createElement("p");
    expRow.className = "truncate text-xs font-medium text-terracotta";
    expRow.textContent = workshop.experience_desc || labels.experience;
    content.appendChild(expRow);
  }

  button.append(thumbBox, content);
  button.addEventListener("click", () => onSelect(workshop.slug));
  return button;
}

function buildEmptyStateNode(labels, hasActiveFilters, onReset) {
  const box = document.createElement("div");
  box.className = "surface-subtle border-dashed p-6 text-center";

  const heading = document.createElement("p");
  heading.className = "font-display text-base font-bold text-ink";
  heading.textContent = hasActiveFilters ? labels.emptyFilteredHeading : labels.emptyHeading;
  box.appendChild(heading);

  const body = document.createElement("p");
  body.className = "mt-1.5 text-xs leading-relaxed text-ink-muted";
  body.textContent = hasActiveFilters ? labels.emptyFilteredBody : labels.emptyBody;
  box.appendChild(body);

  if (hasActiveFilters) {
    const resetBtn = document.createElement("button");
    resetBtn.type = "button";
    resetBtn.setAttribute("data-map-reset", "");
    resetBtn.className = "btn-secondary mt-4 text-xs";
    resetBtn.textContent = labels.reset;
    resetBtn.addEventListener("click", onReset);
    box.appendChild(resetBtn);
  }

  return box;
}

function resolveBoundaryStyle() {
  const isDark = document.documentElement.classList.contains("dark");
  return {
    color: isDark ? "#7AB4E6" : "#1E4E79",
    weight: 2.0,
    dashArray: "7 6",
    fillColor: isDark ? "#296294" : "#1E4E79",
    fillOpacity: isDark ? 0.08 : 0.05,
  };
}

function resolveHistoricCoreStyle() {
  const isDark = document.documentElement.classList.contains("dark");
  return {
    color: isDark ? "#E29A67" : "#8B4513",
    weight: 2.4,
    fillColor: isDark ? "#E29A67" : "#8B4513",
    fillOpacity: isDark ? 0.14 : 0.1,
  };
}

function setCardHighlight(slug, { scroll = false } = {}) {
  document.querySelectorAll("[data-map-card]").forEach((card) => {
    const active = Boolean(slug) && card.getAttribute("data-map-card") === slug;
    card.classList.toggle("border-cobalt", active);
    card.classList.toggle("ring-2", active);
    card.classList.toggle("ring-cobalt/20", active);
    if (active) {
      card.setAttribute("aria-current", "true");
      if (scroll) {
        card.scrollIntoView({ behavior: "smooth", block: "nearest" });
      }
    } else {
      card.removeAttribute("aria-current");
    }
  });
}

async function initVillageMap() {
  const container = document.getElementById("village-map");
  if (!container || typeof window.L === "undefined") {
    return;
  }

  const alertEl = document.querySelector("[data-map-alert]");
  const listEl = document.querySelector("[data-map-workshop-list]");
  const filterForm = document.querySelector("[data-map-filter-form]");
  const searchInput = document.querySelector("[data-map-search]");
  const searchClearBtn = document.querySelector("[data-map-search-clear]");
  const openSwitch = document.querySelector('[data-map-switch="open_now"]');
  const expSwitch = document.querySelector('[data-map-switch="has_experience"]');
  const topResetBtn = filterForm ? filterForm.querySelector("[data-map-reset]") : null;
  const statTotalEl = document.querySelector("[data-map-stat-total]");
  const statOpenEl = document.querySelector("[data-map-stat-open]");

  const lang = container.dataset.lang === "en" ? "en" : "vi";
  const centerLat = Number(container.dataset.centerLat || "20.9772");
  const centerLng = Number(container.dataset.centerLng || "105.9145");
  const zoom = Number(container.dataset.zoom || "16");
  let selectedSlug = (container.dataset.focusWorkshop || "").trim();
  const mapApiUrl = container.dataset.mapApi || "/api/workshops/map";
  const geojsonUrl = container.dataset.geojsonUrl || "/static/data/battrang_boundary.geojson";

  const labels = {
    open: container.dataset.labelOpen || "Open",
    closed: container.dataset.labelClosed || "Closed",
    experience: container.dataset.labelExperience || "",
    viewWorkshop: container.dataset.labelViewWorkshop || "View workshop",
    book: container.dataset.labelBook,
    loadError: container.dataset.labelLoadError || "",
    statTotalTpl: container.dataset.labelStatTotal || "__COUNT__",
    statOpenTpl: container.dataset.labelStatOpen || "__COUNT__",
    emptyHeading: container.dataset.labelEmptyHeading || "",
    emptyBody: container.dataset.labelEmptyBody || "",
    emptyFilteredHeading: container.dataset.labelEmptyFilteredHeading || "",
    emptyFilteredBody: container.dataset.labelEmptyFilteredBody || "",
    reset: container.dataset.labelReset || "Clear filters",
  };

  const state = {
    q: searchInput instanceof HTMLInputElement ? searchInput.value.trim() : "",
    openNow: openSwitch ? openSwitch.getAttribute("aria-checked") === "true" : false,
    hasExperience: expSwitch ? expSwitch.getAttribute("aria-checked") === "true" : false,
  };

  const map = window.L.map(container, {
    center: [centerLat, centerLng],
    zoom,
    scrollWheelZoom: true,
    touchZoom: true,
    wheelDebounceTime: 40,
    wheelPxPerZoomLevel: 90,
  });

  window.L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 19,
    attribution: "&copy; OpenStreetMap contributors",
  }).addTo(map);

  const markerLayer = window.L.layerGroup().addTo(map);
  let boundaryLayer = null;
  let historicCoreLayer = null;

  try {
    const geoResp = await fetch(geojsonUrl);
    if (geoResp.ok) {
      const geoData = await geoResp.json();
      boundaryLayer = window.L.geoJSON(geoData, {
        filter: (feature) =>
          feature.geometry &&
          feature.geometry.type === "Polygon" &&
          feature.properties &&
          feature.properties.feature_kind === "boundary",
        style: () => resolveBoundaryStyle(),
      }).addTo(map);

      historicCoreLayer = window.L.geoJSON(geoData, {
        filter: (feature) =>
          feature.geometry &&
          feature.geometry.type === "Polygon" &&
          feature.properties &&
          feature.properties.feature_kind === "historic_core",
        style: () => resolveHistoricCoreStyle(),
      }).addTo(map);

      window.L.geoJSON(geoData, {
        filter: (feature) => feature.geometry && feature.geometry.type === "Point",
        pointToLayer: (feature, latlng) => {
          const props = feature.properties || {};
          const name = (lang === "en" ? props.name_en : props.name_vi) || props.name_vi || "";
          return window.L.marker(latlng, {
            icon: createLandmarkIcon(name),
            interactive: false,
            zIndexOffset: -100,
          });
        },
      }).addTo(map);
    }
  } catch {
    // Non-fatal: continue rendering workshop pins even if boundary GeoJSON fails.
  }

  const themeObserver = new MutationObserver(() => {
    if (boundaryLayer) {
      boundaryLayer.setStyle(resolveBoundaryStyle());
    }
    if (historicCoreLayer) {
      historicCoreLayer.setStyle(resolveHistoricCoreStyle());
    }
  });
  themeObserver.observe(document.documentElement, {
    attributes: true,
    attributeFilter: ["class"],
  });

  const viewButtons = Array.from(document.querySelectorAll("[data-map-view]"));
  const setActiveViewButton = (activeMode) => {
    viewButtons.forEach((btn) => {
      const isActive = btn.getAttribute("data-map-view") === activeMode;
      btn.setAttribute("aria-pressed", String(isActive));
      btn.classList.toggle("bg-cobalt-action", isActive);
      btn.classList.toggle("text-on-cobalt", isActive);
      btn.classList.toggle("text-ink-muted", !isActive);
      btn.classList.toggle("hover:bg-cream-deep", !isActive);
      btn.classList.toggle("hover:text-cobalt", !isActive);
    });
  };

  viewButtons.forEach((btn) => {
    btn.addEventListener("click", () => {
      const mode = btn.getAttribute("data-map-view");
      if (mode === "commune" && boundaryLayer) {
        const bounds = boundaryLayer.getBounds();
        if (bounds.isValid()) {
          setActiveViewButton("commune");
          map.fitBounds(bounds, { padding: [28, 28] });
        }
      } else if (mode === "village") {
        setActiveViewButton("village");
        if (historicCoreLayer && historicCoreLayer.getBounds().isValid()) {
          map.fitBounds(historicCoreLayer.getBounds(), { padding: [28, 28] });
        } else {
          map.flyTo([centerLat, centerLng], zoom, { duration: 0.5 });
        }
      }
    });
  });

  const markersBySlug = new Map();
  let activeController = null;
  let debounceTimer = null;

  function hasActiveFilters() {
    return Boolean(state.q || state.openNow || state.hasExperience);
  }

  function syncControlUI() {
    if (searchClearBtn) {
      searchClearBtn.hidden = !state.q;
    }
    if (openSwitch) {
      openSwitch.setAttribute("aria-checked", String(state.openNow));
      openSwitch.classList.toggle("vcraft-map-switch-sage", state.openNow);
    }
    if (expSwitch) {
      expSwitch.setAttribute("aria-checked", String(state.hasExperience));
      expSwitch.classList.toggle("vcraft-map-switch-terracotta", state.hasExperience);
    }
    if (topResetBtn) {
      topResetBtn.hidden = !hasActiveFilters();
    }
  }

  function syncUrlQuery() {
    const params = new URLSearchParams();
    if (state.q) {
      params.set("q", state.q);
    }
    if (state.openNow) {
      params.set("open_now", "true");
    }
    if (state.hasExperience) {
      params.set("has_experience", "true");
    }
    if (selectedSlug) {
      params.set("workshop", selectedSlug);
    }
    const query = params.toString();
    const nextUrl = query ? `${window.location.pathname}?${query}` : window.location.pathname;
    window.history.replaceState(null, "", nextUrl);
  }

  function focusWorkshop(slug, { animate = true, scrollCard = false, scrollMap = false } = {}) {
    if (!slug || !markersBySlug.has(slug)) {
      return;
    }
    selectedSlug = slug;
    const entry = markersBySlug.get(slug);
    setCardHighlight(slug, { scroll: scrollCard });
    markersBySlug.forEach((item, key) => {
      item.marker.setIcon(createWorkshopIcon(key === slug));
    });
    if (scrollMap && window.innerWidth < 1024) {
      container.scrollIntoView({ behavior: "smooth", block: "nearest" });
    }
    if (animate) {
      map.flyTo([entry.workshop.latitude, entry.workshop.longitude], 17, { duration: 0.45 });
    } else {
      map.setView([entry.workshop.latitude, entry.workshop.longitude], 17);
    }
    entry.marker.openPopup();
    syncUrlQuery();
  }

  function resetFilters() {
    state.q = "";
    state.openNow = false;
    state.hasExperience = false;
    if (searchInput instanceof HTMLInputElement) {
      searchInput.value = "";
    }
    syncControlUI();
    void loadWorkshops({ initial: false });
  }

  function renderWorkshops(workshops, { initial = false } = {}) {
    markerLayer.clearLayers();
    markersBySlug.clear();

    const openCount = workshops.filter((w) => w.is_open_now).length;
    if (statTotalEl) {
      statTotalEl.textContent = labels.statTotalTpl.replace("__COUNT__", String(workshops.length));
    }
    if (statOpenEl) {
      statOpenEl.textContent = labels.statOpenTpl.replace("__COUNT__", String(openCount));
    }

    if (selectedSlug && !workshops.some((w) => w.slug === selectedSlug)) {
      selectedSlug = "";
    }

    workshops.forEach((workshop) => {
      if (typeof workshop.latitude !== "number" || typeof workshop.longitude !== "number") {
        return;
      }
      const marker = window.L.marker([workshop.latitude, workshop.longitude], {
        icon: createWorkshopIcon(workshop.slug === selectedSlug),
        title: workshop.name || "",
      }).addTo(markerLayer);

      marker.bindPopup(buildPopupNode(workshop, labels), {
        maxWidth: 320,
        minWidth: 250,
        className: "vcraft-leaflet-popup",
      });

      marker.on("click", () => {
        selectedSlug = workshop.slug;
        setCardHighlight(workshop.slug, { scroll: true });
        markersBySlug.forEach((item, key) => {
          item.marker.setIcon(createWorkshopIcon(key === workshop.slug));
        });
        syncUrlQuery();
      });

      markersBySlug.set(workshop.slug, { marker, workshop });
    });

    if (listEl) {
      listEl.replaceChildren();
      if (workshops.length === 0) {
        listEl.appendChild(buildEmptyStateNode(labels, hasActiveFilters(), resetFilters));
      } else {
        const fragment = document.createDocumentFragment();
        workshops.forEach((workshop) => {
          fragment.appendChild(
            buildWorkshopCardNode(workshop, labels, workshop.slug === selectedSlug, (slug) => {
              focusWorkshop(slug, { animate: true, scrollCard: false, scrollMap: true });
            })
          );
        });
        listEl.appendChild(fragment);
      }
    }

    if (initial && selectedSlug && markersBySlug.has(selectedSlug)) {
      focusWorkshop(selectedSlug, { animate: false, scrollCard: true, scrollMap: false });
    }
  }

  async function loadWorkshops({ initial = false } = {}) {
    if (activeController) {
      activeController.abort();
    }
    activeController = new AbortController();

    const params = new URLSearchParams();
    if (state.q) {
      params.set("q", state.q);
    }
    if (state.openNow) {
      params.set("open_now", "true");
    }
    if (state.hasExperience) {
      params.set("has_experience", "true");
    }
    const query = params.toString();
    const requestUrl = query ? `${mapApiUrl}?${query}` : mapApiUrl;

    if (!initial) {
      syncUrlQuery();
    }

    try {
      if (alertEl) {
        alertEl.hidden = true;
      }
      const apiResp = await fetch(requestUrl, {
        headers: { Accept: "application/json" },
        signal: activeController.signal,
      });
      if (!apiResp.ok) {
        throw new Error(`HTTP ${apiResp.status}`);
      }
      const envelope = await apiResp.json();
      const workshops = (envelope && envelope.data && envelope.data.workshops) || [];
      renderWorkshops(workshops, { initial });
    } catch (error) {
      if (error && error.name === "AbortError") {
        return;
      }
      if (alertEl && labels.loadError) {
        alertEl.textContent = labels.loadError;
        alertEl.hidden = false;
      }
    }
  }

  if (filterForm) {
    filterForm.addEventListener("submit", (event) => {
      event.preventDefault();
      if (debounceTimer !== null) {
        window.clearTimeout(debounceTimer);
      }
      if (searchInput instanceof HTMLInputElement) {
        state.q = searchInput.value.trim();
      }
      syncControlUI();
      void loadWorkshops({ initial: false });
    });
  }

  if (searchInput instanceof HTMLInputElement) {
    searchInput.addEventListener("input", () => {
      state.q = searchInput.value.trim();
      syncControlUI();
      if (debounceTimer !== null) {
        window.clearTimeout(debounceTimer);
      }
      debounceTimer = window.setTimeout(() => {
        void loadWorkshops({ initial: false });
      }, DEBOUNCE_MS);
    });
  }

  if (searchClearBtn) {
    searchClearBtn.addEventListener("click", () => {
      state.q = "";
      if (searchInput instanceof HTMLInputElement) {
        searchInput.value = "";
        searchInput.focus();
      }
      syncControlUI();
      void loadWorkshops({ initial: false });
    });
  }

  if (openSwitch) {
    openSwitch.addEventListener("click", () => {
      state.openNow = !state.openNow;
      syncControlUI();
      void loadWorkshops({ initial: false });
    });
  }

  if (expSwitch) {
    expSwitch.addEventListener("click", () => {
      state.hasExperience = !state.hasExperience;
      syncControlUI();
      void loadWorkshops({ initial: false });
    });
  }

  document.querySelectorAll("[data-map-reset]").forEach((btn) => {
    btn.addEventListener("click", resetFilters);
  });

  syncControlUI();
  await loadWorkshops({ initial: true });
}

document.addEventListener("DOMContentLoaded", () => {
  void initVillageMap();
});
