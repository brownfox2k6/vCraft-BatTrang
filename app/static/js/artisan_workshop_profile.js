/**
 * Artisan Workspace workshop profile management controller (/nghe-nhan/ho-so).
 * Supports VI/EN tab switching, two-layer validation, ordered media/cover editing,
 * and in-place PATCH /api/artisan/workshop updates via apiFetch.
 */

import { ApiClientError, apiFetch } from "./api.js";

const PHONE_PATTERN = /^[0-9+\-\s().]{8,32}$/;
const BANK_ACCOUNT_PATTERN = /^\d{6,19}$/;
const VI_TAB_FIELDS = new Set(["name_vi", "address_vi", "history_vi"]);

function parseBootstrap() {
  const scriptEl = document.getElementById("artisan-workshop-bootstrap");
  if (!scriptEl) {
    return null;
  }
  try {
    return JSON.parse(scriptEl.textContent || "{}");
  } catch {
    return null;
  }
}

function setBanner(el, message) {
  if (!el) {
    return;
  }
  el.textContent = message || "";
  el.hidden = !message;
}

function setFieldError(form, fieldName, message) {
  const input = form.querySelector(`[name="${fieldName}"]`);
  const errorEl = form.querySelector(`[data-field-error="${fieldName}"]`);
  if (input) {
    input.setAttribute("aria-invalid", message ? "true" : "false");
    input.classList.toggle("form-input-error", Boolean(message));
  }
  if (errorEl) {
    errorEl.textContent = message || "";
    errorEl.hidden = !message;
  }
}

function clearErrors(form, alertEl, successEl) {
  setBanner(alertEl, "");
  setBanner(successEl, "");
  form.querySelectorAll("[data-field-error]").forEach((el) => {
    const fieldName = el.getAttribute("data-field-error");
    if (fieldName) {
      setFieldError(form, fieldName, "");
    }
  });
}

function validateForm(form, values) {
  const errors = {};
  const artisanName = String(values.artisan_name || "").trim().replace(/\s+/g, " ");
  const phone = String(values.phone || "").trim();
  const digits = phone.replace(/\D/g, "");
  const nameVi = String(values.name_vi || "").trim().replace(/\s+/g, " ");
  const addressVi = String(values.address_vi || "").trim().replace(/\s+/g, " ");
  const historyVi = String(values.history_vi || "").trim();
  const openingHours = String(values.opening_hours || "").trim().replace(/\s+/g, " ");
  const latRaw = String(values.latitude || "").trim();
  const lngRaw = String(values.longitude || "").trim();

  if (artisanName.length < 2 || artisanName.length > 120) {
    errors.artisan_name = form.dataset.msgArtisanName || "";
  }
  if (!PHONE_PATTERN.test(phone) || digits.length < 8 || digits.length > 15) {
    errors.phone = form.dataset.msgPhone || "";
  }
  if (nameVi.length < 2 || nameVi.length > 160) {
    errors.name_vi = form.dataset.msgNameVi || "";
  }
  if (addressVi.length < 5 || addressVi.length > 255) {
    errors.address_vi = form.dataset.msgAddressVi || "";
  }
  if (historyVi.length < 10 || historyVi.length > 5000) {
    errors.history_vi = form.dataset.msgHistoryVi || "";
  }
  if (openingHours.length < 3 || openingHours.length > 80) {
    errors.opening_hours = form.dataset.msgOpeningHours || "";
  }
  if (latRaw || lngRaw) {
    const lat = Number(latRaw);
    const lng = Number(lngRaw);
    if (!latRaw || !lngRaw) {
      errors.latitude = form.dataset.msgCoordsPair || "";
      errors.longitude = form.dataset.msgCoordsPair || "";
    } else {
      if (!Number.isFinite(lat) || lat < -90 || lat > 90) {
        errors.latitude = form.dataset.msgLatitude || "";
      }
      if (!Number.isFinite(lng) || lng < -180 || lng > 180) {
        errors.longitude = form.dataset.msgLongitude || "";
      }
    }
  }

  const bankBin = String(values.bank_bin || "").trim();
  const bankAccount = String(values.bank_account_number || "").replace(/\s+/g, "");
  const bankHolder = String(values.bank_account_holder || "").trim();
  if (bankBin || bankAccount || bankHolder) {
    if (!bankBin) {
      errors.bank_bin = form.dataset.msgBankBin || "";
    }
    if (!BANK_ACCOUNT_PATTERN.test(bankAccount)) {
      errors.bank_account_number = form.dataset.msgBankAccount || "";
    }
    if (bankHolder.length < 2 || bankHolder.length > 100) {
      errors.bank_account_holder = form.dataset.msgBankHolder || "";
    }
  }
  return errors;
}

