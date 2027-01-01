/**
 * Global slide-over shopping cart drawer (localStorage `vcraft_cart_v1`).
 * Syncs authoritative prices, stock warnings, and per-workshop shipping via POST /api/cart/preview.
 */

import { apiFetch } from "./api.js";

const STORAGE_KEY = "vcraft_cart_v1";
const MAX_ITEMS = 50;

function readCart() {
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    if (!raw) {
      return [];
    }
    const parsed = JSON.parse(raw);
    if (!Array.isArray(parsed)) {
      return [];
    }
    return parsed
      .filter(
        (entry) =>
          entry &&
          typeof entry.product_id === "string" &&
          entry.product_id.trim() &&
          Number.isInteger(entry.quantity) &&
          entry.quantity > 0,
      )
      .slice(0, MAX_ITEMS);
  } catch {
    return [];
  }
}

function writeCart(items) {
  try {
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify(items.slice(0, MAX_ITEMS)));
  } catch {
    // Ignore storage quota errors in restricted browsing modes.
  }
}

function totalCartCount(items) {
  return items.reduce((sum, entry) => sum + (Number(entry.quantity) || 0), 0);
}

function updateBadges(items) {
  const count = totalCartCount(items);
  document.querySelectorAll("[data-cart-count]").forEach((badge) => {
    if (!(badge instanceof HTMLElement)) {
      return;
    }
    badge.textContent = count > 99 ? "99+" : String(count);
    badge.hidden = count <= 0;
  });
}

function makeEl(tag, className, text) {
  const el = document.createElement(tag);
  if (className) {
    el.className = className;
  }
  if (text !== undefined) {
    el.textContent = text;
  }
  return el;
}

