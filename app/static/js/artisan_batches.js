/**
 * Artisan Workspace production batch & chronological milestone manager (/nghe-nhan/lo-san-xuat).
 * Performs CRUD, milestone reordering, WebP uploads, and live timeline preview via apiFetch
 * using XSS-safe DOM node creation (textContent only, zero innerHTML).
 */

import { ApiClientError, apiFetch } from "./api.js";

function isSafeUrl(url) {
  return (
    typeof url === "string" &&
    url.startsWith("/") &&
    !url.startsWith("//") &&
    !url.startsWith("/\\")
  );
}

function readBootstrap() {
  const el = document.getElementById("artisan-batches-bootstrap");
  if (!el) {
    return null;
  }
  try {
    return JSON.parse(el.textContent || "{}");
  } catch {
    return null;
  }
}

function renderSingleMediaPreview(container, asset, removeLabel, onRemove) {
  if (!(container instanceof HTMLElement)) {
    return;
  }
  container.replaceChildren();
  if (!asset || !isSafeUrl(asset.thumb_url)) {
    return;
  }
  const card = document.createElement("div");
  card.className = "flex items-center gap-3 rounded-xl border border-clay-border bg-surface p-2.5";

  const img = document.createElement("img");
  img.src = asset.thumb_url;
  img.alt = "";
  img.className = "h-14 w-14 shrink-0 rounded-lg border border-clay-border object-cover";

  const removeBtn = document.createElement("button");
  removeBtn.type = "button";
  removeBtn.className = "btn-danger-outline ml-auto px-3 py-1.5 text-xs";
  removeBtn.textContent = removeLabel;
  removeBtn.addEventListener("click", onRemove);

  card.append(img, removeBtn);
  container.appendChild(card);
}