function initArtisanProfileForm(root) {
  const bootstrap = parseBootstrap();
  const form = root.querySelector("[data-artisan-profile-form]");
  if (!bootstrap || !(form instanceof HTMLFormElement)) {
    return;
  }

  const alertEl = root.querySelector("[data-profile-alert]");
  const successEl = root.querySelector("[data-profile-success]");
  const submitBtn = form.querySelector("[data-profile-submit]");
  const endpoint = form.dataset.endpoint || "/api/artisan/workshop";
  const i18n = bootstrap.i18n || {};
  const mediaLabels = i18n.media || {};
  const actionLabels = i18n.actions || {};
  const msgLabels = i18n.messages || {};

  const galleryInitial = Array.isArray(bootstrap.workshop?.gallery_media)
    ? [...bootstrap.workshop.gallery_media]
    : [];
  const state = {
    gallery: galleryInitial,
    certificate: Array.isArray(bootstrap.workshop?.certificate_media)
      ? [...bootstrap.workshop.certificate_media]
      : [],
    coverMediaId:
      bootstrap.workshop?.cover_media_id || (galleryInitial[0]?.id ?? null),
  };

  function switchLangTab(targetLang) {
    const tabs = form.querySelectorAll("[data-lang-tab]");
    const panels = form.querySelectorAll("[data-lang-panel]");
    tabs.forEach((tab) => {
      if (!(tab instanceof HTMLButtonElement)) {
        return;
      }
      const active = tab.dataset.langTab === targetLang;
      tab.setAttribute("aria-selected", active ? "true" : "false");
      tab.classList.toggle("border-cobalt-action", active);
      tab.classList.toggle("bg-cobalt-action", active);
      tab.classList.toggle("text-on-cobalt", active);
      tab.classList.toggle("shadow-xs", active);
      tab.classList.toggle("border-clay-border", !active);
      tab.classList.toggle("bg-cream/70", !active);
      tab.classList.toggle("text-ink", !active);
    });
    panels.forEach((panel) => {
      if (panel instanceof HTMLElement) {
        panel.hidden = panel.dataset.langPanel !== targetLang;
      }
    });
  }

  form.querySelectorAll("[data-lang-tab]").forEach((tab) => {
    tab.addEventListener("click", () => {
      if (tab instanceof HTMLElement && tab.dataset.langTab) {
        switchLangTab(tab.dataset.langTab);
      }
    });
  });

  function syncManagedCount(group) {
    const uploader = form.querySelector(`[data-uploader-group="${group}"]`);
    if (uploader instanceof HTMLElement) {
      uploader.dataset.managedCount = String(state[group].length);
    }
  }

  function moveItem(group, index, delta) {
    const list = state[group];
    const target = index + delta;
    if (target < 0 || target >= list.length) {
      return;
    }
    const [item] = list.splice(index, 1);
    list.splice(target, 0, item);
    renderMediaList(group);
  }

  function removeItem(group, index) {
    const list = state[group];
    const [removed] = list.splice(index, 1);
    if (group === "gallery" && removed && removed.id === state.coverMediaId) {
      state.coverMediaId = list.length > 0 ? list[0].id : null;
    }
    renderMediaList(group);
  }

  function setCover(assetId) {
    state.coverMediaId = assetId;
    renderMediaList("gallery");
  }

  function renderMediaList(group) {
    syncManagedCount(group);
    const listEl = form.querySelector(`[data-managed-media-list="${group}"]`);
    if (!(listEl instanceof HTMLElement)) {
      return;
    }
    listEl.innerHTML = "";
    const items = state[group];

    if (items.length === 0) {
      const empty = document.createElement("p");
      empty.className =
        "col-span-full rounded-lg border border-dashed border-clay-border bg-cream/60 px-4 py-3 text-xs text-ink-muted";
      empty.textContent =
        group === "gallery"
          ? mediaLabels.empty_gallery || "No workshop photos yet."
          : mediaLabels.empty_certificate || "No certificate photos yet.";
      listEl.append(empty);
      return;
    }

    items.forEach((asset, index) => {
      const isCover = group === "gallery" && asset.id === state.coverMediaId;
      const card = document.createElement("div");
      card.className =
        "flex flex-col justify-between gap-2.5 rounded-xl border bg-surface p-2.5 " +
        (isCover ? "border-cobalt shadow-xs" : "border-clay-border");
      card.dataset.mediaCardId = asset.id;

      const mediaBox = document.createElement("div");
      mediaBox.className = "relative overflow-hidden rounded-lg bg-cream-deep";

      const img = document.createElement("img");
      img.src = asset.thumb_url;
      img.alt = `${group} #${index + 1}`;
      img.loading = "lazy";
      img.decoding = "async";
      img.className = "aspect-[4/3] w-full object-cover";
      mediaBox.append(img);

      if (isCover) {
        const badge = document.createElement("span");
        badge.className =
          "absolute top-2 left-2 rounded-full bg-cobalt-action px-2.5 py-0.5 text-[11px] font-semibold text-on-cobalt shadow-xs";
        badge.textContent = mediaLabels.cover_badge || "Cover";
        mediaBox.append(badge);
      }

      const controls = document.createElement("div");
      controls.className = "flex flex-wrap items-center justify-between gap-1.5";

      const orderGroup = document.createElement("div");
      orderGroup.className = "flex items-center gap-1";

      const upBtn = document.createElement("button");
      upBtn.type = "button";
      upBtn.textContent = mediaLabels.move_up || "Up";
      upBtn.setAttribute("aria-label", mediaLabels.move_up_aria || "Move up");
      upBtn.disabled = index === 0;
      upBtn.className =
        "cursor-pointer rounded-md border border-clay-border bg-cream/70 px-2 py-1 text-xs font-medium text-ink transition-colors hover:border-cobalt/40 hover:bg-cream-deep disabled:cursor-not-allowed disabled:opacity-40";
      upBtn.addEventListener("click", () => moveItem(group, index, -1));

      const downBtn = document.createElement("button");
      downBtn.type = "button";
      downBtn.textContent = mediaLabels.move_down || "Down";
      downBtn.setAttribute("aria-label", mediaLabels.move_down_aria || "Move down");
      downBtn.disabled = index === items.length - 1;
      downBtn.className =
        "cursor-pointer rounded-md border border-clay-border bg-cream/70 px-2 py-1 text-xs font-medium text-ink transition-colors hover:border-cobalt/40 hover:bg-cream-deep disabled:cursor-not-allowed disabled:opacity-40";
      downBtn.addEventListener("click", () => moveItem(group, index, 1));

      orderGroup.append(upBtn, downBtn);

      const actionGroup = document.createElement("div");
      actionGroup.className = "flex flex-wrap items-center gap-1";

      if (group === "gallery" && !isCover) {
        const coverBtn = document.createElement("button");
        coverBtn.type = "button";
        coverBtn.textContent = mediaLabels.set_cover || "Set cover";
        coverBtn.className =
          "cursor-pointer rounded-md border border-cobalt/35 bg-cobalt-soft px-2 py-1 text-xs font-semibold text-cobalt transition-colors hover:bg-cobalt-action hover:text-on-cobalt";
        coverBtn.addEventListener("click", () => setCover(asset.id));
        actionGroup.append(coverBtn);
      }

      const removeBtn = document.createElement("button");
      removeBtn.type = "button";
      removeBtn.textContent = mediaLabels.remove || "Remove";
      removeBtn.setAttribute("aria-label", mediaLabels.remove_aria || "Remove");
      removeBtn.className = "btn-danger-outline cursor-pointer px-2 py-1 text-xs";
      removeBtn.addEventListener("click", () => removeItem(group, index));

      actionGroup.append(removeBtn);
      controls.append(orderGroup, actionGroup);
      card.append(mediaBox, controls);
      listEl.append(card);
    });
  }

  form.addEventListener("media:uploaded", (event) => {
    const target = event.target;
    if (!(target instanceof HTMLElement)) {
      return;
    }
    const group = target.dataset.uploaderGroup;
    if (group !== "gallery" && group !== "certificate") {
      return;
    }
    const detail = event instanceof CustomEvent ? event.detail : null;
    const assets = detail && Array.isArray(detail.assets) ? detail.assets : [];
    if (assets.length === 0) {
      return;
    }
    state[group].push(...assets);
    if (group === "gallery" && !state.coverMediaId) {
      state.coverMediaId = state.gallery[0].id;
    }
    setFieldError(
      form,
      group === "gallery" ? "gallery_media_ids" : "certificate_media_ids",
      "",
    );
    renderMediaList(group);
  });

  renderMediaList("gallery");
  renderMediaList("certificate");

  form.noValidate = true;
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    clearErrors(form, alertEl, successEl);

    const formData = new FormData(form);
    const values = Object.fromEntries(formData.entries());
    const clientErrors = validateForm(form, values);
    const entries = Object.entries(clientErrors);

    if (entries.length > 0) {
      entries.forEach(([field, msg]) => setFieldError(form, field, msg));
      if (entries.some(([field]) => VI_TAB_FIELDS.has(field))) {
        switchLangTab("vi");
      }
      setBanner(alertEl, form.dataset.msgValidation || "");
      const firstInvalid = form.querySelector('[aria-invalid="true"]');
      if (firstInvalid instanceof HTMLElement) {
        firstInvalid.focus();
      }
      return;
    }

    const latRaw = String(values.latitude || "").trim();
    const lngRaw = String(values.longitude || "").trim();
    const payload = {
      artisan_name: String(values.artisan_name || ""),
      phone: String(values.phone || ""),
      name_vi: String(values.name_vi || ""),
      name_en: String(values.name_en || "") || null,
      tagline_vi: String(values.tagline_vi || "") || null,
      tagline_en: String(values.tagline_en || "") || null,
      address_vi: String(values.address_vi || ""),
      address_en: String(values.address_en || "") || null,
      history_vi: String(values.history_vi || ""),
      history_en: String(values.history_en || "") || null,
      opening_hours: String(values.opening_hours || ""),
      is_open_now: form.querySelector('[name="is_open_now"]')?.checked ?? true,
      has_experience: form.querySelector('[name="has_experience"]')?.checked ?? false,
      experience_desc_vi: String(values.experience_desc_vi || "") || null,
      experience_desc_en: String(values.experience_desc_en || "") || null,
      latitude: latRaw ? Number(latRaw) : null,
      longitude: lngRaw ? Number(lngRaw) : null,
      bank_bin: String(values.bank_bin || "").trim() || null,
      bank_account_number: String(values.bank_account_number || "").replace(/\s+/g, "") || null,
      bank_account_holder: String(values.bank_account_holder || "").trim() || null,
      cover_media_id: state.coverMediaId,
      gallery_media_ids: state.gallery.map((item) => item.id),
      certificate_media_ids: state.certificate.map((item) => item.id),
    };

    if (submitBtn instanceof HTMLButtonElement) {
      submitBtn.disabled = true;
      submitBtn.textContent = actionLabels.saving || submitBtn.textContent;
    }

    try {
      const result = await apiFetch(endpoint, {
        method: "PATCH",
        body: payload,
      });
      const updated = result.data || {};
      if (Array.isArray(updated.gallery_media)) {
        state.gallery = [...updated.gallery_media];
      }
      if (Array.isArray(updated.certificate_media)) {
        state.certificate = [...updated.certificate_media];
      }
      state.coverMediaId = updated.cover_media_id || null;
      const holderInput = form.querySelector('[name="bank_account_holder"]');
      if (holderInput instanceof HTMLInputElement && typeof updated.bank_account_holder === "string") {
        holderInput.value = updated.bank_account_holder;
      }
      renderMediaList("gallery");
      renderMediaList("certificate");

      const successMsg = (result.meta && result.meta.message) || msgLabels.save_success || "";
      setBanner(successEl, successMsg);
      window.scrollTo({ top: 0, behavior: "smooth" });
    } catch (error) {
      if (error instanceof ApiClientError) {
        const fieldEntries = Object.entries(error.fieldErrors || {});
        fieldEntries.forEach(([field, msg]) => {
          setFieldError(form, field, String(msg));
        });
        if (fieldEntries.some(([field]) => VI_TAB_FIELDS.has(field))) {
          switchLangTab("vi");
        }
        setBanner(alertEl, error.message || msgLabels.save_failed || "");
      } else {
        setBanner(alertEl, msgLabels.save_failed || "");
      }
      window.scrollTo({ top: 0, behavior: "smooth" });
    } finally {
      if (submitBtn instanceof HTMLButtonElement) {
        submitBtn.disabled = false;
        submitBtn.textContent = actionLabels.save || submitBtn.textContent;
      }
    }
  });
}

document.querySelectorAll("[data-artisan-profile-root]").forEach(initArtisanProfileForm);
