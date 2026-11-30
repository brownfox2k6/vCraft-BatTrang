/**
 * Interactive Bát Tràng Village Map powered by self-hosted Leaflet.
 * Renders the village GeoJSON boundary, bilingual cultural landmarks, custom cobalt ceramic-vase
 * workshop pins, XSS-safe DOM popups, ?workshop={slug} auto-focus, and Light/Dark theme sync.
 */

const PIN_SVG_MARKUP = `
<svg viewBox="0 0 40 50" width="40" height="50" fill="none" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
  <path d="M20 48C20 48 36 33.4 36 19.8C36 10.5 28.8 3 20 3C11.2 3 4 10.5 4 19.8C4 33.4 20 48 20 48Z" fill="var(--color-cobalt-action)" stroke="var(--color-surface)" stroke-width="2.4"/>
  <path d="M16 11.5h8l-.8 2.8c2.2 1.5 3.5 3.7 3.5 6.3 0 3.3-1.9 5.9-3.4 7.4h-6.6c-1.5-1.5-3.4-4.1-3.4-7.4 0-2.6 1.3-4.8 3.5-6.3L16 11.5Z" fill="var(--color-on-cobalt)"/>
  <path d="M14.2 19.8c1.9 1 3.8 1 5.8 0 2-1 3.9-1 5.8 0" stroke="var(--color-cobalt-action)" stroke-width="1.4" stroke-linecap="round"/>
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

  root.appendChild(body);
  return root;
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

function setCardHighlight(slug) {
  document.querySelectorAll("[data-map-card]").forEach((card) => {
    const active = card.getAttribute("data-map-card") === slug;
    card.classList.toggle("border-cobalt", active);
    card.classList.toggle("ring-2", active);
    card.classList.toggle("ring-cobalt/20", active);
  });
}

async function initVillageMap() {
  const container = document.getElementById("village-map");
  if (!container || typeof window.L === "undefined") {
    return;
  }

  const alertEl = document.querySelector("[data-map-alert]");
  const lang = container.dataset.lang === "en" ? "en" : "vi";
  const centerLat = Number(container.dataset.centerLat || "20.9772");
  const centerLng = Number(container.dataset.centerLng || "105.9145");
  const zoom = Number(container.dataset.zoom || "16");
  const focusSlug = (container.dataset.focusWorkshop || "").trim();
  const mapApiUrl = container.dataset.mapApi || "/api/workshops/map";
  const geojsonUrl = container.dataset.geojsonUrl || "/static/data/battrang_boundary.geojson";

  const labels = {
    open: container.dataset.labelOpen || "Open",
    closed: container.dataset.labelClosed || "Closed",
    experience: container.dataset.labelExperience || "",
    viewWorkshop: container.dataset.labelViewWorkshop || "View workshop",
    loadError: container.dataset.labelLoadError || "",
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

  try {
    const apiResp = await fetch(mapApiUrl, { headers: { Accept: "application/json" } });
    if (!apiResp.ok) {
      throw new Error(`HTTP ${apiResp.status}`);
    }
    const envelope = await apiResp.json();
    const workshops = (envelope && envelope.data && envelope.data.workshops) || [];

    workshops.forEach((workshop) => {
      if (typeof workshop.latitude !== "number" || typeof workshop.longitude !== "number") {
        return;
      }
      const marker = window.L.marker([workshop.latitude, workshop.longitude], {
        icon: createWorkshopIcon(workshop.slug === focusSlug),
        title: workshop.name || "",
      }).addTo(map);

      marker.bindPopup(buildPopupNode(workshop, labels), {
        maxWidth: 320,
        minWidth: 250,
        className: "vcraft-leaflet-popup",
      });

      marker.on("click", () => {
        setCardHighlight(workshop.slug);
      });

      markersBySlug.set(workshop.slug, { marker, workshop });
    });

    document.querySelectorAll("[data-map-card]").forEach((card) => {
      card.addEventListener("click", () => {
        const slug = card.getAttribute("data-map-card");
        if (!slug || !markersBySlug.has(slug)) {
          return;
        }
        const entry = markersBySlug.get(slug);
        setCardHighlight(slug);
        if (window.innerWidth < 1024) {
          container.scrollIntoView({ behavior: "smooth", block: "nearest" });
        }
        map.flyTo([entry.workshop.latitude, entry.workshop.longitude], 17, { duration: 0.5 });
        entry.marker.openPopup();
      });
    });

    if (focusSlug && markersBySlug.has(focusSlug)) {
      const target = markersBySlug.get(focusSlug);
      setCardHighlight(focusSlug);
      map.setView([target.workshop.latitude, target.workshop.longitude], 17);
      target.marker.openPopup();
    }
  } catch {
    if (alertEl && labels.loadError) {
      alertEl.textContent = labels.loadError;
      alertEl.hidden = false;
    }
  }
}

document.addEventListener("DOMContentLoaded", () => {
  void initVillageMap();
});
