/**
 * Admin household workshop management controller (/quan-tri/ho-gia-dinh).
 * Handles search/status filtering, direct workshop provisioning with one-time credential
 * handover copy, and no-reload lock/unlock mutations with instant session revocation.
 */

import { ApiClientError, apiFetch } from "./api.js";

function readBootstrapData() {
  const el = document.getElementById("admin-workshops-bootstrap");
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

function buildDlCell(label, value, extraClass = "", valueClass = "mt-0.5 text-ink break-words") {
  const cell = makeEl("div", `min-w-0 ${extraClass}`.trim());
  cell.appendChild(
    makeEl("dt", "text-xs font-semibold uppercase tracking-wide text-ink-muted", label)
  );
  cell.appendChild(makeEl("dd", valueClass, value));
  return cell;
}

function renderBadges(item, i18n) {
  const row = makeEl("div", "flex flex-wrap items-center gap-2");
  if (item.is_active) {
    row.appendChild(
      makeEl(
        "span",
        "inline-flex items-center rounded-full bg-cobalt-soft px-2.5 py-0.5 text-xs font-semibold text-cobalt",
        i18n.statusLabels.active
      )
    );
  } else {
    row.appendChild(
      makeEl(
        "span",
        "inline-flex items-center rounded-full bg-terracotta-soft px-2.5 py-0.5 text-xs font-semibold text-terracotta",
        i18n.statusLabels.locked
      )
    );
  }

  if (item.is_verified) {
    row.appendChild(
      makeEl(
        "span",
        "inline-flex items-center rounded-full border border-cobalt/30 bg-cobalt-soft/60 px-2.5 py-0.5 text-xs font-semibold text-cobalt",
        i18n.badges.verified
      )
    );
  }

  const originText = item.application_id ? i18n.originLabels.application : i18n.originLabels.direct;
  row.appendChild(
    makeEl(
      "span",
      "inline-flex items-center rounded-full border border-clay-border bg-cream px-2.5 py-0.5 text-xs font-medium text-ink-muted",
      originText
    )
  );
  return row;
}

function renderWorkshopCard(item, lang, i18n, handlers) {
  const card = makeEl("article", "surface-card space-y-4 p-5 sm:p-6");
  card.dataset.workshopCard = item.id;

  const header = makeEl(
    "div",
    "flex flex-col gap-3 border-b border-clay-border pb-4 sm:flex-row sm:items-start sm:justify-between"
  );
  const headerLeft = makeEl("div", "min-w-0 space-y-1.5");
  headerLeft.appendChild(renderBadges(item, i18n));
  headerLeft.appendChild(
    makeEl(
      "h2",
      "font-display text-xl font-bold text-cobalt break-words",
      localizedValue(item, "name", lang)
    )
  );
  const createdDisplay = item.created_at_display || formatDateDisplay(item.created_at, lang);
  const headerRight = makeEl(
    "p",
    "shrink-0 text-xs text-ink-muted",
    `${i18n.fields.created_at}: ${createdDisplay}`
  );
  header.appendChild(headerLeft);
  header.appendChild(headerRight);
  card.appendChild(header);

  const grid = makeEl("dl", "grid gap-3 text-sm sm:grid-cols-2 lg:grid-cols-3");
  grid.appendChild(
    buildDlCell(
      i18n.fields.artisan,
      item.artisan_name,
      "",
      "mt-0.5 font-medium text-ink break-words"
    )
  );
  grid.appendChild(buildDlCell(i18n.fields.email, item.owner_email, "", "mt-0.5 text-ink break-all"));
  grid.appendChild(buildDlCell(i18n.fields.phone, item.phone, "", "mt-0.5 text-ink"));
  grid.appendChild(
    buildDlCell(i18n.fields.address, localizedValue(item, "address", lang), "sm:col-span-2")
  );
  grid.appendChild(
    buildDlCell(i18n.fields.slug, `/xuong/${item.slug}`, "", "mt-0.5 font-mono text-xs text-ink break-all")
  );
  card.appendChild(grid);

  if (!item.is_active) {
    const lockAlert = makeEl("div", "alert-error space-y-1");
    if (item.locked_at) {
      const lockedDisplay = item.locked_at_display || formatDateDisplay(item.locked_at, lang);
      lockAlert.appendChild(
        makeEl(
          "p",
          "text-xs font-semibold uppercase tracking-wide",
          `${i18n.fields.locked_at}: ${lockedDisplay}`
        )
      );
    }
    if (item.locked_reason) {
      lockAlert.appendChild(
        makeEl("p", "text-pretty", `${i18n.fields.locked_reason}: ${item.locked_reason}`)
      );
    }
    if (lockAlert.childNodes.length > 0) {
      card.appendChild(lockAlert);
    }
  }

  const footer = makeEl("div", "border-t border-clay-border pt-4");
  if (item.is_active) {
    const wrapper = makeEl("div", "space-y-3");
    const toggleBtn = makeEl("button", "btn-danger-outline cursor-pointer", i18n.actions.lock_toggle);
    toggleBtn.type = "button";
    toggleBtn.dataset.lockToggle = item.id;
    toggleBtn.setAttribute("aria-expanded", "false");

    const lockForm = makeEl(
      "form",
      "space-y-3 rounded-xl border border-terracotta/35 bg-cream/70 p-4"
    );
    lockForm.dataset.lockForm = item.id;
    lockForm.hidden = true;
    lockForm.noValidate = true;

    const fieldDiv = makeEl("div");
    const label = makeEl("label", "form-label", i18n.lockForm.reason_label);
    const inputId = `lock-reason-${item.id}`;
    label.setAttribute("for", inputId);

    const textarea = makeEl("textarea", "form-input");
    textarea.id = inputId;
    textarea.name = "reason";
    textarea.rows = 2;
    textarea.maxLength = 255;
    textarea.placeholder = i18n.lockForm.reason_placeholder;

    const hint = makeEl("p", "mt-1 text-xs text-ink-muted", i18n.lockForm.reason_hint);
    const errorEl = makeEl("p", "form-error");
    errorEl.dataset.lockError = item.id;
    errorEl.hidden = true;

    fieldDiv.appendChild(label);
    fieldDiv.appendChild(textarea);
    fieldDiv.appendChild(hint);
    fieldDiv.appendChild(errorEl);

    const actionsRow = makeEl("div", "flex flex-wrap items-center gap-3");
    const submitBtn = makeEl("button", "btn-danger-outline cursor-pointer", i18n.actions.confirm_lock);
    submitBtn.type = "submit";
    submitBtn.dataset.lockSubmit = item.id;

    const cancelBtn = makeEl("button", "btn-secondary cursor-pointer", i18n.actions.cancel_lock);
    cancelBtn.type = "button";
    cancelBtn.dataset.lockCancel = item.id;

    actionsRow.appendChild(submitBtn);
    actionsRow.appendChild(cancelBtn);

    lockForm.appendChild(fieldDiv);
    lockForm.appendChild(actionsRow);

    toggleBtn.addEventListener("click", () => {
      const nextHidden = !lockForm.hidden;
      lockForm.hidden = nextHidden;
      toggleBtn.setAttribute("aria-expanded", nextHidden ? "false" : "true");
      if (!nextHidden) {
        textarea.focus();
      }
    });

    cancelBtn.addEventListener("click", () => {
      lockForm.hidden = true;
      toggleBtn.setAttribute("aria-expanded", "false");
      errorEl.hidden = true;
      errorEl.textContent = "";
    });

    lockForm.addEventListener("submit", (event) => {
      event.preventDefault();
      handlers.onLock(item.id, textarea.value, errorEl, submitBtn);
    });

    wrapper.appendChild(toggleBtn);
    wrapper.appendChild(lockForm);
    footer.appendChild(wrapper);
  } else {
    const unlockBtn = makeEl("button", "btn-primary cursor-pointer", i18n.actions.unlock);
    unlockBtn.type = "button";
    unlockBtn.dataset.unlockBtn = item.id;
    unlockBtn.addEventListener("click", () => {
      handlers.onUnlock(item.id, unlockBtn);
    });
    footer.appendChild(unlockBtn);
  }

  card.appendChild(footer);
  return card;
}

function initAdminWorkshops() {
  const bootstrap = readBootstrapData();
  if (!bootstrap) {
    return;
  }

  const state = {
    lang: bootstrap.lang || "vi",
    q: bootstrap.q || "",
    status: bootstrap.status || "all",
    counts: bootstrap.counts || { all: 0, active: 0, locked: 0 },
    items: Array.isArray(bootstrap.items) ? bootstrap.items : [],
    i18n: bootstrap.i18n,
    handover: null,
  };

  const listEl = document.getElementById("workshops-list");
  const bannerEl = document.getElementById("admin-workshops-banner");
  const tabsEl = document.getElementById("workshop-status-tabs");
  const searchForm = document.getElementById("workshop-search-form");
  const searchInput = document.getElementById("workshop-search-input");

  const handoverBanner = document.getElementById("handover-banner");
  const handoverEmail = document.getElementById("handover-email");
  const handoverPassword = document.getElementById("handover-password");
  const handoverModeBadge = document.getElementById("handover-mode-badge");
  const handoverCopyBtn = document.getElementById("handover-copy");
  const handoverDismissBtn = document.getElementById("handover-dismiss");

  const openModalBtn = document.getElementById("open-provision-modal");
  const modalEl = document.getElementById("provision-workshop-modal");
  const modalCloseBtn = document.getElementById("provision-modal-close");
  const modalCancelBtn = document.getElementById("provision-modal-cancel");
  const provisionForm = document.getElementById("provision-workshop-form");
  const provisionAlert = document.getElementById("provision-form-alert");
  const provisionSubmitBtn = document.getElementById("provision-submit-btn");

  if (!listEl || !tabsEl || !searchForm || !searchInput || !modalEl || !provisionForm) {
    return;
  }

  function showBanner(message, isError = false) {
    if (!bannerEl) {
      return;
    }
    bannerEl.textContent = message;
    bannerEl.className = isError ? "alert-error text-pretty" : "alert-success text-pretty";
    bannerEl.hidden = false;
  }

  function updateTabCounts() {
    tabsEl.querySelectorAll("[data-status-tab]").forEach((btn) => {
      const tabStatus = btn.getAttribute("data-status-tab");
      const active = tabStatus === state.status;
      btn.setAttribute("aria-selected", active ? "true" : "false");
      btn.className = active
        ? "inline-flex shrink-0 cursor-pointer items-center gap-2 rounded-lg border border-cobalt-action bg-cobalt-action px-3.5 py-2 text-sm font-semibold text-on-cobalt shadow-xs whitespace-nowrap transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-cobalt"
        : "inline-flex shrink-0 cursor-pointer items-center gap-2 rounded-lg border border-clay-border bg-cream/70 px-3.5 py-2 text-sm font-semibold text-ink whitespace-nowrap transition-colors hover:border-cobalt/40 hover:bg-cream-deep focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-cobalt";

      const badge = btn.querySelector("[data-count-badge]");
      if (badge && tabStatus && Object.hasOwn(state.counts, tabStatus)) {
        badge.textContent = String(state.counts[tabStatus]);
        badge.className = active
          ? "inline-flex min-w-6 items-center justify-center rounded-full bg-on-cobalt/20 px-1.5 py-0.5 text-xs font-bold text-on-cobalt"
          : "inline-flex min-w-6 items-center justify-center rounded-full bg-cobalt-soft px-1.5 py-0.5 text-xs font-bold text-cobalt";
      }
    });
  }

  function syncUrl() {
    const url = new URL(window.location.href);
    if (state.q) {
      url.searchParams.set("q", state.q);
    } else {
      url.searchParams.delete("q");
    }
    if (state.status && state.status !== "all") {
      url.searchParams.set("status", state.status);
    } else {
      url.searchParams.delete("status");
    }
    window.history.replaceState({}, "", url.toString());
  }

  function renderList() {
    listEl.replaceChildren();
    if (!state.items.length) {
      const emptyMessage =
        state.i18n.emptyMessages[state.status] || state.i18n.emptyMessages.all;
      listEl.appendChild(
        makeEl("div", "surface-card p-6 text-center text-sm text-ink-muted sm:p-10", emptyMessage)
      );
      return;
    }

    state.items.forEach((item) => {
      listEl.appendChild(
        renderWorkshopCard(item, state.lang, state.i18n, {
          onLock: handleLock,
          onUnlock: handleUnlock,
        })
      );
    });
  }

  async function refreshWorkshops() {
    const params = new URLSearchParams();
    params.set("status", state.status);
    if (state.q) {
      params.set("q", state.q);
    }
    try {
      const resp = await apiFetch(`/api/admin/workshops?${params.toString()}`);
      state.items = Array.isArray(resp.data) ? resp.data : [];
      if (resp.meta && resp.meta.counts) {
        state.counts = resp.meta.counts;
      }
      updateTabCounts();
      renderList();
      syncUrl();
    } catch (error) {
      const message =
        error instanceof ApiClientError && error.message
          ? error.message
          : state.i18n.messages.load_failed;
      showBanner(message, true);
    }
  }

  async function handleLock(workshopId, reason, errorEl, submitBtn) {
    if (submitBtn.disabled) {
      return;
    }
    errorEl.hidden = true;
    errorEl.textContent = "";
    submitBtn.disabled = true;
    submitBtn.textContent = state.i18n.actions.locking;

    try {
      const cleanedReason = reason.trim();
      const body = cleanedReason ? { reason: cleanedReason } : {};
      const resp = await apiFetch(`/api/admin/workshops/${workshopId}/lock`, {
        method: "POST",
        body,
      });
      const result = resp.data;
      if (result.counts) {
        state.counts = result.counts;
      }
      showBanner(
        formatMessage(state.i18n.messages.lock_success, {
          slug: result.workshop.slug,
          revoked: result.revoked_sessions ?? 0,
        }),
        false
      );
      await refreshWorkshops();
    } catch (error) {
      if (error instanceof ApiClientError && error.fieldErrors && error.fieldErrors.reason) {
        errorEl.textContent = error.fieldErrors.reason;
        errorEl.hidden = false;
      } else {
        showBanner(
          error instanceof ApiClientError && error.message
            ? error.message
            : state.i18n.messages.action_failed,
          true
        );
      }
    } finally {
      submitBtn.disabled = false;
      submitBtn.textContent = state.i18n.actions.confirm_lock;
    }
  }

  async function handleUnlock(workshopId, unlockBtn) {
    if (unlockBtn.disabled) {
      return;
    }
    unlockBtn.disabled = true;
    unlockBtn.textContent = state.i18n.actions.unlocking;

    try {
      const resp = await apiFetch(`/api/admin/workshops/${workshopId}/unlock`, {
        method: "POST",
      });
      const result = resp.data;
      if (result.counts) {
        state.counts = result.counts;
      }
      showBanner(
        formatMessage(state.i18n.messages.unlock_success, {
          slug: result.workshop.slug,
        }),
        false
      );
      await refreshWorkshops();
    } catch (error) {
      showBanner(
        error instanceof ApiClientError && error.message
          ? error.message
          : state.i18n.messages.action_failed,
        true
      );
    } finally {
      unlockBtn.disabled = false;
      unlockBtn.textContent = state.i18n.actions.unlock;
    }
  }

  function clearProvisionErrors() {
    if (provisionAlert) {
      provisionAlert.hidden = true;
      provisionAlert.textContent = "";
    }
    provisionForm.querySelectorAll("[data-prov-error]").forEach((el) => {
      el.hidden = true;
      el.textContent = "";
    });
    provisionForm.querySelectorAll(".form-input-error").forEach((el) => {
      el.classList.remove("form-input-error");
    });
  }

  function openProvisionModal() {
    clearProvisionErrors();
    modalEl.hidden = false;
    const firstInput = document.getElementById("prov-artisan-name");
    if (firstInput) {
      firstInput.focus();
    }
  }

  function closeProvisionModal() {
    modalEl.hidden = true;
  }

  function showHandoverBanner(account) {
    if (!handoverBanner || !handoverEmail || !handoverPassword) {
      return;
    }
    state.handover = account;
    handoverEmail.textContent = account.email;
    handoverPassword.textContent = account.initial_password;
    if (handoverModeBadge) {
      handoverModeBadge.textContent = account.password_auto_generated
        ? state.i18n.handover.auto_badge
        : state.i18n.handover.custom_badge;
    }
    if (handoverCopyBtn) {
      handoverCopyBtn.textContent = state.i18n.actions.copy_credentials;
    }
    handoverBanner.hidden = false;
    handoverBanner.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }

  if (openModalBtn) {
    openModalBtn.addEventListener("click", openProvisionModal);
  }
  if (modalCloseBtn) {
    modalCloseBtn.addEventListener("click", closeProvisionModal);
  }
  if (modalCancelBtn) {
    modalCancelBtn.addEventListener("click", closeProvisionModal);
  }
  modalEl.addEventListener("click", (event) => {
    if (event.target === modalEl) {
      closeProvisionModal();
    }
  });
  document.addEventListener("keydown", (event) => {
    if (!modalEl.hidden && event.key === "Escape") {
      closeProvisionModal();
    }
  });

  if (handoverDismissBtn && handoverBanner) {
    handoverDismissBtn.addEventListener("click", () => {
      handoverBanner.hidden = true;
      state.handover = null;
    });
  }

  if (handoverCopyBtn) {
    handoverCopyBtn.addEventListener("click", async () => {
      if (!state.handover) {
        return;
      }
      const text = `Email: ${state.handover.email}\nPassword: ${state.handover.initial_password}`;
      let copied = false;
      try {
        if (navigator.clipboard && navigator.clipboard.writeText) {
          await navigator.clipboard.writeText(text);
          copied = true;
        }
      } catch {
        copied = false;
      }
      if (!copied && document.execCommand) {
        const helper = document.createElement("textarea");
        helper.value = text;
        helper.setAttribute("readonly", "");
        helper.className = "fixed -left-[9999px] opacity-0";
        document.body.appendChild(helper);
        helper.select();
        try {
          copied = document.execCommand("copy");
        } catch {
          copied = false;
        } finally {
          helper.remove();
        }
      }
      handoverCopyBtn.textContent = copied
        ? state.i18n.actions.copied
        : state.i18n.actions.copy_credentials;
    });
  }

  tabsEl.addEventListener("click", (event) => {
    const tab = event.target.closest("[data-status-tab]");
    if (!tab) {
      return;
    }
    const nextStatus = tab.getAttribute("data-status-tab") || "all";
    if (nextStatus === state.status) {
      return;
    }
    state.status = nextStatus;
    refreshWorkshops();
  });

  let searchTimer = null;
  searchInput.addEventListener("input", () => {
    if (searchTimer) {
      window.clearTimeout(searchTimer);
    }
    searchTimer = window.setTimeout(() => {
      state.q = searchInput.value.trim();
      refreshWorkshops();
    }, 250);
  });

  searchForm.addEventListener("submit", (event) => {
    event.preventDefault();
    if (searchTimer) {
      window.clearTimeout(searchTimer);
    }
    state.q = searchInput.value.trim();
    refreshWorkshops();
  });

  provisionForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (!provisionSubmitBtn || provisionSubmitBtn.disabled) {
      return;
    }
    clearProvisionErrors();
    provisionSubmitBtn.disabled = true;
    provisionSubmitBtn.textContent = state.i18n.provision.submitting;

    const formData = new FormData(provisionForm);
    const initialPasswordRaw = String(formData.get("initial_password") || "");
    const payload = {
      artisan_name: String(formData.get("artisan_name") || ""),
      email: String(formData.get("email") || ""),
      phone: String(formData.get("phone") || ""),
      name_vi: String(formData.get("name_vi") || ""),
      name_en: String(formData.get("name_en") || "").trim() || null,
      address_vi: String(formData.get("address_vi") || ""),
      opening_hours: String(formData.get("opening_hours") || ""),
      history_vi: String(formData.get("history_vi") || ""),
      has_experience: Boolean(document.getElementById("prov-has-experience")?.checked),
      initial_password: initialPasswordRaw.trim() ? initialPasswordRaw : null,
    };

    try {
      const resp = await apiFetch("/api/admin/workshops", {
        method: "POST",
        body: payload,
      });
      const result = resp.data;
      if (result.counts) {
        state.counts = result.counts;
      }
      provisionForm.reset();
      closeProvisionModal();
      showHandoverBanner(result.account);
      showBanner(
        formatMessage(state.i18n.messages.provision_success, {
          email: result.account.email,
          slug: result.workshop.slug,
        }),
        false
      );
      await refreshWorkshops();
    } catch (error) {
      if (error instanceof ApiClientError) {
        if (error.fieldErrors) {
          Object.entries(error.fieldErrors).forEach(([field, msg]) => {
            const errEl = provisionForm.querySelector(`[data-prov-error="${field}"]`);
            if (errEl) {
              errEl.textContent = msg;
              errEl.hidden = false;
            }
            const inputEl = provisionForm.querySelector(`[name="${field}"]`);
            if (inputEl) {
              inputEl.classList.add("form-input-error");
            }
          });
        }
        if (provisionAlert && error.message) {
          provisionAlert.textContent = error.message;
          provisionAlert.hidden = false;
        }
      } else if (provisionAlert) {
        provisionAlert.textContent = state.i18n.messages.action_failed;
        provisionAlert.hidden = false;
      }
    } finally {
      provisionSubmitBtn.disabled = false;
      provisionSubmitBtn.textContent = state.i18n.provision.submit;
    }
  });

  // Wire initial SSR cards with the same lock/unlock behavior before first async refresh.
  state.items.forEach((item) => {
    const card = listEl.querySelector(`[data-workshop-card="${item.id}"]`);
    if (!card) {
      return;
    }
    const freshCard = renderWorkshopCard(item, state.lang, state.i18n, {
      onLock: handleLock,
      onUnlock: handleUnlock,
    });
    card.replaceWith(freshCard);
  });
}

initAdminWorkshops();
