/**
 * Reusable Leaflet mini-map coordinate picker for /dang-ky-xuong and /nghe-nhan/ho-so.
 * Supports click-to-pin, draggable pin, 6-decimal rounding, manual input reverse sync,
 * Bát Tràng OSM boundary overlay, Light/Dark theme sync, and soft out-of-bounds warning.
 */

const PIN_SVG_MARKUP = `
<svg viewBox="0 0 40 50" width="40" height="50" fill="none" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
  <path d="M20 48C20 48 36 33.4 36 19.8C36 10.5 28.8 3 20 3C11.2 3 4 10.5 4 19.8C4 33.4 20 48 20 48Z" fill="var(--color-cobalt-action)" stroke="var(--color-surface)" stroke-width="2.4"/>
  <path d="M16 11.5h8l-.8 2.8c2.2 1.5 3.5 3.7 3.5 6.3 0 3.3-1.9 5.9-3.4 7.4h-6.6c-1.5-1.5-3.4-4.1-3.4-7.4 0-2.6 1.3-4.8 3.5-6.3L16 11.5Z" fill="var(--color-on-cobalt)"/>
  <path d="M14.2 19.8c1.9 1 3.8 1 5.8 0 2-1 3.9-1 5.8 0" stroke="var(--color-cobalt-action)" stroke-width="1.4" stroke-linecap="round"/>
</svg>
`.trim();

function readThemeToken(name, fallback) {
  const value = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  return value || fallback;
}

function resolveBoundaryStyle() {
  const isDark = document.documentElement.classList.contains("dark");
  const cobalt = readThemeToken("--color-cobalt", "#1E4E79");
  return {
    color: cobalt,
    weight: 2,
    dashArray: "6 5",
    fillColor: cobalt,
    fillOpacity: isDark ? 0.08 : 0.06,
  };
}

function resolveHistoricCoreStyle() {
  const isDark = document.documentElement.classList.contains("dark");
  const terracotta = readThemeToken("--color-terracotta", "#8B4513");
  return {
    color: terracotta,
    weight: 2.2,
    fillColor: terracotta,
    fillOpacity: isDark ? 0.14 : 0.1,
  };
}

function createPickerIcon() {
  return window.L.divIcon({
    className: "vcraft-map-pin vcraft-map-pin-active",
    html: PIN_SVG_MARKUP,
    iconSize: [40, 50],
    iconAnchor: [20, 48],
    tooltipAnchor: [0, -44],
  });
}

function parseFiniteCoord(raw, min, max) {
  const trimmed = String(raw ?? "").trim();
  if (!trimmed) {
    return null;
  }
  const num = Number(trimmed);
  if (!Number.isFinite(num) || num < min || num > max) {
    return Number.NaN;
  }
  return num;
}

/**
 * Ray-casting point-in-polygon check for GeoJSON [lng, lat] linear rings.
 */
function pointInRing(lng, lat, ring) {
  let inside = false;
  for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
    const xi = ring[i][0];
    const yi = ring[i][1];
    const xj = ring[j][0];
    const yj = ring[j][1];
    const intersects = yi > lat !== yj > lat && lng < ((xj - xi) * (lat - yi)) / (yj - yi) + xi;
    if (intersects) {
      inside = !inside;
    }
  }
  return inside;
}