function initArtisanBatches() {
  const bootstrap = readBootstrap();
  const batchForm = document.querySelector("[data-artisan-batch-form]");
  const batchListEl = document.querySelector("[data-artisan-batch-list]");
  if (!bootstrap || !(batchForm instanceof HTMLFormElement) || !(batchListEl instanceof HTMLElement)) {
    return;
  }

  const i18n = bootstrap.i18n || {};
  const publicBaseUrl = typeof bootstrap.public_base_url === "string" ? bootstrap.public_base_url : "";
  const statusLabels = i18n.statuses || {};
  const batchTypeLabels = i18n.batch_types || {};
  const actionsI18n = i18n.actions || {};
  const messagesI18n = i18n.messages || {};
  const milestonesI18n = i18n.milestones || {};
  const qrI18n = i18n.qr || {};

  const printSheet = document.querySelector("[data-batch-print-sheet]");
  const printCodeEl = document.querySelector("[data-print-code]");
  const printTitleEl = document.querySelector("[data-print-title]");
  const printQrImg = document.querySelector("[data-print-qr-img]");
  const printUrlEl = document.querySelector("[data-print-url]");
  const printQtyEl = document.querySelector("[data-print-quantity]");
  const printProductsRow = document.querySelector("[data-print-products-row]");
  const printProductsEl = document.querySelector("[data-print-products]");
  const printDownloadLink = document.querySelector("[data-print-download-link]");
  const printTriggerBtn = document.querySelector("[data-print-trigger]");
  const printCloseBtn = document.querySelector("[data-print-close]");

  let batches = Array.isArray(bootstrap.batches) ? [...bootstrap.batches] : [];
  let editingBatchId = null;
  let heroMedia = null;
  let selectedBatchId = batches[0] ? batches[0].id : null;
  let editingMilestoneId = null;
  let milestoneMedia = null;
  let isReordering = false;

  const successEl = document.querySelector("[data-batches-success]");
  const alertEl = document.querySelector("[data-batches-alert]");
  const countBadge = document.querySelector("[data-batches-count-badge]");
  const formHeading = document.querySelector("[data-batch-form-heading]");
  const cancelEditBtn = document.querySelector("[data-batch-cancel-edit]");
  const newBatchBtn = document.querySelector("[data-batch-new-trigger]");
  const batchSubmitBtn = batchForm.querySelector("[data-batch-submit]");
  const heroUploader = batchForm.querySelector('[data-uploader-group="batch-hero"]');
  const heroPreviewEl = batchForm.querySelector("[data-hero-media-preview]");

  const milestonesPanel = document.querySelector("[data-milestones-panel]");
  const activeBatchCodeEl = document.querySelector("[data-active-batch-code]");
  const activeBatchTitleEl = document.querySelector("[data-active-batch-title]");
  const milestonesCountBadge = document.querySelector("[data-milestones-count-badge]");
  const timelineEl = document.querySelector("[data-milestones-timeline]");
  const msForm = document.querySelector("[data-milestone-form]");
  const msHeading = document.querySelector("[data-milestone-form-heading]");
  const msCancelEditBtn = document.querySelector("[data-milestone-cancel-edit]");
  const msSubmitBtn = msForm instanceof HTMLFormElement ? msForm.querySelector("[data-milestone-submit]") : null;
  const msUploader = msForm instanceof HTMLFormElement ? msForm.querySelector('[data-uploader-group="milestone-photo"]') : null;
  const msPhotoPreviewEl = msForm instanceof HTMLFormElement ? msForm.querySelector("[data-milestone-photo-preview]") : null;

  const tabs = Array.from(batchForm.querySelectorAll("[data-batch-lang-tab]"));
  const panels = Array.from(batchForm.querySelectorAll("[data-batch-lang-panel]"));

  function setActiveTab(code) {
    tabs.forEach((tab) => {
      const active = tab.getAttribute("data-batch-lang-tab") === code;
      tab.setAttribute("aria-selected", String(active));
      tab.classList.toggle("border-cobalt-action", active);
      tab.classList.toggle("bg-cobalt-action", active);
      tab.classList.toggle("text-on-cobalt", active);
      tab.classList.toggle("border-clay-border", !active);
      tab.classList.toggle("bg-cream/70", !active);
      tab.classList.toggle("text-ink", !active);
    });
    panels.forEach((panel) => {
      panel.hidden = panel.getAttribute("data-batch-lang-panel") !== code;
    });
  }

  tabs.forEach((tab) => {
    tab.addEventListener("click", () => {
      const code = tab.getAttribute("data-batch-lang-tab");
      if (code) setActiveTab(code);
    });
  });

  function showBanner(el, message) {
    if (!(el instanceof HTMLElement)) return;
    el.textContent = message || "";
    el.hidden = !message;
  }

  function clearErrors(formEl, attrName) {
    formEl.querySelectorAll(`[${attrName}]`).forEach((el) => {
      el.textContent = "";
      el.hidden = true;
    });
    formEl.querySelectorAll(".form-input-error").forEach((el) => {
      el.classList.remove("form-input-error");
    });
  }

  function setFieldError(formEl, attrName, field, message) {
    const safeField = typeof CSS !== "undefined" && CSS.escape ? CSS.escape(field) : field;
    const errEl = formEl.querySelector(`[${attrName}="${safeField}"]`);
    const input = formEl.querySelector(`[name="${safeField}"]`);
    if (errEl instanceof HTMLElement) {
      errEl.textContent = message || "";
      errEl.hidden = !message;
    }
    if (input instanceof HTMLElement) {
      input.classList.toggle("form-input-error", Boolean(message));
    }
  }

  function sortMilestones(batch) {
    if (!batch || !Array.isArray(batch.milestones)) return;
    batch.milestones.sort((a, b) => {
      const orderDiff = (Number(a.sort_order) || 0) - (Number(b.sort_order) || 0);
      if (orderDiff !== 0) return orderDiff;
      const dateDiff = String(a.milestone_date || "").localeCompare(String(b.milestone_date || ""));
      if (dateDiff !== 0) return dateDiff;
      return String(a.created_at || "").localeCompare(String(b.created_at || ""));
    });
  }

  function syncHeroMedia() {
    renderSingleMediaPreview(
      heroPreviewEl,
      heroMedia,
      actionsI18n.remove_photo || "Remove",
      () => {
        heroMedia = null;
        syncHeroMedia();
      },
    );
  }

  function syncMilestoneMedia() {
    renderSingleMediaPreview(
      msPhotoPreviewEl,
      milestoneMedia,
      actionsI18n.remove_photo || "Remove",
      () => {
        milestoneMedia = null;
        syncMilestoneMedia();
      },
    );
  }

  if (heroUploader instanceof HTMLElement) {
    heroUploader.addEventListener("media:uploaded", (event) => {
      const uploaded = Array.isArray(event.detail?.assets) ? event.detail.assets : [];
      if (uploaded[0] && uploaded[0].id) {
        heroMedia = uploaded[0];
        syncHeroMedia();
      }
    });
  }

  if (msUploader instanceof HTMLElement) {
    msUploader.addEventListener("media:uploaded", (event) => {
      const uploaded = Array.isArray(event.detail?.assets) ? event.detail.assets : [];
      if (uploaded[0] && uploaded[0].id) {
        milestoneMedia = uploaded[0];
        syncMilestoneMedia();
      }
    });
  }

  function getSelectedBatch() {
    return batches.find((b) => b.id === selectedBatchId) || null;
  }

  function formatQrAlt(batchCode) {
    const tpl = i18n.qr_alt_tpl || "QR __CODE__";
    return tpl.replace("__CODE__", () => String(batchCode || ""));
  }

  function resolveBatchQrUrls(batch) {
    const encoded = encodeURIComponent(batch.batch_code || "");
    return {
      qrUrl: isSafeUrl(batch.qr_url) ? batch.qr_url : `/api/batches/${encoded}/qr`,
      qrDownloadUrl: isSafeUrl(batch.qr_download_url)
        ? batch.qr_download_url
        : `/api/batches/${encoded}/qr?download=1`,
      traceUrl: isSafeUrl(batch.trace_url) ? batch.trace_url : `/lo-gom/${encoded}`,
    };
  }

  function closePrintLabel() {
    if (printSheet instanceof HTMLElement) {
      printSheet.hidden = true;
    }
    document.body.classList.remove("vcraft-printing-batch-label");
  }

  function openPrintLabel(batch) {
    if (!(printSheet instanceof HTMLElement)) return;
    const { qrUrl, qrDownloadUrl, traceUrl } = resolveBatchQrUrls(batch);

    if (printCodeEl instanceof HTMLElement) printCodeEl.textContent = batch.batch_code;
    if (printTitleEl instanceof HTMLElement) printTitleEl.textContent = batch.title || batch.title_vi;
    if (printQrImg instanceof HTMLImageElement) {
      printQrImg.src = qrUrl;
      printQrImg.alt = formatQrAlt(batch.batch_code);
    }
    if (printUrlEl instanceof HTMLElement) {
      printUrlEl.textContent = publicBaseUrl ? `${publicBaseUrl}${traceUrl}` : traceUrl;
    }
    if (printQtyEl instanceof HTMLElement) {
      printQtyEl.textContent = `${batch.completed_quantity} / ${batch.quantity}`;
    }
    const productNames = Array.isArray(batch.products)
      ? batch.products.map((p) => p.name || p.name_vi).filter(Boolean)
      : [];
    if (printProductsRow instanceof HTMLElement && printProductsEl instanceof HTMLElement) {
      printProductsRow.hidden = productNames.length === 0;
      printProductsEl.textContent = productNames.join(" · ");
    }
    if (printDownloadLink instanceof HTMLAnchorElement) {
      printDownloadLink.href = qrDownloadUrl;
      printDownloadLink.download = `QR-${batch.batch_code}.png`;
    }

    document.body.classList.add("vcraft-printing-batch-label");
    printSheet.hidden = false;
    if (printTriggerBtn instanceof HTMLElement) {
      printTriggerBtn.focus();
    }
  }

  function updateCountBadge() {
    if (countBadge instanceof HTMLElement) {
      const tpl = i18n.count_badge_tpl || "__COUNT__";
      countBadge.textContent = tpl.replace("__COUNT__", () => String(batches.length));
    }
  }

  function resetBatchForm() {
    editingBatchId = null;
    batchForm.reset();
    const codeInput = batchForm.elements.namedItem("batch_code");
    if (codeInput instanceof HTMLInputElement) {
      codeInput.disabled = false;
    }
    batchForm.querySelectorAll('input[name="product_ids"]').forEach((cb) => {
      if (cb instanceof HTMLInputElement) cb.checked = false;
    });
    heroMedia = null;
    syncHeroMedia();
    clearErrors(batchForm, "data-field-error");
    setActiveTab("vi");
    if (formHeading instanceof HTMLElement) {
      formHeading.textContent = i18n.form?.create_heading || "Create batch";
    }
    if (batchSubmitBtn instanceof HTMLButtonElement) {
      batchSubmitBtn.textContent = actionsI18n.create || "Create";
    }
    if (cancelEditBtn instanceof HTMLElement) cancelEditBtn.hidden = true;
  }

  function populateBatchFormForEdit(batch) {
    editingBatchId = batch.id;
    const setVal = (name, value) => {
      const el = batchForm.elements.namedItem(name);
      if (el instanceof HTMLInputElement || el instanceof HTMLSelectElement) {
        el.value = value ?? "";
      }
    };
    setVal("batch_code", batch.batch_code);
    const codeInput = batchForm.elements.namedItem("batch_code");
    if (codeInput instanceof HTMLInputElement) {
      codeInput.disabled = true;
    }
    setVal("status", batch.status);
    setVal("quantity", String(batch.quantity));
    setVal("completed_quantity", String(batch.completed_quantity));
    setVal("completed_at", batch.completed_at || "");
    setVal("title_vi", batch.title_vi);
    setVal("title_en", batch.title_en || "");

    const linkedSet = new Set((batch.products || []).map((p) => p.id));
    batchForm.querySelectorAll('input[name="product_ids"]').forEach((cb) => {
      if (cb instanceof HTMLInputElement) {
        cb.checked = linkedSet.has(cb.value);
      }
    });
    heroMedia = batch.hero_media || null;
    syncHeroMedia();
    clearErrors(batchForm, "data-field-error");
    if (formHeading instanceof HTMLElement) {
      formHeading.textContent = i18n.form?.edit_heading || "Edit batch";
    }
    if (batchSubmitBtn instanceof HTMLButtonElement) {
      batchSubmitBtn.textContent = actionsI18n.save || "Save";
    }
    if (cancelEditBtn instanceof HTMLElement) cancelEditBtn.hidden = false;
    batchForm.scrollIntoView({ behavior: "smooth", block: "start" });
  }

  function resetMilestoneForm() {
    if (!(msForm instanceof HTMLFormElement)) return;
    editingMilestoneId = null;
    msForm.reset();
    milestoneMedia = null;
    syncMilestoneMedia();
    clearErrors(msForm, "data-ms-field-error");
    if (msHeading instanceof HTMLElement) {
      msHeading.textContent = milestonesI18n.add_heading || "Add milestone";
    }
    if (msSubmitBtn instanceof HTMLButtonElement) {
      msSubmitBtn.textContent = actionsI18n.add_milestone || "Add milestone";
    }
    if (msCancelEditBtn instanceof HTMLElement) msCancelEditBtn.hidden = true;
  }

  function populateMilestoneForEdit(ms) {
    if (!(msForm instanceof HTMLFormElement)) return;
    editingMilestoneId = ms.id;
    const setVal = (name, value) => {
      const el = msForm.elements.namedItem(name);
      if (el instanceof HTMLInputElement || el instanceof HTMLTextAreaElement) {
        el.value = value ?? "";
      }
    };
    setVal("milestone_date", ms.milestone_date || "");
    setVal("title_vi", ms.title_vi || "");
    setVal("title_en", ms.title_en || "");
    setVal("description_vi", ms.description_vi || "");
    setVal("description_en", ms.description_en || "");
    milestoneMedia = ms.media || null;
    syncMilestoneMedia();
    clearErrors(msForm, "data-ms-field-error");
    if (msHeading instanceof HTMLElement) {
      msHeading.textContent = milestonesI18n.edit_heading || "Edit milestone";
    }
    if (msSubmitBtn instanceof HTMLButtonElement) {
      msSubmitBtn.textContent = actionsI18n.save_milestone || "Save milestone";
    }
    if (msCancelEditBtn instanceof HTMLElement) msCancelEditBtn.hidden = false;
  }

  async function refreshBatchesFromServer() {
    try {
      const refreshed = await apiFetch("/api/artisan/batches", { method: "GET" });
      if (Array.isArray(refreshed?.data)) {
        batches = refreshed.data;
        renderBatchList();
        renderMilestonesPanel();
      }
    } catch {
      // Keep current error banner visible without masking the primary error
    }
  }

  async function reorderMilestone(batch, index, delta) {
    if (isReordering) return;
    const targetIdx = index + delta;
    if (targetIdx < 0 || targetIdx >= batch.milestones.length) return;

    const reordered = [...batch.milestones];
    [reordered[index], reordered[targetIdx]] = [reordered[targetIdx], reordered[index]];

    const updates = reordered
      .map((item, nextOrder) => ({ item, nextOrder }))
      .filter(({ item, nextOrder }) => Number(item.sort_order) !== nextOrder);

    isReordering = true;
    renderMilestonesPanel();
    showBanner(alertEl, "");
    try {
      for (const { item, nextOrder } of updates) {
        await apiFetch(`/api/artisan/batches/${batch.id}/milestones/${item.id}`, {
          method: "PATCH",
          body: { sort_order: nextOrder },
        });
      }
      reordered.forEach((item, nextOrder) => {
        item.sort_order = nextOrder;
      });
      batch.milestones = reordered;
      sortMilestones(batch);
    } catch (error) {
      const msg =
        error instanceof ApiClientError && error.message
          ? error.message
          : messagesI18n.action_failed || "Action failed.";
      showBanner(alertEl, msg);
      await refreshBatchesFromServer();
    } finally {
      isReordering = false;
      renderMilestonesPanel();
      renderBatchList();
    }
  }

  function renderMilestonesPanel() {
    if (!(milestonesPanel instanceof HTMLElement) || !(timelineEl instanceof HTMLElement)) {
      return;
    }
    const batch = getSelectedBatch();
    if (!batch) {
      milestonesPanel.hidden = true;
      return;
    }
    milestonesPanel.hidden = false;
    if (activeBatchCodeEl instanceof HTMLElement) {
      activeBatchCodeEl.textContent = batch.batch_code;
    }
    if (activeBatchTitleEl instanceof HTMLElement) {
      activeBatchTitleEl.textContent = batch.title || batch.title_vi;
    }
    const items = Array.isArray(batch.milestones) ? batch.milestones : [];
    if (milestonesCountBadge instanceof HTMLElement) {
      const tpl = i18n.milestone_count_tpl || "__COUNT__";
      milestonesCountBadge.textContent = tpl.replace("__COUNT__", () => String(items.length));
    }

    timelineEl.replaceChildren();
    if (items.length === 0) {
      const emptyLi = document.createElement("li");
      emptyLi.className = "surface-subtle border-dashed p-5 text-sm text-ink-muted";
      emptyLi.textContent = milestonesI18n.empty || "No milestones yet.";
      timelineEl.appendChild(emptyLi);
      return;
    }

    items.forEach((ms, index) => {
      const li = document.createElement("li");
      li.className =
        "relative flex flex-col gap-3 rounded-xl border border-clay-border bg-surface p-4 shadow-xs sm:flex-row sm:items-start";

      const badgeCol = document.createElement("div");
      badgeCol.className = "flex shrink-0 items-center gap-2 sm:flex-col sm:items-start";

      const stepPill = document.createElement("span");
      stepPill.className =
        "inline-flex h-7 w-7 items-center justify-center rounded-full bg-cobalt-action text-xs font-bold text-on-cobalt";
      stepPill.textContent = String(index + 1);

      const dateText = document.createElement("span");
      dateText.className = "text-xs font-semibold text-terracotta";
      dateText.textContent = ms.milestone_date_display || ms.milestone_date;

      badgeCol.append(stepPill, dateText);

      const body = document.createElement("div");
      body.className = "min-w-0 flex-1 space-y-2";

      const titleEl = document.createElement("h4");
      titleEl.className = "font-display text-base font-bold text-ink";
      titleEl.textContent = ms.title || ms.title_vi;

      const descEl = document.createElement("p");
      descEl.className = "whitespace-pre-line text-sm leading-relaxed text-ink-muted";
      descEl.textContent = ms.description || ms.description_vi;

      body.append(titleEl, descEl);

      if (ms.media && isSafeUrl(ms.media.thumb_url)) {
        const img = document.createElement("img");
        img.src = ms.media.thumb_url;
        img.alt = ms.title || ms.title_vi || "";
        img.loading = "lazy";
        img.className = "mt-2 h-24 w-32 rounded-lg border border-clay-border object-cover";
        body.appendChild(img);
      }

      const controls = document.createElement("div");
      controls.className = "flex flex-wrap items-center gap-1.5 pt-2 text-xs";

      const upBtn = document.createElement("button");
      upBtn.type = "button";
      upBtn.disabled = isReordering || index === 0;
      upBtn.setAttribute("aria-label", `${milestonesI18n.move_up || "Up"}: ${ms.title || ms.title_vi}`);
      upBtn.className =
        "cursor-pointer rounded-lg border border-clay-border px-2.5 py-1 font-medium text-ink-muted hover:border-cobalt/40 hover:text-cobalt disabled:opacity-40";
      upBtn.textContent = `↑ ${milestonesI18n.move_up || "Up"}`;
      upBtn.addEventListener("click", () => {
        void reorderMilestone(batch, index, -1);
      });

      const downBtn = document.createElement("button");
      downBtn.type = "button";
      downBtn.disabled = isReordering || index === items.length - 1;
      downBtn.setAttribute("aria-label", `${milestonesI18n.move_down || "Down"}: ${ms.title || ms.title_vi}`);
      downBtn.className =
        "cursor-pointer rounded-lg border border-clay-border px-2.5 py-1 font-medium text-ink-muted hover:border-cobalt/40 hover:text-cobalt disabled:opacity-40";
      downBtn.textContent = `↓ ${milestonesI18n.move_down || "Down"}`;
      downBtn.addEventListener("click", () => {
        void reorderMilestone(batch, index, 1);
      });

      const editBtn = document.createElement("button");
      editBtn.type = "button";
      editBtn.className = "btn-secondary px-2.5 py-1 text-xs";
      editBtn.textContent = actionsI18n.edit || "Edit";
      editBtn.addEventListener("click", () => {
        populateMilestoneForEdit(ms);
      });

      const delBtn = document.createElement("button");
      delBtn.type = "button";
      delBtn.className = "btn-danger-outline px-2.5 py-1 text-xs";
      delBtn.textContent = actionsI18n.delete_milestone || "Delete";
      delBtn.addEventListener("click", async () => {
        const promptText = actionsI18n.confirm_delete_milestone || "Delete this milestone?";
        if (!window.confirm(promptText)) return;
        showBanner(alertEl, "");
        try {
          await apiFetch(`/api/artisan/batches/${batch.id}/milestones/${ms.id}`, {
            method: "DELETE",
          });
          batch.milestones = batch.milestones.filter((m) => m.id !== ms.id);
          if (editingMilestoneId === ms.id) resetMilestoneForm();
          showBanner(successEl, messagesI18n.milestone_delete_success || "Deleted.");
          renderMilestonesPanel();
          renderBatchList();
        } catch (error) {
          const msg =
            error instanceof ApiClientError && error.message
              ? error.message
              : messagesI18n.action_failed || "Action failed.";
          showBanner(alertEl, msg);
        }
      });

      controls.append(upBtn, downBtn, editBtn, delBtn);
      body.appendChild(controls);
      li.append(badgeCol, body);
      timelineEl.appendChild(li);
    });
  }

  function renderBatchList() {
    updateCountBadge();
    batchListEl.replaceChildren();

    if (batches.length === 0) {
      const emptyCard = document.createElement("div");
      emptyCard.className = "surface-card col-span-full space-y-2 p-8 text-center";
      const h = document.createElement("h3");
      h.className = "font-display text-lg font-bold text-cobalt";
      h.textContent = i18n.empty?.heading || "No batches yet";
      const p = document.createElement("p");
      p.className = "text-sm text-ink-muted";
      p.textContent = i18n.empty?.body || "";
      emptyCard.append(h, p);
      batchListEl.appendChild(emptyCard);
      return;
    }

    batches.forEach((batch) => {
      const isSelected = batch.id === selectedBatchId;
      const card = document.createElement("article");
      card.setAttribute("data-batch-card", batch.batch_code);
      card.className = `surface-card flex flex-col gap-4 p-5 transition-colors ${
        isSelected ? "border-cobalt ring-2 ring-cobalt/20" : ""
      }`;

      const topRow = document.createElement("div");
      topRow.className = "flex flex-wrap items-center justify-between gap-2";

      const badgeGroup = document.createElement("div");
      badgeGroup.className = "flex flex-wrap items-center gap-1.5";

      const codeBadge = document.createElement("span");
      codeBadge.className =
        "rounded-full bg-cobalt-soft px-2.5 py-0.5 font-mono text-xs font-bold text-cobalt";
      codeBadge.textContent = batch.batch_code;

      const typeBadge = document.createElement("span");
      typeBadge.className =
        "rounded-full border border-clay-border bg-cream px-2.5 py-0.5 text-[11px] font-semibold text-ink-muted";
      typeBadge.textContent = batchTypeLabels[batch.batch_type] || batch.batch_type;

      const statusBadge = document.createElement("span");
      statusBadge.className =
        batch.status === "completed"
          ? "rounded-full bg-sage-soft px-2.5 py-0.5 text-[11px] font-semibold text-sage"
          : "rounded-full bg-terracotta-soft px-2.5 py-0.5 text-[11px] font-semibold text-terracotta";
      statusBadge.textContent = statusLabels[batch.status] || batch.status;

      badgeGroup.append(codeBadge, typeBadge, statusBadge);

      const progressText = document.createElement("span");
      progressText.className = "text-xs font-semibold text-ink-muted";
      progressText.textContent = `${batch.completed_quantity} / ${batch.quantity}`;

      topRow.append(badgeGroup, progressText);

      const headRow = document.createElement("div");
      headRow.className = "flex items-start gap-3";
      if (batch.hero_media && isSafeUrl(batch.hero_media.thumb_url)) {
        const img = document.createElement("img");
        img.src = batch.hero_media.thumb_url;
        img.alt = batch.title || batch.title_vi || "";
        img.loading = "lazy";
        img.className = "h-16 w-20 shrink-0 rounded-lg border border-clay-border object-cover";
        headRow.appendChild(img);
      }

      const titleWrap = document.createElement("div");
      titleWrap.className = "min-w-0 flex-1 space-y-1";
      const h3 = document.createElement("h3");
      h3.className = "font-display text-lg font-bold leading-snug text-ink";
      h3.textContent = batch.title || batch.title_vi;
      titleWrap.appendChild(h3);

      if (batch.completed_at_display) {
        const dateEl = document.createElement("p");
        dateEl.className = "text-xs text-ink-muted";
        dateEl.textContent = batch.completed_at_display;
        titleWrap.appendChild(dateEl);
      }
      headRow.appendChild(titleWrap);

      const pct = batch.quantity > 0 ? Math.min(100, Math.round((batch.completed_quantity / batch.quantity) * 100)) : 0;
      const barWrap = document.createElement("div");
      barWrap.className = "h-2 w-full overflow-hidden rounded-full bg-cream-deep";
      barWrap.setAttribute("role", "progressbar");
      barWrap.setAttribute("aria-valuemin", "0");
      barWrap.setAttribute("aria-valuemax", "100");
      barWrap.setAttribute("aria-valuenow", String(pct));
      barWrap.setAttribute("aria-label", `${batch.batch_code}: ${batch.completed_quantity} / ${batch.quantity}`);
      const barFill = document.createElement("div");
      barFill.className = "h-full rounded-full bg-cobalt-action transition-all";
      barFill.style.width = `${pct}%`;
      barWrap.appendChild(barFill);

      card.append(topRow, headRow, barWrap);

      if (Array.isArray(batch.products) && batch.products.length > 0) {
        const prodList = document.createElement("div");
        prodList.className = "flex flex-wrap gap-1.5";
        batch.products.forEach((p) => {
          const pill = document.createElement("span");
          pill.className =
            "rounded-full border border-clay-border/80 bg-cream-deep/65 px-2.5 py-0.5 text-[11px] font-medium text-ink";
          pill.textContent = p.name || p.name_vi;
          prodList.appendChild(pill);
        });
        card.appendChild(prodList);
      }

      const { qrUrl, qrDownloadUrl, traceUrl } = resolveBatchQrUrls(batch);

      const qrStrip = document.createElement("div");
      qrStrip.setAttribute("data-batch-qr-strip", batch.batch_code);
      qrStrip.className =
        "flex flex-col gap-3 rounded-xl border border-clay-border/80 bg-cream/60 p-3 sm:flex-row sm:items-center";

      const qrPlate = document.createElement("a");
      qrPlate.href = traceUrl;
      qrPlate.target = "_blank";
      qrPlate.rel = "noopener noreferrer";
      qrPlate.className =
        "qr-plate inline-flex shrink-0 self-start rounded-lg p-1.5 shadow-xs transition-transform hover:scale-[1.03] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-cobalt";

      const qrImg = document.createElement("img");
      qrImg.src = qrUrl;
      qrImg.alt = formatQrAlt(batch.batch_code);
      qrImg.width = 80;
      qrImg.height = 80;
      qrImg.loading = "lazy";
      qrImg.decoding = "async";
      qrImg.className = "h-20 w-20 object-contain";
      qrPlate.appendChild(qrImg);

      const qrInfo = document.createElement("div");
      qrInfo.className = "min-w-0 flex-1 space-y-2";

      const qrLabel = document.createElement("p");
      qrLabel.className = "text-xs font-semibold text-ink";
      qrLabel.textContent = `${qrI18n.section_label || "QR"} · ${batch.batch_code}`;

      const qrActions = document.createElement("div");
      qrActions.className = "flex flex-wrap items-center gap-1.5";

      const dlLink = document.createElement("a");
      dlLink.href = qrDownloadUrl;
      dlLink.download = `QR-${batch.batch_code}.png`;
      dlLink.className = "btn-secondary px-2.5 py-1 text-xs";
      dlLink.textContent = actionsI18n.download_qr || "Download PNG";

      const printBtn = document.createElement("button");
      printBtn.type = "button";
      printBtn.setAttribute("data-print-batch-label", batch.batch_code);
      printBtn.className = "btn-secondary px-2.5 py-1 text-xs";
      printBtn.textContent = actionsI18n.print_label || "Print label";
      printBtn.addEventListener("click", () => openPrintLabel(batch));

      const openTraceLink = document.createElement("a");
      openTraceLink.href = traceUrl;
      openTraceLink.target = "_blank";
      openTraceLink.rel = "noopener noreferrer";
      openTraceLink.className = "btn-secondary px-2.5 py-1 text-xs";
      openTraceLink.textContent = actionsI18n.open_qr_page || "Open QR page";

      qrActions.append(dlLink, printBtn, openTraceLink);
      qrInfo.append(qrLabel, qrActions);
      qrStrip.append(qrPlate, qrInfo);
      card.appendChild(qrStrip);

      const footer = document.createElement("div");
      footer.className = "mt-auto flex flex-wrap items-center gap-2 border-t border-clay-border/70 pt-3";

      const msBtn = document.createElement("button");
      msBtn.type = "button";
      msBtn.setAttribute("data-select-batch-milestones", batch.id);
      msBtn.setAttribute("aria-pressed", String(isSelected));
      msBtn.className = isSelected ? "btn-primary px-3 py-1.5 text-xs" : "btn-secondary px-3 py-1.5 text-xs";
      const msCount = Array.isArray(batch.milestones) ? batch.milestones.length : 0;
      msBtn.textContent = `${actionsI18n.manage_milestones || "Milestones"} (${msCount})`;
      msBtn.addEventListener("click", () => {
        selectedBatchId = batch.id;
        resetMilestoneForm();
        renderBatchList();
        renderMilestonesPanel();
        milestonesPanel?.scrollIntoView({ behavior: "smooth", block: "start" });
      });

      const editBtn = document.createElement("button");
      editBtn.type = "button";
      editBtn.className = "btn-secondary px-3 py-1.5 text-xs";
      editBtn.textContent = actionsI18n.edit || "Edit";
      editBtn.addEventListener("click", () => populateBatchFormForEdit(batch));

      const delBtn = document.createElement("button");
      delBtn.type = "button";
      delBtn.className = "btn-danger-outline ml-auto px-3 py-1.5 text-xs";
      delBtn.textContent = actionsI18n.delete || "Delete";
      delBtn.addEventListener("click", async () => {
        if (!window.confirm(actionsI18n.confirm_delete || "Delete this batch?")) return;
        showBanner(alertEl, "");
        try {
          await apiFetch(`/api/artisan/batches/${batch.id}`, { method: "DELETE" });
          batches = batches.filter((b) => b.id !== batch.id);
          if (editingBatchId === batch.id) resetBatchForm();
          if (selectedBatchId === batch.id) {
            selectedBatchId = batches[0] ? batches[0].id : null;
            resetMilestoneForm();
          }
          showBanner(successEl, messagesI18n.delete_success || "Deleted.");
          renderBatchList();
          renderMilestonesPanel();
        } catch (error) {
          const msg =
            error instanceof ApiClientError && error.message
              ? error.message
              : messagesI18n.action_failed || "Action failed.";
          showBanner(alertEl, msg);
        }
      });

      footer.append(msBtn, editBtn, delBtn);
      card.appendChild(footer);
      batchListEl.appendChild(card);
    });
  }

  batchForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    clearErrors(batchForm, "data-field-error");
    showBanner(alertEl, "");
    showBanner(successEl, "");

    const formData = new FormData(batchForm);
    const titleVi = String(formData.get("title_vi") || "").trim();
    const titleEn = String(formData.get("title_en") || "").trim();
    const quantity = Number(formData.get("quantity") || "0");
    const completedQuantity = Number(formData.get("completed_quantity") || "0");
    const status = String(formData.get("status") || "preparing").trim();
    const completedAt = String(formData.get("completed_at") || "").trim();
    const batchCode = String(formData.get("batch_code") || "").trim();
    const productIds = Array.from(batchForm.querySelectorAll('input[name="product_ids"]:checked'))
      .filter((el) => el instanceof HTMLInputElement)
      .map((el) => el.value);

    let hasClientError = false;
    if (titleVi.length < 2) {
      setActiveTab("vi");
      setFieldError(batchForm, "data-field-error", "title_vi", batchForm.dataset.msgTitleVi || "Invalid");
      hasClientError = true;
    }
    if (!Number.isInteger(quantity) || quantity <= 0) {
      setFieldError(batchForm, "data-field-error", "quantity", batchForm.dataset.msgQuantity || "Invalid");
      hasClientError = true;
    }
    if (!Number.isInteger(completedQuantity) || completedQuantity < 0) {
      setFieldError(
        batchForm,
        "data-field-error",
        "completed_quantity",
        batchForm.dataset.msgCompletedInvalid || "Invalid",
      );
      hasClientError = true;
    } else if (Number.isInteger(quantity) && quantity > 0 && completedQuantity > quantity) {
      setFieldError(batchForm, "data-field-error", "completed_quantity", batchForm.dataset.msgCompleted || "Invalid");
      hasClientError = true;
    }
    if (hasClientError) {
      showBanner(alertEl, batchForm.dataset.msgValidation || "Validation failed.");
      return;
    }

    const payload = {
      title_vi: titleVi,
      title_en: titleEn || null,
      quantity,
      completed_quantity: completedQuantity,
      status,
      completed_at: completedAt || null,
      hero_media_id: heroMedia ? heroMedia.id : null,
      product_ids: productIds,
    };
    if (!editingBatchId && batchCode) {
      payload.batch_code = batchCode;
    }

    const isEditing = Boolean(editingBatchId);
    const endpoint = isEditing ? `/api/artisan/batches/${editingBatchId}` : "/api/artisan/batches";
    const method = isEditing ? "PATCH" : "POST";

    if (batchSubmitBtn instanceof HTMLButtonElement) {
      batchSubmitBtn.disabled = true;
      batchSubmitBtn.textContent = isEditing
        ? actionsI18n.saving || "Saving..."
        : actionsI18n.creating || "Creating...";
    }

    try {
      const result = await apiFetch(endpoint, { method, body: payload });
      const saved = result?.data;
      if (saved) {
        if (isEditing) {
          batches = batches.map((b) => (b.id === saved.id ? saved : b));
        } else {
          batches = [saved, ...batches];
          selectedBatchId = saved.id;
          resetMilestoneForm();
        }
      }
      resetBatchForm();
      renderBatchList();
      renderMilestonesPanel();
      showBanner(
        successEl,
        result?.meta?.message ||
          (isEditing ? messagesI18n.update_success : messagesI18n.create_success) ||
          "Saved.",
      );
    } catch (error) {
      if (error instanceof ApiClientError) {
        showBanner(alertEl, error.message || messagesI18n.action_failed || "Action failed.");
        const fieldErrors = error.meta?.field_errors || {};
        if (fieldErrors.title_vi) {
          setActiveTab("vi");
        }
        Object.entries(fieldErrors).forEach(([field, msg]) => {
          setFieldError(batchForm, "data-field-error", field, String(msg));
        });
      } else {
        showBanner(alertEl, messagesI18n.action_failed || "Action failed.");
      }
    } finally {
      if (batchSubmitBtn instanceof HTMLButtonElement) {
        batchSubmitBtn.disabled = false;
        batchSubmitBtn.textContent = editingBatchId
          ? actionsI18n.save || "Save"
          : actionsI18n.create || "Create";
      }
    }
  });

  if (msForm instanceof HTMLFormElement) {
    msForm.addEventListener("submit", async (event) => {
      event.preventDefault();
      const batch = getSelectedBatch();
      if (!batch) return;
      clearErrors(msForm, "data-ms-field-error");
      showBanner(alertEl, "");
      showBanner(successEl, "");

      const fd = new FormData(msForm);
      const payload = {
        milestone_date: String(fd.get("milestone_date") || "").trim(),
        title_vi: String(fd.get("title_vi") || "").trim(),
        title_en: String(fd.get("title_en") || "").trim() || null,
        description_vi: String(fd.get("description_vi") || "").trim(),
        description_en: String(fd.get("description_en") || "").trim() || null,
        media_asset_id: milestoneMedia ? milestoneMedia.id : null,
      };

      const isEditing = Boolean(editingMilestoneId);
      const url = isEditing
        ? `/api/artisan/batches/${batch.id}/milestones/${editingMilestoneId}`
        : `/api/artisan/batches/${batch.id}/milestones`;
      const method = isEditing ? "PATCH" : "POST";

      if (msSubmitBtn instanceof HTMLButtonElement) {
        msSubmitBtn.disabled = true;
        msSubmitBtn.textContent = isEditing
          ? actionsI18n.saving || "Saving..."
          : actionsI18n.adding_milestone || "Saving...";
      }

      try {
        const result = await apiFetch(url, { method, body: payload });
        const saved = result?.data;
        if (saved) {
          if (isEditing) {
            batch.milestones = batch.milestones.map((m) => (m.id === saved.id ? saved : m));
          } else {
            batch.milestones = [...(batch.milestones || []), saved];
          }
          sortMilestones(batch);
        }
        resetMilestoneForm();
        renderMilestonesPanel();
        renderBatchList();
        showBanner(
          successEl,
          result?.meta?.message ||
            (isEditing ? messagesI18n.milestone_update_success : messagesI18n.milestone_create_success) ||
            "Saved.",
        );
      } catch (error) {
        if (error instanceof ApiClientError) {
          showBanner(alertEl, error.message || messagesI18n.action_failed || "Action failed.");
          const fieldErrors = error.meta?.field_errors || {};
          Object.entries(fieldErrors).forEach(([field, msg]) => {
            setFieldError(msForm, "data-ms-field-error", field, String(msg));
          });
        } else {
          showBanner(alertEl, messagesI18n.action_failed || "Action failed.");
        }
      } finally {
        if (msSubmitBtn instanceof HTMLButtonElement) {
          msSubmitBtn.disabled = false;
          msSubmitBtn.textContent = editingMilestoneId
            ? actionsI18n.save_milestone || "Save milestone"
            : actionsI18n.add_milestone || "Add milestone";
        }
      }
    });
  }

  if (cancelEditBtn instanceof HTMLButtonElement) {
    cancelEditBtn.addEventListener("click", resetBatchForm);
  }
  if (newBatchBtn instanceof HTMLButtonElement) {
    newBatchBtn.addEventListener("click", () => {
      resetBatchForm();
      batchForm.scrollIntoView({ behavior: "smooth", block: "start" });
      const titleInput = batchForm.elements.namedItem("title_vi");
      if (titleInput instanceof HTMLElement) titleInput.focus();
    });
  }
  if (msCancelEditBtn instanceof HTMLButtonElement) {
    msCancelEditBtn.addEventListener("click", resetMilestoneForm);
  }
  if (printCloseBtn instanceof HTMLButtonElement) {
    printCloseBtn.addEventListener("click", closePrintLabel);
  }
  if (printTriggerBtn instanceof HTMLButtonElement) {
    printTriggerBtn.addEventListener("click", () => {
      window.print();
    });
  }
  if (printSheet instanceof HTMLElement) {
    printSheet.addEventListener("click", (event) => {
      if (event.target === printSheet) closePrintLabel();
    });
  }
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && printSheet instanceof HTMLElement && !printSheet.hidden) {
      closePrintLabel();
    }
  });

  syncHeroMedia();
  syncMilestoneMedia();
  renderBatchList();
  renderMilestonesPanel();
}

initArtisanBatches();
