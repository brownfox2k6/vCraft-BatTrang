/**
 * Admin workshop application moderation dashboard controller (/quan-tri/ho-so-cho-duyet).
 * Handles tab filtering, no-reload approve/reject API mutations, and accessible image lightbox.
 */

import { ApiClientError, apiFetch } from "./api.js";

function readBootstrapData() {
  const el = document.getElementById("admin-review-bootstrap");
  if (!el || !el.textContent) {
    return null;
  }
  try {
    return JSON.parse(el.textContent);
  } catch {
    return null;
  }
}

function localizedValue(item, fieldBase, lang) {
  if (lang === "en") {
    return item[`${fieldBase}_en`] || item[`${fieldBase}_vi`] || "";
  }
  return item[`${fieldBase}_vi`] || item[`${fieldBase}_en`] || "";
}

function formatDateDisplay(isoValue, lang) {
  if (!isoValue) {
    return "";
  }
  const date = new Date(isoValue);
  if (Number.isNaN(date.getTime())) {
    return String(isoValue);
  }
  const locale = lang === "en" ? "en-US" : "vi-VN";
  return new Intl.DateTimeFormat(locale, {
    timeZone: "Asia/Ho_Chi_Minh",
    year: "numeric",
    month: lang === "en" ? "short" : "2-digit",
    day: lang === "en" ? "numeric" : "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  }).format(date);
}

function makeEl(tag, className = "", text = null) {
  const node = document.createElement(tag);
  if (className) {
    node.className = className;
  }
  if (text !== null) {
    node.textContent = String(text);
  }
  return node;
}

function formatMessage(template, params) {
  let out = template || "";
  Object.entries(params).forEach(([key, value]) => {
    out = out.replaceAll(`{${key}}`, String(value));
  });
  return out;
}

function initAdminWorkshopReview() {
  const bootstrap = readBootstrapData();
  const listEl = document.getElementById("applications-list");
  const tabsEl = document.getElementById("review-status-tabs");
  const bannerEl = document.getElementById("admin-review-banner");
  const lightboxEl = document.getElementById("media-lightbox");
  const lightboxImg = document.getElementById("lightbox-image");
  const lightboxCaption = document.getElementById("lightbox-caption");
  const lightboxCounter = document.getElementById("lightbox-counter");
  const lightboxClose = document.getElementById("lightbox-close");
  const lightboxPrev = document.getElementById("lightbox-prev");
  const lightboxNext = document.getElementById("lightbox-next");

  if (!bootstrap || !listEl || !tabsEl) {
    return;
  }

  const state = {
    lang: bootstrap.lang || "vi",
    status: bootstrap.status || "pending",
    counts: bootstrap.counts || { pending: 0, approved: 0, rejected: 0, all: 0 },
    items: Array.isArray(bootstrap.items) ? bootstrap.items : [],
    i18n: bootstrap.i18n || {},
    lightbox: {
      items: [],
      index: 0,
      lastFocus: null,
    },
  };

  function showBanner(message, isError = false) {
    if (!bannerEl) {
      return;
    }
    bannerEl.className = isError ? "alert-error text-pretty" : "alert-success text-pretty";
    bannerEl.setAttribute("role", isError ? "alert" : "status");
    bannerEl.textContent = message;
    bannerEl.hidden = !message;
  }

  function updateTabsAndCounts() {
    tabsEl.querySelectorAll("[data-status-tab]").forEach((tabBtn) => {
      const tabKey = tabBtn.getAttribute("data-status-tab") || "";
      const active = tabKey === state.status;
      tabBtn.setAttribute("aria-selected", String(active));
      tabBtn.className = active
        ? "inline-flex shrink-0 items-center gap-2 rounded-lg border px-3.5 py-2 text-sm font-semibold whitespace-nowrap transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-cobalt border-cobalt-action bg-cobalt-action text-on-cobalt shadow-xs"
        : "inline-flex shrink-0 items-center gap-2 rounded-lg border px-3.5 py-2 text-sm font-semibold whitespace-nowrap transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-cobalt border-clay-border bg-cream/70 text-ink hover:border-cobalt/40 hover:bg-cream-deep";

      const badge = tabBtn.querySelector("[data-count-badge]");
      if (badge) {
        badge.textContent = String(state.counts[tabKey] ?? 0);
        badge.className = active
          ? "inline-flex min-w-6 items-center justify-center rounded-full px-1.5 py-0.5 text-xs font-bold bg-on-cobalt/20 text-on-cobalt"
          : "inline-flex min-w-6 items-center justify-center rounded-full px-1.5 py-0.5 text-xs font-bold bg-cobalt-soft text-cobalt";
      }
    });
  }

  function buildDlCell(label, value, extraClass = "") {
    const wrapper = makeEl("div", `min-w-0 ${extraClass}`.trim());
    wrapper.appendChild(
      makeEl("dt", "text-xs font-semibold uppercase tracking-wide text-ink-muted", label)
    );
    return { wrapper };
  }

  function buildMediaSection(item, group, label, mediaList) {
    const col = makeEl("div", "space-y-2");
    col.appendChild(
      makeEl(
        "p",
        "text-xs font-semibold uppercase tracking-wide text-ink-muted",
        `${label} (${mediaList.length})`
      )
    );
    if (!mediaList.length) {
      col.appendChild(makeEl("p", "text-xs text-ink-muted", state.i18n.fields.no_photos));
      return col;
    }

    const grid = makeEl("div", "grid grid-cols-2 gap-2.5 sm:grid-cols-3");
    mediaList.forEach((media, index) => {
      const btn = makeEl(
        "button",
        "group overflow-hidden rounded-lg border border-clay-border bg-cream-deep focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-cobalt"
      );
      btn.type = "button";
      btn.setAttribute("data-lightbox-open", "");
      btn.setAttribute("data-app-id", item.id);
      btn.setAttribute("data-media-group", group);
      btn.setAttribute("data-media-index", String(index));
      btn.setAttribute(
        "aria-label",
        `${state.i18n.actions.view_photo_aria}: ${localizedValue(item, "name", state.lang)}`
      );

      const img = makeEl(
        "img",
        "aspect-[4/3] h-full w-full object-cover transition-transform duration-200 group-hover:scale-105"
      );
      img.src = media.thumb_url;
      img.alt =
        group === "certificate"
          ? state.i18n.fields.certificate_photos
          : localizedValue(item, "name", state.lang);
      img.loading = "lazy";
      btn.appendChild(img);
      grid.appendChild(btn);
    });
    col.appendChild(grid);
    return col;
  }

  function renderApplications() {
    listEl.replaceChildren();
    if (!state.items.length) {
      const emptyCard = makeEl(
        "div",
        "surface-card p-6 text-center text-sm text-ink-muted sm:p-10",
        state.i18n.emptyMessages[state.status] || state.i18n.emptyMessages.pending
      );
      listEl.appendChild(emptyCard);
      return;
    }

    state.items.forEach((item) => {
      const card = makeEl("article", "surface-card space-y-5 p-5 sm:p-6");
      card.setAttribute("data-application-card", item.id);

      // Header
      const header = makeEl(
        "div",
        "flex flex-col gap-3 border-b border-clay-border/80 pb-4 sm:flex-row sm:items-start sm:justify-between"
      );
      const headerLeft = makeEl("div", "min-w-0 space-y-1.5");
      const badgeRow = makeEl("div", "flex flex-wrap items-center gap-2");
      badgeRow.appendChild(
        makeEl(
          "span",
          "rounded-md bg-cream-deep px-2.5 py-0.5 font-mono text-xs font-semibold text-ink",
          item.application_code
        )
      );

      if (item.status === "approved") {
        badgeRow.appendChild(
          makeEl(
            "span",
            "inline-flex items-center rounded-full bg-cobalt-soft px-2.5 py-0.5 text-xs font-semibold text-cobalt",
            state.i18n.statusLabels.approved
          )
        );
        badgeRow.appendChild(
          makeEl(
            "span",
            "inline-flex items-center rounded-full border border-cobalt/30 bg-cobalt-soft/60 px-2.5 py-0.5 text-xs font-semibold text-cobalt",
            state.i18n.badges.verified
          )
        );
      } else if (item.status === "rejected") {
        badgeRow.appendChild(
          makeEl(
            "span",
            "inline-flex items-center rounded-full bg-terracotta-soft px-2.5 py-0.5 text-xs font-semibold text-terracotta",
            state.i18n.statusLabels.rejected
          )
        );
      } else {
        badgeRow.appendChild(
          makeEl(
            "span",
            "inline-flex items-center rounded-full bg-terracotta-soft px-2.5 py-0.5 text-xs font-semibold text-terracotta",
            state.i18n.statusLabels.pending
          )
        );
      }

      if (item.has_experience) {
        badgeRow.appendChild(
          makeEl(
            "span",
            "inline-flex items-center rounded-full border border-clay-border bg-cream px-2.5 py-0.5 text-xs font-medium text-ink-muted",
            state.i18n.badges.has_experience
          )
        );
      }

      headerLeft.appendChild(badgeRow);
      headerLeft.appendChild(
        makeEl(
          "h2",
          "font-display text-xl font-bold text-cobalt break-words",
          localizedValue(item, "name", state.lang)
        )
      );
      const tagline = localizedValue(item, "tagline", state.lang);
      if (tagline) {
        headerLeft.appendChild(makeEl("p", "text-sm text-ink-muted", tagline));
      }

      const submittedText =
        item.submitted_at_display || formatDateDisplay(item.created_at, state.lang);
      const headerRight = makeEl(
        "p",
        "shrink-0 text-xs text-ink-muted",
        `${state.i18n.fields.submitted_at}: ${submittedText}`
      );
      header.appendChild(headerLeft);
      header.appendChild(headerRight);
      card.appendChild(header);

      // Metadata grid
      const dl = makeEl("dl", "grid gap-3 text-sm sm:grid-cols-2 lg:grid-cols-3");

      const artisanCell = buildDlCell(state.i18n.fields.artisan, item.artisan_name);
      artisanCell.wrapper.appendChild(
        makeEl("dd", "mt-0.5 font-medium text-ink break-words", item.artisan_name)
      );
      dl.appendChild(artisanCell.wrapper);

      const emailCell = buildDlCell(state.i18n.fields.email, item.email);
      emailCell.wrapper.appendChild(makeEl("dd", "mt-0.5 text-ink break-all", item.email));
      dl.appendChild(emailCell.wrapper);

      const phoneCell = buildDlCell(state.i18n.fields.phone, item.phone);
      phoneCell.wrapper.appendChild(makeEl("dd", "mt-0.5 text-ink", item.phone));
      dl.appendChild(phoneCell.wrapper);

      const addressVal = localizedValue(item, "address", state.lang);
      const addressCell = buildDlCell(state.i18n.fields.address, addressVal, "sm:col-span-2");
      addressCell.wrapper.appendChild(makeEl("dd", "mt-0.5 text-ink break-words", addressVal));
      dl.appendChild(addressCell.wrapper);

      const hoursCell = buildDlCell(state.i18n.fields.opening_hours, item.opening_hours);
      const hoursDd = makeEl("dd", "mt-0.5 text-ink", item.opening_hours);
      if (item.is_open_now) {
        hoursDd.appendChild(
          makeEl(
            "span",
            "ml-1.5 text-xs font-medium text-cobalt",
            `(${state.i18n.badges.open_now})`
          )
        );
      }
      hoursCell.wrapper.appendChild(hoursDd);
      dl.appendChild(hoursCell.wrapper);

      const slugVal = `/xuong/${item.approved_workshop_slug || item.proposed_slug}`;
      const slugCell = buildDlCell(state.i18n.fields.slug, slugVal);
      slugCell.wrapper.appendChild(
        makeEl("dd", "mt-0.5 font-mono text-xs text-ink break-all", slugVal)
      );
      dl.appendChild(slugCell.wrapper);

      if (item.latitude !== null && item.latitude !== undefined && item.longitude !== null) {
        const coordsCell = buildDlCell(state.i18n.fields.coordinates, "");
        coordsCell.wrapper.appendChild(
          makeEl("dd", "mt-0.5 font-mono text-xs text-ink", `${item.latitude}, ${item.longitude}`)
        );
        dl.appendChild(coordsCell.wrapper);
      }

      card.appendChild(dl);

      // History + Experience
      const storyBox = makeEl(
        "div",
        "space-y-3 rounded-xl border border-clay-border/70 bg-cream/60 p-4 text-sm"
      );
      const historyWrap = makeEl("div");
      historyWrap.appendChild(
        makeEl(
          "p",
          "text-xs font-semibold uppercase tracking-wide text-ink-muted",
          state.i18n.fields.history
        )
      );
      historyWrap.appendChild(
        makeEl("p", "mt-1 leading-relaxed text-ink", localizedValue(item, "history", state.lang))
      );
      storyBox.appendChild(historyWrap);

      const expText = localizedValue(item, "experience_desc", state.lang);
      if (expText) {
        const expWrap = makeEl("div", "border-t border-clay-border/60 pt-3");
        expWrap.appendChild(
          makeEl(
            "p",
            "text-xs font-semibold uppercase tracking-wide text-ink-muted",
            state.i18n.fields.experience
          )
        );
        expWrap.appendChild(makeEl("p", "mt-1 leading-relaxed text-ink", expText));
        storyBox.appendChild(expWrap);
      }
      card.appendChild(storyBox);

      if (item.status === "rejected" && item.rejection_reason) {
        const reasonBox = makeEl("div", "alert-error");
        reasonBox.appendChild(
          makeEl(
            "p",
            "text-xs font-semibold uppercase tracking-wide",
            state.i18n.fields.rejection_reason
          )
        );
        reasonBox.appendChild(makeEl("p", "mt-1 text-pretty", item.rejection_reason));
        card.appendChild(reasonBox);
      }

      // Media grids
      const mediaGrid = makeEl("div", "grid gap-4 lg:grid-cols-2");
      mediaGrid.appendChild(
        buildMediaSection(
          item,
          "workshop",
          state.i18n.fields.workshop_photos,
          item.workshop_media || []
        )
      );
      mediaGrid.appendChild(
        buildMediaSection(
          item,
          "certificate",
          state.i18n.fields.certificate_photos,
          item.certificate_media || []
        )
      );
      card.appendChild(mediaGrid);

      // Action bar for Pending items
      if (item.status === "pending") {
        const actionWrap = makeEl("div", "space-y-4 border-t border-clay-border/80 pt-4");
        const btnRow = makeEl("div", "flex flex-wrap items-center gap-3");

        const approveBtn = makeEl("button", "btn-primary", state.i18n.actions.approve);
        approveBtn.type = "button";
        approveBtn.setAttribute("data-approve-btn", item.id);
        btnRow.appendChild(approveBtn);

        const rejectToggle = makeEl(
          "button",
          "btn-danger-outline",
          state.i18n.actions.reject_toggle
        );
        rejectToggle.type = "button";
        rejectToggle.setAttribute("data-reject-toggle", item.id);
        rejectToggle.setAttribute("aria-expanded", "false");
        btnRow.appendChild(rejectToggle);

        actionWrap.appendChild(btnRow);

        const form = makeEl(
          "form",
          "space-y-3 rounded-xl border border-terracotta/35 bg-cream/70 p-4"
        );
        form.setAttribute("data-reject-form", item.id);
        form.hidden = true;
        form.noValidate = true;

        const fieldWrap = makeEl("div");
        const label = makeEl("label", "form-label");
        label.htmlFor = `reject-reason-${item.id}`;
        label.appendChild(document.createTextNode(state.i18n.rejectForm.reason_label));
        const reqMark = makeEl("span", "form-required", "*");
        reqMark.setAttribute("aria-hidden", "true");
        label.appendChild(reqMark);
        fieldWrap.appendChild(label);

        const textarea = makeEl("textarea", "form-input");
        textarea.id = `reject-reason-${item.id}`;
        textarea.name = "reason";
        textarea.rows = 3;
        textarea.required = true;
        textarea.minLength = 5;
        textarea.placeholder = state.i18n.rejectForm.reason_placeholder;
        fieldWrap.appendChild(textarea);

        fieldWrap.appendChild(
          makeEl("p", "mt-1 text-xs text-ink-muted", state.i18n.rejectForm.reason_hint)
        );
        const errEl = makeEl("p", "form-error");
        errEl.setAttribute("data-reject-error", item.id);
        errEl.hidden = true;
        fieldWrap.appendChild(errEl);
        form.appendChild(fieldWrap);

        const submitRow = makeEl("div", "flex flex-wrap items-center gap-3");
        const submitBtn = makeEl(
          "button",
          "btn-danger-outline",
          state.i18n.actions.confirm_reject
        );
        submitBtn.type = "submit";
        submitBtn.setAttribute("data-reject-submit", item.id);
        submitRow.appendChild(submitBtn);

        const cancelBtn = makeEl("button", "btn-secondary", state.i18n.actions.cancel_reject);
        cancelBtn.type = "button";
        cancelBtn.setAttribute("data-reject-cancel", item.id);
        submitRow.appendChild(cancelBtn);
        form.appendChild(submitRow);

        actionWrap.appendChild(form);
        card.appendChild(actionWrap);
      } else if (item.reviewed_at) {
        const reviewedText =
          item.reviewed_at_display || formatDateDisplay(item.reviewed_at, state.lang);
        card.appendChild(
          makeEl(
            "div",
            "border-t border-clay-border/80 pt-3 text-xs text-ink-muted",
            `${state.i18n.fields.reviewed_at}: ${reviewedText}`
          )
        );
      }

      listEl.appendChild(card);
    });
  }

  function renderLightbox() {
    if (!lightboxEl || !lightboxImg || !lightboxCaption || !lightboxCounter) {
      return;
    }
    const { items, index } = state.lightbox;
    if (!items.length) {
      return;
    }
    const active = items[index];
    lightboxImg.src = active.largeUrl;
    lightboxImg.alt = active.caption;
    lightboxCaption.textContent = active.caption;
    lightboxCounter.textContent = `${index + 1} / ${items.length}`;
    if (lightboxPrev) {
      lightboxPrev.disabled = items.length <= 1;
    }
    if (lightboxNext) {
      lightboxNext.disabled = items.length <= 1;
    }
  }

  function openLightbox(appId, group, startIndex, triggerEl) {
    if (!lightboxEl) {
      return;
    }
    const item = state.items.find((entry) => entry.id === appId);
    if (!item) {
      return;
    }
    const rawList =
      group === "certificate" ? item.certificate_media || [] : item.workshop_media || [];
    if (!rawList.length) {
      return;
    }
    const groupLabel =
      group === "certificate"
        ? state.i18n.lightbox.caption_certificate
        : state.i18n.lightbox.caption_workshop;
    const workshopTitle = localizedValue(item, "name", state.lang);
    state.lightbox.items = rawList.map((media) => ({
      largeUrl: media.large_url,
      caption: `${groupLabel} · ${workshopTitle}`,
    }));
    state.lightbox.index = Math.max(0, Math.min(startIndex, rawList.length - 1));
    state.lightbox.lastFocus = triggerEl;
    renderLightbox();
    lightboxEl.hidden = false;
    if (lightboxClose) {
      lightboxClose.focus();
    }
  }

  function closeLightbox() {
    if (!lightboxEl || lightboxEl.hidden) {
      return;
    }
    lightboxEl.hidden = true;
    if (lightboxImg) {
      lightboxImg.src = "";
    }
    if (state.lightbox.lastFocus instanceof HTMLElement) {
      state.lightbox.lastFocus.focus();
    }
    state.lightbox.lastFocus = null;
  }

  function stepLightbox(delta) {
    const total = state.lightbox.items.length;
    if (total <= 1) {
      return;
    }
    state.lightbox.index = (state.lightbox.index + delta + total) % total;
    renderLightbox();
  }

  async function loadTab(statusKey) {
    showBanner("", false);
    state.status = statusKey;
    updateTabsAndCounts();
    try {
      const response = await apiFetch(
        `/api/admin/workshop-applications?status=${encodeURIComponent(statusKey)}`
      );
      state.items = Array.isArray(response.data) ? response.data : [];
      if (response.meta && response.meta.counts) {
        state.counts = response.meta.counts;
      }
      updateTabsAndCounts();
      renderApplications();
    } catch (error) {
      const message =
        error instanceof ApiClientError && error.message
          ? error.message
          : state.i18n.messages.load_failed;
      showBanner(message, true);
    }
  }

  function applyUpdatedResult(resultData, successBannerMessage) {
    if (resultData.counts) {
      state.counts = resultData.counts;
    }
    const updatedApp = resultData.application;
    if (updatedApp) {
      if (state.status === "all") {
        state.items = state.items.map((row) => (row.id === updatedApp.id ? updatedApp : row));
      } else {
        state.items = state.items.filter((row) => row.id !== updatedApp.id);
      }
    }
    updateTabsAndCounts();
    renderApplications();
    showBanner(successBannerMessage, false);
  }

  tabsEl.addEventListener("click", (event) => {
    const target = event.target instanceof Element ? event.target.closest("[data-status-tab]") : null;
    if (!target) {
      return;
    }
    const nextStatus = target.getAttribute("data-status-tab");
    if (nextStatus) {
      void loadTab(nextStatus);
    }
  });

  listEl.addEventListener("click", async (event) => {
    const el = event.target instanceof Element ? event.target : null;
    if (!el) {
      return;
    }

    const lightboxBtn = el.closest("[data-lightbox-open]");
    if (lightboxBtn) {
      const appId = lightboxBtn.getAttribute("data-app-id") || "";
      const group = lightboxBtn.getAttribute("data-media-group") || "workshop";
      const idx = Number.parseInt(lightboxBtn.getAttribute("data-media-index") || "0", 10);
      openLightbox(appId, group, Number.isNaN(idx) ? 0 : idx, lightboxBtn);
      return;
    }

    const rejectToggle = el.closest("[data-reject-toggle]");
    if (rejectToggle) {
      const appId = rejectToggle.getAttribute("data-reject-toggle");
      const form = listEl.querySelector(`[data-reject-form="${appId}"]`);
      if (form) {
        const nextHidden = !form.hidden;
        form.hidden = nextHidden;
        rejectToggle.setAttribute("aria-expanded", String(!nextHidden));
        if (!nextHidden) {
          const input = form.querySelector("textarea[name='reason']");
          if (input instanceof HTMLTextAreaElement) {
            input.focus();
          }
        }
      }
      return;
    }

    const rejectCancel = el.closest("[data-reject-cancel]");
    if (rejectCancel) {
      const appId = rejectCancel.getAttribute("data-reject-cancel");
      const form = listEl.querySelector(`[data-reject-form="${appId}"]`);
      const toggleBtn = listEl.querySelector(`[data-reject-toggle="${appId}"]`);
      if (form) {
        form.hidden = true;
      }
      if (toggleBtn) {
        toggleBtn.setAttribute("aria-expanded", "false");
      }
      return;
    }

    const approveBtn = el.closest("[data-approve-btn]");
    if (approveBtn instanceof HTMLButtonElement) {
      const appId = approveBtn.getAttribute("data-approve-btn");
      if (!appId) {
        return;
      }
      showBanner("", false);
      approveBtn.disabled = true;
      approveBtn.textContent = state.i18n.actions.approving;
      try {
        const response = await apiFetch(
          `/api/admin/workshop-applications/${encodeURIComponent(appId)}/approve`,
          { method: "POST" }
        );
        const resultData = response.data || {};
        const appCode = resultData.application ? resultData.application.application_code : "";
        const workshopSlug = resultData.workshop ? `/xuong/${resultData.workshop.slug}` : "";
        const msg = formatMessage(state.i18n.messages.approved_success, {
          code: appCode,
          slug: workshopSlug,
        });
        applyUpdatedResult(resultData, msg);
      } catch (error) {
        approveBtn.disabled = false;
        approveBtn.textContent = state.i18n.actions.approve;
        const msg =
          error instanceof ApiClientError && error.message
            ? error.message
            : state.i18n.messages.review_failed;
        showBanner(msg, true);
      }
    }
  });

  listEl.addEventListener("submit", async (event) => {
    const form = event.target instanceof HTMLFormElement ? event.target : null;
    if (!form || !form.hasAttribute("data-reject-form")) {
      return;
    }
    event.preventDefault();
    const appId = form.getAttribute("data-reject-form") || "";
    const textarea = form.querySelector("textarea[name='reason']");
    const errorEl = form.querySelector(`[data-reject-error="${appId}"]`);
    const submitBtn = form.querySelector(`[data-reject-submit="${appId}"]`);
    const rawReason = textarea instanceof HTMLTextAreaElement ? textarea.value : "";
    const trimmedReason = rawReason.replace(/\s+/g, " ").trim();

    if (errorEl) {
      errorEl.hidden = true;
      errorEl.textContent = "";
    }
    if (textarea instanceof HTMLTextAreaElement) {
      textarea.classList.remove("form-input-error");
    }

    if (trimmedReason.length < 5) {
      if (textarea instanceof HTMLTextAreaElement) {
        textarea.classList.add("form-input-error");
        textarea.focus();
      }
      if (errorEl) {
        errorEl.textContent = state.i18n.errors.reason_invalid;
        errorEl.hidden = false;
      }
      return;
    }

    if (submitBtn instanceof HTMLButtonElement) {
      submitBtn.disabled = true;
      submitBtn.textContent = state.i18n.actions.rejecting;
    }
    showBanner("", false);

    try {
      const response = await apiFetch(
        `/api/admin/workshop-applications/${encodeURIComponent(appId)}/reject`,
        {
          method: "POST",
          body: { reason: trimmedReason },
        }
      );
      const resultData = response.data || {};
      const appCode = resultData.application ? resultData.application.application_code : "";
      const msg = formatMessage(state.i18n.messages.rejected_success, { code: appCode });
      applyUpdatedResult(resultData, msg);
    } catch (error) {
      if (submitBtn instanceof HTMLButtonElement) {
        submitBtn.disabled = false;
        submitBtn.textContent = state.i18n.actions.confirm_reject;
      }
      if (error instanceof ApiClientError && error.fieldErrors && error.fieldErrors.reason) {
        if (textarea instanceof HTMLTextAreaElement) {
          textarea.classList.add("form-input-error");
        }
        if (errorEl) {
          errorEl.textContent = error.fieldErrors.reason;
          errorEl.hidden = false;
        }
        return;
      }
      const msg =
        error instanceof ApiClientError && error.message
          ? error.message
          : state.i18n.messages.review_failed;
      showBanner(msg, true);
    }
  });

  if (lightboxClose) {
    lightboxClose.addEventListener("click", closeLightbox);
  }
  if (lightboxPrev) {
    lightboxPrev.addEventListener("click", () => stepLightbox(-1));
  }
  if (lightboxNext) {
    lightboxNext.addEventListener("click", () => stepLightbox(1));
  }
  if (lightboxEl) {
    lightboxEl.addEventListener("click", (event) => {
      if (event.target === lightboxEl) {
        closeLightbox();
      }
    });
  }
  document.addEventListener("keydown", (event) => {
    if (!lightboxEl || lightboxEl.hidden) {
      return;
    }
    if (event.key === "Escape") {
      closeLightbox();
    } else if (event.key === "ArrowLeft") {
      stepLightbox(-1);
    } else if (event.key === "ArrowRight") {
      stepLightbox(1);
    }
  });
}

initAdminWorkshopReview();
