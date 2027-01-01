/**
 * Artisan Workspace product CRUD manager (/nghe-nhan/san-pham).
 * Handles bilingual tabs, multi-image WebP upload/cover/reordering, client validation,
 * and live DOM updates via apiFetch without full page reloads.
 */

import { ApiClientError, apiFetch } from "./api.js";

function readBootstrap() {
  const el = document.getElementById("artisan-products-bootstrap");
  if (!el) {
    return null;
  }
  try {
    return JSON.parse(el.textContent || "{}");
  } catch {
    return null;
  }
}

function formatPrice(amount, lang) {
  const num = Number(amount) || 0;
  if (lang === "en") {
    return `${num.toLocaleString("en-US")} VND`;
  }
  return `${num.toLocaleString("vi-VN")} đ`;
}

function initArtisanProducts() {
  const bootstrap = readBootstrap();
  const form = document.querySelector("[data-artisan-product-form]");
  const listEl = document.querySelector("[data-artisan-product-list]");
  if (!bootstrap || !(form instanceof HTMLFormElement) || !listEl) {
    return;
  }

  const lang = bootstrap.lang === "en" ? "en" : "vi";
  const i18n = bootstrap.i18n || {};
  const glazes = i18n.glazes || {};
  let products = Array.isArray(bootstrap.products) ? [...bootstrap.products] : [];
  let editingId = null;
  let managedMedia = [];
  let coverMediaId = null;

  const successEl = document.querySelector("[data-products-success]");
  const alertEl = document.querySelector("[data-products-alert]");
  const countBadge = document.querySelector("[data-products-count-badge]");
  const formHeading = document.querySelector("[data-product-form-heading]");
  const cancelEditBtn = document.querySelector("[data-product-cancel-edit]");
  const newProductBtn = document.querySelector("[data-product-new-trigger]");
  const submitBtn = form.querySelector("[data-product-submit]");
  const editingInput = form.querySelector("[data-editing-product-id]");
  const mediaUploader = form.querySelector('[data-uploader-group="product"]');
  const mediaListEl = form.querySelector('[data-managed-media-list="product"]');

  const tabs = Array.from(form.querySelectorAll("[data-product-lang-tab]"));
  const panels = Array.from(form.querySelectorAll("[data-product-lang-panel]"));

  function setActiveTab(code) {
    tabs.forEach((tab) => {
      const active = tab.getAttribute("data-product-lang-tab") === code;
      tab.setAttribute("aria-selected", String(active));
      tab.classList.toggle("border-cobalt-action", active);
      tab.classList.toggle("bg-cobalt-action", active);
      tab.classList.toggle("text-on-cobalt", active);
      tab.classList.toggle("border-clay-border", !active);
      tab.classList.toggle("bg-cream/70", !active);
      tab.classList.toggle("text-ink", !active);
    });
    panels.forEach((panel) => {
      panel.hidden = panel.getAttribute("data-product-lang-panel") !== code;
    });
  }

  tabs.forEach((tab) => {
    tab.addEventListener("click", () => {
      const code = tab.getAttribute("data-product-lang-tab");
      if (code) {
        setActiveTab(code);
      }
    });
  });

  function showBanner(el, message) {
    if (!el) {
      return;
    }
    el.textContent = message || "";
    el.hidden = !message;
  }

  function clearFieldErrors() {
    form.querySelectorAll("[data-field-error]").forEach((el) => {
      el.textContent = "";
      el.hidden = true;
    });
    form.querySelectorAll(".form-input-error").forEach((el) => {
      el.classList.remove("form-input-error");
    });
  }

  function setFieldError(field, message) {
    const errEl = form.querySelector(`[data-field-error="${field}"]`);
    const input = form.querySelector(`[name="${field}"]`);
    if (errEl) {
      errEl.textContent = message || "";
      errEl.hidden = !message;
    }
    if (input) {
      input.classList.toggle("form-input-error", Boolean(message));
    }
  }

  function syncManagedCount() {
    if (mediaUploader) {
      mediaUploader.setAttribute("data-managed-count", String(managedMedia.length));
    }
  }

  function renderManagedMedia() {
    if (!mediaListEl) {
      return;
    }
    mediaListEl.replaceChildren();
    syncManagedCount();

    managedMedia.forEach((item, index) => {
      const isCover = item.id === coverMediaId || (!coverMediaId && index === 0);
      const card = document.createElement("div");
      card.className = "surface-card flex flex-col overflow-hidden p-2.5 gap-2";

      const imgWrap = document.createElement("div");
      imgWrap.className = "relative aspect-[4/3] overflow-hidden rounded-lg bg-cream-deep";
      const img = document.createElement("img");
      img.src = item.thumb_url;
      img.alt = "";
      img.className = "h-full w-full object-cover";
      imgWrap.appendChild(img);

      if (isCover) {
        const badge = document.createElement("span");
        badge.className =
          "absolute left-2 top-2 rounded-full bg-cobalt-action px-2 py-0.5 text-[11px] font-semibold text-on-cobalt";
        badge.textContent = (i18n.media && i18n.media.cover_badge) || "Cover";
        imgWrap.appendChild(badge);
      }

      const controls = document.createElement("div");
      controls.className = "flex flex-wrap items-center justify-between gap-1.5 text-xs";

      const leftGroup = document.createElement("div");
      leftGroup.className = "flex items-center gap-1";

      if (!isCover) {
        const coverBtn = document.createElement("button");
        coverBtn.type = "button";
        coverBtn.className =
          "cursor-pointer rounded-md border border-clay-border px-2 py-1 font-medium text-cobalt hover:bg-cream-deep";
        coverBtn.textContent = (i18n.media && i18n.media.set_cover) || "Set cover";
        coverBtn.addEventListener("click", () => {
          coverMediaId = item.id;
          renderManagedMedia();
        });
        leftGroup.appendChild(coverBtn);
      }

      const upBtn = document.createElement("button");
      upBtn.type = "button";
      upBtn.disabled = index === 0;
      upBtn.className =
        "cursor-pointer rounded-md border border-clay-border px-2 py-1 text-ink-muted hover:text-cobalt disabled:opacity-40";
      upBtn.textContent = "↑";
      upBtn.addEventListener("click", () => {
        if (index > 0) {
          [managedMedia[index - 1], managedMedia[index]] = [
            managedMedia[index],
            managedMedia[index - 1],
          ];
          renderManagedMedia();
        }
      });

      const downBtn = document.createElement("button");
      downBtn.type = "button";
      downBtn.disabled = index === managedMedia.length - 1;
      downBtn.className =
        "cursor-pointer rounded-md border border-clay-border px-2 py-1 text-ink-muted hover:text-cobalt disabled:opacity-40";
      downBtn.textContent = "↓";
      downBtn.addEventListener("click", () => {
        if (index < managedMedia.length - 1) {
          [managedMedia[index], managedMedia[index + 1]] = [
            managedMedia[index + 1],
            managedMedia[index],
          ];
          renderManagedMedia();
        }
      });

      leftGroup.append(upBtn, downBtn);

      const removeBtn = document.createElement("button");
      removeBtn.type = "button";
      removeBtn.className =
        "cursor-pointer rounded-md border border-terracotta/40 px-2 py-1 font-medium text-terracotta hover:bg-terracotta-soft";
      removeBtn.textContent = (i18n.media && i18n.media.remove) || "Remove";
      removeBtn.addEventListener("click", () => {
        managedMedia = managedMedia.filter((m) => m.id !== item.id);
        if (coverMediaId === item.id) {
          coverMediaId = managedMedia[0] ? managedMedia[0].id : null;
        }
        renderManagedMedia();
      });

      controls.append(leftGroup, removeBtn);
      card.append(imgWrap, controls);
      mediaListEl.appendChild(card);
    });
  }

  if (mediaUploader) {
    mediaUploader.addEventListener("vcraft:media-uploaded", (event) => {
      const detail = event.detail || {};
      const uploaded = Array.isArray(detail.items) ? detail.items : [];
      uploaded.forEach((asset) => {
        if (asset && asset.id && !managedMedia.some((m) => m.id === asset.id)) {
          managedMedia.push(asset);
        }
      });
      if (!coverMediaId && managedMedia[0]) {
        coverMediaId = managedMedia[0].id;
      }
      renderManagedMedia();
    });
  }

  function resetFormToCreate() {
    editingId = null;
    if (editingInput instanceof HTMLInputElement) {
      editingInput.value = "";
    }
    form.reset();
    const publishedCheckbox = form.elements.namedItem("is_published");
    if (publishedCheckbox instanceof HTMLInputElement) {
      publishedCheckbox.checked = true;
    }
    const saleCheckbox = form.elements.namedItem("sale_enabled");
    if (saleCheckbox instanceof HTMLInputElement) {
      saleCheckbox.checked = true;
    }
    const stockInput = form.elements.namedItem("stock_quantity");
    if (stockInput instanceof HTMLInputElement) {
      stockInput.value = "20";
    }
    managedMedia = [];
    coverMediaId = null;
    renderManagedMedia();
    clearFieldErrors();
    setActiveTab("vi");
    if (formHeading) {
      formHeading.textContent = (i18n.form && i18n.form.create_heading) || "";
    }
    if (submitBtn) {
      submitBtn.textContent = (i18n.actions && i18n.actions.create) || "";
    }
    if (cancelEditBtn) {
      cancelEditBtn.hidden = true;
    }
  }

  function populateFormForEdit(product) {
    editingId = product.id;
    if (editingInput instanceof HTMLInputElement) {
      editingInput.value = product.id;
    }
    const setVal = (name, value) => {
      const field = form.elements.namedItem(name);
      if (
        field instanceof HTMLInputElement ||
        field instanceof HTMLTextAreaElement ||
        field instanceof HTMLSelectElement
      ) {
        field.value = value == null ? "" : String(value);
      }
    };
    setVal("category_id", product.category_id);
    setVal("glaze_type", product.glaze_type);
    setVal("price_vnd", product.price_vnd);
    setVal("stock_quantity", product.stock_quantity ?? 20);
    setVal("dimensions", product.dimensions || "");
    setVal("name_vi", product.name_vi);
    setVal("name_en", product.name_en || "");
    setVal("description_vi", product.description_vi);
    setVal("description_en", product.description_en || "");
    const publishedCheckbox = form.elements.namedItem("is_published");
    if (publishedCheckbox instanceof HTMLInputElement) {
      publishedCheckbox.checked = Boolean(product.is_published);
    }
    const saleCheckbox = form.elements.namedItem("sale_enabled");
    if (saleCheckbox instanceof HTMLInputElement) {
      saleCheckbox.checked = product.sale_enabled !== false;
    }

    managedMedia = Array.isArray(product.media) ? [...product.media] : [];
    coverMediaId = product.cover_media_id || (managedMedia[0] ? managedMedia[0].id : null);
    renderManagedMedia();
    clearFieldErrors();
    setActiveTab("vi");
    if (formHeading) {
      formHeading.textContent = (i18n.form && i18n.form.edit_heading) || "";
    }
    if (submitBtn) {
      submitBtn.textContent = (i18n.actions && i18n.actions.save) || "";
    }
    if (cancelEditBtn) {
      cancelEditBtn.hidden = false;
    }
    form.scrollIntoView({ behavior: "smooth", block: "start" });
  }

  function renderProductList() {
    if (countBadge && i18n.count_badge_tpl) {
      countBadge.textContent = i18n.count_badge_tpl.replace("__COUNT__", String(products.length));
    }

    listEl.replaceChildren();
    if (products.length === 0) {
      const empty = document.createElement("div");
      empty.className = "surface-subtle border-dashed col-span-full p-8 text-center";
      const h = document.createElement("p");
      h.className = "font-display text-lg font-bold text-ink";
      h.textContent = (i18n.empty && i18n.empty.heading) || "";
      const p = document.createElement("p");
      p.className = "mt-1.5 text-sm text-ink-muted";
      p.textContent = (i18n.empty && i18n.empty.body) || "";
      empty.append(h, p);
      listEl.appendChild(empty);
      return;
    }

    const fragment = document.createDocumentFragment();
    products.forEach((product) => {
      const card = document.createElement("article");
      card.className = "surface-card flex flex-col overflow-hidden";
      card.setAttribute("data-product-card", product.id);

      const coverMedia =
        (product.media || []).find((m) => m.id === product.cover_media_id) ||
        (product.media || [])[0] ||
        null;

      const mediaBox = document.createElement("div");
      mediaBox.className = "relative aspect-[4/3] w-full overflow-hidden bg-cream-deep";
      if (coverMedia) {
        const img = document.createElement("img");
        img.src = coverMedia.medium_url || coverMedia.thumb_url;
        img.alt = product.name_vi || "";
        img.loading = "lazy";
        img.className = "h-full w-full object-cover";
        mediaBox.appendChild(img);
      } else {
        const ph = document.createElement("div");
        ph.className = "flex h-full w-full items-center justify-center text-xs text-ink-muted";
        ph.textContent = product.category_name || "";
        mediaBox.appendChild(ph);
      }

      const statusBadge = document.createElement("span");
      statusBadge.className = product.is_published
        ? "absolute left-3 top-3 inline-flex items-center gap-1.5 rounded-full border border-sage/20 bg-surface/90 px-2.5 py-0.5 text-xs font-semibold text-sage backdrop-blur-xs"
        : "absolute left-3 top-3 inline-flex items-center gap-1.5 rounded-full border border-clay-border bg-surface/90 px-2.5 py-0.5 text-xs font-semibold text-ink-muted backdrop-blur-xs";
      statusBadge.textContent = product.is_published
        ? (i18n.status && i18n.status.published) || "Published"
        : (i18n.status && i18n.status.hidden) || "Hidden";
      mediaBox.appendChild(statusBadge);

      const body = document.createElement("div");
      body.className = "flex flex-1 flex-col gap-2 p-4";

      const metaRow = document.createElement("div");
      metaRow.className = "flex flex-wrap items-center gap-1.5 text-[11px] font-semibold";
      const catTag = document.createElement("span");
      catTag.className = "rounded-full bg-cobalt-soft px-2 py-0.5 text-cobalt";
      catTag.textContent = product.category_name || "";
      const glazeTag = document.createElement("span");
      glazeTag.className = "rounded-full bg-terracotta-soft px-2 py-0.5 text-terracotta";
      glazeTag.textContent = glazes[product.glaze_type] || product.glaze_type;
      const stockTag = document.createElement("span");
      const qty = Number(product.stock_quantity ?? 0);
      const statusLabels = i18n.status || {};
      if (product.sale_enabled === false) {
        stockTag.className = "rounded-full bg-cream-deep px-2 py-0.5 text-ink-muted";
        stockTag.textContent = statusLabels.rfq_only || "RFQ only";
      } else if (qty <= 0) {
        stockTag.className = "rounded-full bg-terracotta-soft px-2 py-0.5 text-terracotta";
        stockTag.textContent = statusLabels.out_of_stock || "Out of stock";
      } else {
        stockTag.className = "rounded-full bg-sage-soft px-2 py-0.5 text-sage";
        stockTag.textContent = (statusLabels.stock_count_tpl || "Stock: __COUNT__").replace(
          "__COUNT__",
          String(qty)
        );
      }
      metaRow.append(catTag, glazeTag, stockTag);

      const title = document.createElement("h3");
      title.className = "font-display text-lg font-bold text-ink";
      title.textContent = (lang === "en" && product.name_en) || product.name_vi;

      const price = document.createElement("p");
      price.className = "text-sm font-bold text-terracotta";
      price.textContent = formatPrice(product.price_vnd, lang);

      const slugLine = document.createElement("p");
      slugLine.className = "truncate text-xs text-ink-muted";
      slugLine.textContent = `/san-pham/${product.slug}`;

      const actions = document.createElement("div");
      actions.className = "mt-auto flex flex-wrap items-center gap-2 border-t border-clay-border/70 pt-3";

      const editBtn = document.createElement("button");
      editBtn.type = "button";
      editBtn.className = "btn-secondary flex-1 justify-center px-3 py-1.5 text-xs";
      editBtn.textContent = (i18n.actions && i18n.actions.edit) || "Edit";
      editBtn.addEventListener("click", () => populateFormForEdit(product));

      const toggleBtn = document.createElement("button");
      toggleBtn.type = "button";
      toggleBtn.className = "btn-secondary px-3 py-1.5 text-xs";
      toggleBtn.textContent = product.is_published
        ? (i18n.actions && i18n.actions.hide) || "Hide"
        : (i18n.actions && i18n.actions.publish) || "Publish";
      toggleBtn.addEventListener("click", async () => {
        showBanner(successEl, "");
        showBanner(alertEl, "");
        toggleBtn.disabled = true;
        try {
          const res = await apiFetch(`/api/artisan/products/${product.id}`, {
            method: "PATCH",
            body: { is_published: !product.is_published },
          });
          if (res.data) {
            products = products.map((p) => (p.id === product.id ? res.data : p));
            renderProductList();
            showBanner(successEl, (res.meta && res.meta.message) || (i18n.messages && i18n.messages.update_success));
          }
        } catch (err) {
          showBanner(
            alertEl,
            err instanceof ApiClientError ? err.message : (i18n.messages && i18n.messages.action_failed)
          );
        } finally {
          toggleBtn.disabled = false;
        }
      });

      const deleteBtn = document.createElement("button");
      deleteBtn.type = "button";
      deleteBtn.className = "btn-danger-outline px-3 py-1.5 text-xs";
      deleteBtn.textContent = (i18n.actions && i18n.actions.delete) || "Delete";
      deleteBtn.addEventListener("click", async () => {
        const promptText = (i18n.actions && i18n.actions.confirm_delete) || "Delete?";
        if (!window.confirm(promptText)) {
          return;
        }
        showBanner(successEl, "");
        showBanner(alertEl, "");
        deleteBtn.disabled = true;
        try {
          const res = await apiFetch(`/api/artisan/products/${product.id}`, {
            method: "DELETE",
          });
          products = products.filter((p) => p.id !== product.id);
          if (editingId === product.id) {
            resetFormToCreate();
          }
          renderProductList();
          showBanner(successEl, (res.meta && res.meta.message) || (i18n.messages && i18n.messages.delete_success));
        } catch (err) {
          showBanner(
            alertEl,
            err instanceof ApiClientError ? err.message : (i18n.messages && i18n.messages.action_failed)
          );
        } finally {
          deleteBtn.disabled = false;
        }
      });

      actions.append(editBtn, toggleBtn, deleteBtn);
      body.append(metaRow, title, price, slugLine, actions);
      card.append(mediaBox, body);
      fragment.appendChild(card);
    });
    listEl.appendChild(fragment);
  }

  form.noValidate = true;
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    clearFieldErrors();
    showBanner(successEl, "");
    showBanner(alertEl, "");

    const fd = new FormData(form);
    const categoryId = String(fd.get("category_id") || "").trim();
    const glazeType = String(fd.get("glaze_type") || "").trim();
    const priceRaw = String(fd.get("price_vnd") || "").trim();
    const stockRaw = String(fd.get("stock_quantity") ?? "").trim();
    const nameVi = String(fd.get("name_vi") || "").trim();
    const descriptionVi = String(fd.get("description_vi") || "").trim();
    const priceNum = Number(priceRaw);
    const stockNum = stockRaw === "" ? NaN : Number(stockRaw);

    let hasClientError = false;
    if (!categoryId) {
      setFieldError("category_id", form.dataset.msgCategory || "");
      hasClientError = true;
    }
    if (!glazeType) {
      setFieldError("glaze_type", form.dataset.msgGlaze || "");
      hasClientError = true;
    }
    if (!Number.isInteger(priceNum) || priceNum <= 0) {
      setFieldError("price_vnd", form.dataset.msgPrice || "");
      hasClientError = true;
    }
    if (!Number.isInteger(stockNum) || stockNum < 0 || stockNum > 100000) {
      setFieldError("stock_quantity", form.dataset.msgStock || "");
      hasClientError = true;
    }
    if (nameVi.length < 2 || nameVi.length > 200) {
      setFieldError("name_vi", form.dataset.msgNameVi || "");
      hasClientError = true;
    }
    if (descriptionVi.length < 10 || descriptionVi.length > 5000) {
      setFieldError("description_vi", form.dataset.msgDescriptionVi || "");
      hasClientError = true;
    }
    if (hasClientError) {
      setActiveTab("vi");
      showBanner(alertEl, form.dataset.msgValidation || "");
      return;
    }

    const publishedCheckbox = form.elements.namedItem("is_published");
    const saleCheckbox = form.elements.namedItem("sale_enabled");
    const payload = {
      category_id: categoryId,
      glaze_type: glazeType,
      price_vnd: priceNum,
      stock_quantity: stockNum,
      sale_enabled: saleCheckbox instanceof HTMLInputElement ? saleCheckbox.checked : true,
      dimensions: String(fd.get("dimensions") || "").trim() || null,
      name_vi: nameVi,
      name_en: String(fd.get("name_en") || "").trim() || null,
      description_vi: descriptionVi,
      description_en: String(fd.get("description_en") || "").trim() || null,
      is_published: publishedCheckbox instanceof HTMLInputElement ? publishedCheckbox.checked : true,
      media_ids: managedMedia.map((m) => m.id),
      cover_media_id: coverMediaId,
    };

    const isEditing = Boolean(editingId);
    const endpoint = isEditing
      ? `/api/artisan/products/${editingId}`
      : form.getAttribute("data-endpoint") || "/api/artisan/products";
    const method = isEditing ? "PATCH" : "POST";

    if (submitBtn) {
      submitBtn.disabled = true;
      submitBtn.textContent = isEditing
        ? (i18n.actions && i18n.actions.saving) || "Saving..."
        : (i18n.actions && i18n.actions.creating) || "Publishing...";
    }

    try {
      const res = await apiFetch(endpoint, { method, body: payload });
      if (res.data) {
        if (isEditing) {
          products = products.map((p) => (p.id === editingId ? res.data : p));
        } else {
          products = [res.data, ...products];
        }
        resetFormToCreate();
        renderProductList();
        showBanner(
          successEl,
          (res.meta && res.meta.message) ||
            (isEditing ? i18n.messages.update_success : i18n.messages.create_success)
        );
      }
    } catch (err) {
      if (err instanceof ApiClientError) {
        Object.entries(err.fieldErrors || {}).forEach(([field, msg]) => {
          setFieldError(field, String(msg));
        });
        showBanner(alertEl, err.message || (i18n.messages && i18n.messages.action_failed));
      } else {
        showBanner(alertEl, (i18n.messages && i18n.messages.action_failed) || "");
      }
    } finally {
      if (submitBtn) {
        submitBtn.disabled = false;
        submitBtn.textContent = editingId
          ? (i18n.actions && i18n.actions.save) || "Save"
          : (i18n.actions && i18n.actions.create) || "Publish";
      }
    }
  });

  if (cancelEditBtn) {
    cancelEditBtn.addEventListener("click", resetFormToCreate);
  }
  if (newProductBtn) {
    newProductBtn.addEventListener("click", () => {
      resetFormToCreate();
      form.scrollIntoView({ behavior: "smooth", block: "start" });
      const nameInput = form.elements.namedItem("name_vi");
      if (nameInput instanceof HTMLElement) {
        nameInput.focus();
      }
    });
  }

  renderProductList();
}

document.addEventListener("DOMContentLoaded", initArtisanProducts);