function initCart() {
  const drawer = document.querySelector("[data-cart-drawer]");
  if (!(drawer instanceof HTMLElement)) {
    return;
  }

  const endpoint = drawer.dataset.endpoint || "/api/cart/preview";
  const bodyEl = drawer.querySelector("[data-cart-body]");
  const footerEl = drawer.querySelector("[data-cart-footer]");
  const grandSubtotalEl = drawer.querySelector("[data-cart-grand-subtotal]");
  const grandShippingEl = drawer.querySelector("[data-cart-grand-shipping]");
  const grandTotalEl = drawer.querySelector("[data-cart-grand-total]");
  const rfqLinkEl = drawer.querySelector("[data-cart-to-rfq]");
  const clearBtn = drawer.querySelector("[data-cart-clear]");
  const closeBtn = drawer.querySelector("[data-cart-close]");
  const backdrop = drawer.querySelector("[data-cart-backdrop]");
  const toggleBtns = Array.from(document.querySelectorAll("[data-cart-toggle]"));

  let lastTrigger = null;
  let activeController = null;

  function setItemQuantity(productId, nextQty) {
    const items = readCart();
    if (nextQty <= 0) {
      writeCart(items.filter((entry) => entry.product_id !== productId));
    } else {
      const idx = items.findIndex((entry) => entry.product_id === productId);
      if (idx >= 0) {
        items[idx].quantity = Math.min(nextQty, 100000);
        writeCart(items);
      }
    }
    const updated = readCart();
    updateBadges(updated);
    if (!drawer.hidden) {
      syncAndRender();
    }
  }

  function addItem(productId, quantity) {
    if (!productId || !Number.isInteger(quantity) || quantity <= 0) {
      return;
    }
    const items = readCart();
    const existing = items.find((entry) => entry.product_id === productId);
    if (existing) {
      existing.quantity = Math.min(existing.quantity + quantity, 100000);
    } else if (items.length < MAX_ITEMS) {
      items.push({ product_id: productId, quantity });
    }
    writeCart(items);
    updateBadges(items);
  }

  function renderEmpty({ hasUnavailable = false } = {}) {
    if (!(bodyEl instanceof HTMLElement)) {
      return;
    }
    bodyEl.replaceChildren();
    if (hasUnavailable) {
      const alert = makeEl(
        "div",
        "alert-error text-xs text-pretty",
        drawer.dataset.warnUnavailable || "",
      );
      alert.setAttribute("role", "alert");
      bodyEl.append(alert);
    }
    const wrap = makeEl("div", "surface-subtle space-y-3 border-dashed p-6 text-center");
    wrap.append(
      makeEl("p", "font-display text-lg font-bold text-ink", drawer.dataset.emptyHeading || ""),
      makeEl("p", "text-sm leading-relaxed text-ink-muted", drawer.dataset.emptyBody || ""),
    );
    const link = makeEl("a", "btn-primary mt-2 inline-flex justify-center", drawer.dataset.exploreCta || "");
    link.href = "/kham-pha";
    wrap.append(link);
    if (hasUnavailable) {
      const resetBtn = makeEl(
        "button",
        "block w-full cursor-pointer pt-1 text-center text-xs font-medium text-ink-muted transition-colors hover:text-terracotta hover:underline",
        clearBtn instanceof HTMLElement ? clearBtn.textContent.trim() : "Clear cart",
      );
      resetBtn.type = "button";
      resetBtn.addEventListener("click", () => {
        writeCart([]);
        updateBadges([]);
        renderEmpty();
      });
      wrap.append(resetBtn);
    }
    bodyEl.append(wrap);
    if (footerEl instanceof HTMLElement) {
      footerEl.hidden = true;
    }
  }

  function renderPreview(preview) {
    if (!(bodyEl instanceof HTMLElement)) {
      return;
    }
    bodyEl.replaceChildren();
    const groups = Array.isArray(preview.groups) ? preview.groups : [];
    const warnings = Array.isArray(preview.warnings) ? preview.warnings : [];
    const hasUnavailable = warnings.some((w) => w.warning === "unavailable");

    if (groups.length === 0) {
      renderEmpty({ hasUnavailable });
      return;
    }

    if (hasUnavailable) {
      const alert = makeEl(
        "div",
        "alert-error text-xs text-pretty",
        drawer.dataset.warnUnavailable || "",
      );
      alert.setAttribute("role", "alert");
      bodyEl.append(alert);
    }

    groups.forEach((group) => {
      const card = makeEl("section", "surface-card space-y-3 p-4");
      const header = makeEl("div", "flex flex-wrap items-center justify-between gap-2 border-b border-clay-border/75 pb-2.5");
      const wsLink = makeEl("a", "font-display text-sm font-bold text-cobalt hover:underline sm:text-base", group.workshop_name);
      wsLink.href = group.workshop_url;
      header.append(wsLink);
      if (group.supports_vietqr) {
        header.append(
          makeEl(
            "span",
            "inline-flex shrink-0 items-center rounded-full bg-sage-soft px-2 py-0.5 text-[11px] font-semibold text-sage",
            drawer.dataset.vietqrBadge || "VietQR",
          ),
        );
      }
      card.append(header);

      const list = makeEl("ul", "divide-y divide-clay-border/60");
      (group.items || []).forEach((item) => {
        const li = makeEl("li", "flex gap-3 py-3 first:pt-0 last:pb-0");
        const thumbLink = makeEl("a", "h-16 w-16 shrink-0 overflow-hidden rounded-lg border border-clay-border bg-cream-deep");
        thumbLink.href = item.url;
        if (item.thumb_url) {
          const img = makeEl("img", "h-full w-full object-cover");
          img.src = item.thumb_url;
          img.alt = item.name;
          img.loading = "lazy";
          thumbLink.append(img);
        }
        li.append(thumbLink);

        const info = makeEl("div", "min-w-0 flex-1 space-y-1.5");
        const titleRow = makeEl("div", "flex items-start justify-between gap-2");
        const nameLink = makeEl("a", "line-clamp-2 text-sm font-semibold leading-snug text-ink hover:text-cobalt hover:underline", item.name);
        nameLink.href = item.url;
        const removeBtn = makeEl("button", "shrink-0 cursor-pointer rounded p-0.5 text-ink-muted transition-colors hover:bg-cream-deep hover:text-terracotta", "×");
        removeBtn.type = "button";
        removeBtn.setAttribute("aria-label", drawer.dataset.removeAria || "Remove");
        removeBtn.addEventListener("click", () => setItemQuantity(item.product_id, 0));
        titleRow.append(nameLink, removeBtn);
        info.append(titleRow);

        const priceRow = makeEl("div", "flex flex-wrap items-center justify-between gap-2 text-xs");
        priceRow.append(makeEl("span", "text-ink-muted", item.unit_price_formatted));

        const stepper = makeEl("div", "inline-flex items-center overflow-hidden rounded-lg border border-clay-border bg-cream");
        const decBtn = makeEl("button", "flex h-7 w-7 cursor-pointer items-center justify-center text-sm font-bold text-ink hover:bg-cream-deep", "−");
        decBtn.type = "button";
        decBtn.setAttribute("aria-label", drawer.dataset.qtyDecAria || "Decrease");
        decBtn.addEventListener("click", () => setItemQuantity(item.product_id, item.quantity - 1));
        const qtySpan = makeEl("span", "min-w-[1.75rem] text-center text-xs font-semibold text-ink", String(item.quantity));
        const incBtn = makeEl("button", "flex h-7 w-7 cursor-pointer items-center justify-center text-sm font-bold text-ink hover:bg-cream-deep", "+");
        incBtn.type = "button";
        incBtn.setAttribute("aria-label", drawer.dataset.qtyIncAria || "Increase");
        incBtn.addEventListener("click", () => setItemQuantity(item.product_id, item.quantity + 1));
        stepper.append(decBtn, qtySpan, incBtn);
        priceRow.append(stepper);
        info.append(priceRow);

        if (item.warning === "sale_disabled") {
          info.append(makeEl("p", "text-xs font-medium text-terracotta", drawer.dataset.warnSaleDisabled || ""));
        } else if (item.warning === "insufficient_stock") {
          const msg = (drawer.dataset.warnStock || "").replace("__AVAIL__", String(item.stock_quantity));
          info.append(makeEl("p", "text-xs font-medium text-terracotta", msg));
        }

        li.append(info);
        list.append(li);
      });
      card.append(list);

      // Freeship progress bar
      if (group.subtotal_vnd > 0) {
        const shipBox = makeEl("div", "space-y-1.5 rounded-lg bg-cream-deep/75 p-2.5 text-xs");
        const shipText =
          group.freeship_remaining_vnd > 0
            ? (drawer.dataset.freeshipRemaining || "").replace("__AMOUNT__", group.freeship_remaining_formatted)
            : drawer.dataset.freeshipUnlocked || "";
        shipBox.append(makeEl("p", "font-medium text-pretty text-ink", shipText));
        const track = makeEl("div", "h-1.5 w-full overflow-hidden rounded-full bg-clay-border");
        const bar = makeEl("div", "h-full rounded-full bg-sage transition-all duration-300");
        bar.style.width = `${group.freeship_progress_pct}%`;
        track.append(bar);
        shipBox.append(track);
        card.append(shipBox);
      }

      const totals = makeEl("dl", "space-y-1 border-t border-clay-border/70 pt-2.5 text-xs");
      const subRow = makeEl("div", "flex justify-between gap-2 text-ink-muted");
      subRow.append(makeEl("dt", "", drawer.dataset.subtotalLabel || ""), makeEl("dd", "font-medium text-ink", group.subtotal_formatted));
      const shipRow = makeEl("div", "flex justify-between gap-2 text-ink-muted");
      shipRow.append(
        makeEl("dt", "", drawer.dataset.shippingLabel || ""),
        makeEl(
          "dd",
          group.shipping_fee_vnd === 0 ? "font-semibold text-sage" : "font-medium text-ink",
          group.shipping_fee_vnd === 0 ? drawer.dataset.shippingFree || "0" : group.shipping_fee_formatted,
        ),
      );
      const totRow = makeEl("div", "flex justify-between gap-2 pt-1 text-sm font-bold");
      totRow.append(makeEl("dt", "text-ink", drawer.dataset.workshopTotalLabel || ""), makeEl("dd", "text-cobalt", group.total_formatted));
      totals.append(subRow, shipRow, totRow);
      card.append(totals);

      bodyEl.append(card);
    });

    if (grandSubtotalEl instanceof HTMLElement) {
      grandSubtotalEl.textContent = preview.grand_subtotal_formatted || "0 đ";
    }
    if (grandShippingEl instanceof HTMLElement) {
      grandShippingEl.textContent =
        preview.grand_shipping_vnd === 0
          ? drawer.dataset.shippingFree || "0 đ"
          : preview.grand_shipping_formatted || "0 đ";
    }
    if (grandTotalEl instanceof HTMLElement) {
      grandTotalEl.textContent = preview.grand_total_formatted || "0 đ";
    }
    if (rfqLinkEl instanceof HTMLAnchorElement) {
      rfqLinkEl.href = preview.rfq_prefill_url || "/yeu-cau-bao-gia/tao";
    }
    if (footerEl instanceof HTMLElement) {
      footerEl.hidden = false;
    }
  }

  async function syncAndRender() {
    const items = readCart();
    updateBadges(items);
    if (items.length === 0) {
      renderEmpty();
      return;
    }
    if (activeController) {
      activeController.abort();
    }
    const controller = new AbortController();
    activeController = controller;

    if (bodyEl instanceof HTMLElement) {
      bodyEl.replaceChildren(
        makeEl("p", "py-8 text-center text-sm text-ink-muted", drawer.dataset.loading || "Loading..."),
      );
    }
    try {
      const res = await apiFetch(endpoint, {
        method: "POST",
        body: { items },
        signal: controller.signal,
      });
      if (controller.signal.aborted) {
        return;
      }
      renderPreview(res.data || {});
    } catch (err) {
      if (err && err.name === "AbortError") {
        return;
      }
      if (bodyEl instanceof HTMLElement) {
        const alert = makeEl("div", "alert-error text-pretty", drawer.dataset.errorSync || "Error");
        alert.setAttribute("role", "alert");
        bodyEl.replaceChildren(alert);
      }
    }
  }

  function openDrawer(triggerEl) {
    lastTrigger = triggerEl || document.activeElement;
    drawer.hidden = false;
    document.body.classList.add("overflow-hidden");
    toggleBtns.forEach((btn) => btn.setAttribute("aria-expanded", "true"));
    syncAndRender();
    if (closeBtn instanceof HTMLElement) {
      closeBtn.focus();
    }
  }

  function closeDrawer() {
    if (drawer.hidden) {
      return;
    }
    drawer.hidden = true;
    document.body.classList.remove("overflow-hidden");
    toggleBtns.forEach((btn) => btn.setAttribute("aria-expanded", "false"));
    if (lastTrigger instanceof HTMLElement) {
      lastTrigger.focus();
    }
  }

  toggleBtns.forEach((btn) => {
    btn.addEventListener("click", () => openDrawer(btn));
  });
  if (closeBtn instanceof HTMLElement) {
    closeBtn.addEventListener("click", closeDrawer);
  }
  if (backdrop instanceof HTMLElement) {
    backdrop.addEventListener("click", closeDrawer);
  }
  if (clearBtn instanceof HTMLElement) {
    clearBtn.addEventListener("click", () => {
      writeCart([]);
      updateBadges([]);
      renderEmpty();
    });
  }
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && !drawer.hidden) {
      closeDrawer();
    }
  });

  // Wire product detail page quick quantity stepper & add-to-cart button
  document.querySelectorAll("[data-cart-add-box]").forEach((box) => {
    if (!(box instanceof HTMLElement)) {
      return;
    }
    const productId = box.dataset.productId || "";
    const maxStock = Math.max(1, Number(box.dataset.maxStock || "1"));
    const qtyInput = box.querySelector("[data-cart-qty-input]");
    const decBtn = box.querySelector("[data-cart-qty-dec]");
    const incBtn = box.querySelector("[data-cart-qty-inc]");
    const addBtn = box.querySelector("[data-cart-add]");
    const feedback = box.querySelector("[data-cart-add-feedback]");

    const readQty = () => {
      if (!(qtyInput instanceof HTMLInputElement)) {
        return 1;
      }
      const val = Math.floor(Number(qtyInput.value));
      return Number.isFinite(val) ? Math.max(1, Math.min(maxStock, val)) : 1;
    };

    if (decBtn instanceof HTMLButtonElement && qtyInput instanceof HTMLInputElement) {
      decBtn.addEventListener("click", () => {
        qtyInput.value = String(Math.max(1, readQty() - 1));
      });
    }
    if (incBtn instanceof HTMLButtonElement && qtyInput instanceof HTMLInputElement) {
      incBtn.addEventListener("click", () => {
        qtyInput.value = String(Math.min(maxStock, readQty() + 1));
      });
    }
    if (addBtn instanceof HTMLButtonElement) {
      addBtn.addEventListener("click", () => {
        const qty = readQty();
        addItem(productId, qty);
        if (feedback instanceof HTMLElement) {
          feedback.textContent = (addBtn.dataset.addedTpl || "").replace("__QTY__", String(qty));
          feedback.hidden = false;
        }
        openDrawer(addBtn);
      });
    }
  });

  updateBadges(readCart());
  window.addEventListener("storage", (event) => {
    if (event.key === STORAGE_KEY) {
      const items = readCart();
      updateBadges(items);
      if (!drawer.hidden) {
        syncAndRender();
      }
    }
  });
  window.addEventListener("vcraft:cart-updated", () => {
    const items = readCart();
    updateBadges(items);
    if (!drawer.hidden) {
      syncAndRender();
    }
  });
}

initCart();