async function initCoordPicker(root) {
  if (!(root instanceof HTMLElement) || typeof window.L === "undefined") {
    return;
  }

  const mapEl = root.querySelector("[data-coord-picker-map]");
  const statusEl = root.querySelector("[data-coord-status]");
  const warningEl = root.querySelector("[data-coord-warning]");
  const resetBtn = root.querySelector("[data-coord-reset-center]");
  const clearBtn = root.querySelector("[data-coord-clear]");
  const latInput = root.dataset.latInput ? document.getElementById(root.dataset.latInput) : null;
  const lngInput = root.dataset.lngInput ? document.getElementById(root.dataset.lngInput) : null;

  if (
    !(mapEl instanceof HTMLElement) ||
    !(latInput instanceof HTMLInputElement) ||
    !(lngInput instanceof HTMLInputElement)
  ) {
    return;
  }

  const defaultLat = Number(root.dataset.defaultLat || "20.9772");
  const defaultLng = Number(root.dataset.defaultLng || "105.9145");
  const defaultZoom = Number(root.dataset.defaultZoom || "16");
  const geojsonUrl = root.dataset.geojsonUrl || "/static/data/battrang_boundary.geojson";

  const minLat = Number(root.dataset.boundsMinLat || "20.93");
  const maxLat = Number(root.dataset.boundsMaxLat || "21.015");
  const minLng = Number(root.dataset.boundsMinLng || "105.88");
  const maxLng = Number(root.dataset.boundsMaxLng || "105.945");

  const pinTooltip = root.dataset.msgPinTooltip || "";
  const statusEmpty = root.dataset.msgStatusEmpty || "";
  const statusPinnedTpl = root.dataset.msgStatusPinned || "__LAT__, __LNG__";

  /** @type {Array<Array<[number, number]>>} */
  let boundaryRings = [];
  let marker = null;
  let syncingFromMap = false;

  const map = window.L.map(mapEl, {
    center: [defaultLat, defaultLng],
    zoom: defaultZoom,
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

  function isWithinBatTrang(lat, lng) {
    if (boundaryRings.length > 0) {
      return boundaryRings.some((ring) => pointInRing(lng, lat, ring));
    }
    return lat >= minLat && lat <= maxLat && lng >= minLng && lng <= maxLng;
  }

  function updateStatusAndWarning(lat, lng) {
    if (lat === null || lng === null) {
      if (statusEl) {
        statusEl.textContent = statusEmpty;
      }
      if (warningEl instanceof HTMLElement) {
        warningEl.hidden = true;
      }
      return;
    }

    const latStr = lat.toFixed(6);
    const lngStr = lng.toFixed(6);
    if (statusEl) {
      statusEl.textContent = statusPinnedTpl
        .replace("__LAT__", latStr)
        .replace("__LNG__", lngStr);
    }
    if (warningEl instanceof HTMLElement) {
      warningEl.hidden = isWithinBatTrang(lat, lng);
    }
  }

  function clearInputErrorState(inputEl) {
    inputEl.setAttribute("aria-invalid", "false");
    inputEl.classList.remove("form-input-error");
    const form = inputEl.closest("form");
    if (form && inputEl.name) {
      const errEl = form.querySelector(`[data-field-error="${inputEl.name}"]`);
      if (errEl instanceof HTMLElement) {
        errEl.textContent = "";
        errEl.hidden = true;
      }
    }
  }

  function writeInputs(lat, lng) {
    syncingFromMap = true;
    try {
      if (lat === null || lng === null) {
        latInput.value = "";
        lngInput.value = "";
      } else {
        latInput.value = lat.toFixed(6);
        lngInput.value = lng.toFixed(6);
      }
      clearInputErrorState(latInput);
      clearInputErrorState(lngInput);
    } finally {
      syncingFromMap = false;
    }
  }

  function placeOrMoveMarker(lat, lng, { updateInputs = true, pan = false, zoom = null } = {}) {
    const roundedLat = Number(lat.toFixed(6));
    const roundedLng = Number(lng.toFixed(6));

    if (!marker) {
      marker = window.L.marker([roundedLat, roundedLng], {
        draggable: true,
        icon: createPickerIcon(),
      }).addTo(map);
      if (pinTooltip) {
        marker.bindTooltip(pinTooltip, { direction: "top", offset: [0, -6] });
      }
      marker.on("dragend", () => {
        if (!marker) {
          return;
        }
        const pos = marker.getLatLng().wrap();
        placeOrMoveMarker(pos.lat, pos.lng, { updateInputs: true, pan: false });
      });
    } else {
      marker.setLatLng([roundedLat, roundedLng]);
    }

    if (updateInputs) {
      writeInputs(roundedLat, roundedLng);
    }
    updateStatusAndWarning(roundedLat, roundedLng);

    if (zoom !== null) {
      map.setView([roundedLat, roundedLng], zoom);
    } else if (pan) {
      map.panTo([roundedLat, roundedLng]);
    }
  }

  function clearPin({ resetView = false } = {}) {
    if (marker) {
      map.removeLayer(marker);
      marker = null;
    }
    writeInputs(null, null);
    updateStatusAndWarning(null, null);
    if (resetView) {
      map.setView([defaultLat, defaultLng], defaultZoom);
    }
  }

  function syncFromInputs({ pan = true, zoom = null } = {}) {
    if (syncingFromMap) {
      return;
    }
    const lat = parseFiniteCoord(latInput.value, -90, 90);
    const lng = parseFiniteCoord(lngInput.value, -180, 180);

    if (lat === null && lng === null) {
      if (marker) {
        map.removeLayer(marker);
        marker = null;
      }
      updateStatusAndWarning(null, null);
      return;
    }

    if (
      lat !== null &&
      lng !== null &&
      Number.isFinite(lat) &&
      Number.isFinite(lng)
    ) {
      placeOrMoveMarker(lat, lng, { updateInputs: false, pan, zoom });
    }
  }

  // Click anywhere on the mini-map to place or relocate the draggable marker
  map.on("click", (event) => {
    const wrapped = event.latlng.wrap();
    placeOrMoveMarker(wrapped.lat, wrapped.lng, { updateInputs: true, pan: false });
  });

  // Reverse sync when typing coordinates manually
  latInput.addEventListener("input", () => syncFromInputs({ pan: true }));
  lngInput.addEventListener("input", () => syncFromInputs({ pan: true }));
  latInput.addEventListener("change", () => syncFromInputs({ pan: true }));
  lngInput.addEventListener("change", () => syncFromInputs({ pan: true }));

  const formatOnBlur = (inputEl, min, max) => {
    const val = parseFiniteCoord(inputEl.value, min, max);
    if (val !== null && Number.isFinite(val)) {
      syncingFromMap = true;
      try {
        inputEl.value = val.toFixed(6);
      } finally {
        syncingFromMap = false;
      }
    }
  };
  latInput.addEventListener("blur", () => formatOnBlur(latInput, -90, 90));
  lngInput.addEventListener("blur", () => formatOnBlur(lngInput, -180, 180));

  if (resetBtn instanceof HTMLButtonElement) {
    resetBtn.addEventListener("click", () => {
      placeOrMoveMarker(defaultLat, defaultLng, {
        updateInputs: true,
        zoom: defaultZoom,
      });
    });
  }

  if (clearBtn instanceof HTMLButtonElement) {
    clearBtn.addEventListener("click", () => {
      clearPin({ resetView: true });
    });
  }

  // Pre-populate pin if inputs already have saved coordinates (e.g. /nghe-nhan/ho-so)
  syncFromInputs({ pan: false, zoom: defaultZoom });

  // Load official OSM Bát Tràng boundary & historic core GeoJSON
  try {
    const geoResp = await fetch(geojsonUrl);
    if (geoResp.ok) {
      const geoData = await geoResp.json();
      if (geoData && Array.isArray(geoData.features)) {
        for (const feature of geoData.features) {
          if (
            feature.geometry &&
            feature.geometry.type === "Polygon" &&
            feature.properties &&
            feature.properties.feature_kind === "boundary" &&
            Array.isArray(feature.geometry.coordinates?.[0])
          ) {
            boundaryRings.push(feature.geometry.coordinates[0]);
          }
        }
      }

      boundaryLayer = window.L.geoJSON(geoData, {
        filter: (feature) =>
          feature.geometry &&
          feature.geometry.type === "Polygon" &&
          feature.properties &&
          feature.properties.feature_kind === "boundary",
        style: () => resolveBoundaryStyle(),
        interactive: false,
      }).addTo(map);

      historicCoreLayer = window.L.geoJSON(geoData, {
        filter: (feature) =>
          feature.geometry &&
          feature.geometry.type === "Polygon" &&
          feature.properties &&
          feature.properties.feature_kind === "historic_core",
        style: () => resolveHistoricCoreStyle(),
        interactive: false,
      }).addTo(map);

      // Re-evaluate soft warning with the real OSM polygon if a pin is already placed
      if (marker) {
        const pos = marker.getLatLng();
        updateStatusAndWarning(pos.lat, pos.lng);
      }
    }
  } catch {
    // Non-fatal: bounding box fallback remains active.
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
}

document.querySelectorAll("[data-coord-picker]").forEach((el) => {
  void initCoordPicker(el);
});
