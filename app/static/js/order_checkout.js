/** Retail checkout controller for /dat-hang hydrated from localStorage vcraft_cart_v1. */

import { ApiClientError, apiFetch } from "./api.js";

const STORAGE_KEY = "vcraft_cart_v1";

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
          entry.quantity > 0
      )
      .slice(0, 50)
      .map((entry) => ({
        product_id: entry.product_id.trim(),
        quantity: entry.quantity,
      }));
  } catch {
    return [];
  }
}

function readI18n() {
  const el = document.getElementById("checkout-i18n");
  if (!el?.textContent) {
    return null;
  }
  try {
    return JSON.parse(el.textContent);
  } catch {
    return null;
  }
}

function makeEl(tag, className = "", text = null) {
  const el = document.createElement(tag);
  if (className) {
    el.className = className;
  }
  if (text !== null) {
    el.textContent = String(text);
  }
  return el;
}

function setFieldError(form, field, message) {
  const input = form.elements.namedItem(field);
  if (input instanceof HTMLElement) {
    if (message) {
      input.setAttribute("aria-invalid", "true");
      input.classList.add("form-input-error");
    } else {
      input.removeAttribute("aria-invalid");
      input.classList.remove("form-input-error");
    }
  }
  const errorEl = form.querySelector(`[data-field-error="${field}"]`);
  if (errorEl instanceof HTMLElement) {
    errorEl.textContent = message || "";
    errorEl.hidden = !message;
  }
}

function clearErrors(form, alertEl) {
  alertEl.textContent = "";
  alertEl.hidden = true;
  ["recipient_name", "recipient_phone", "shipping_address", "buyer_note", "payment_method"].forEach(
    (name) => setFieldError(form, name, "")
  );
}

function initCheckout(root) {
  const i18n = readI18n();
  if (!i18n) {
    return;
  }
  const emptyEl = root.querySelector("[data-checkout-empty]");
  const layoutEl = root.querySelector("[data-checkout-layout]");
  const alertEl = root.querySelector("[data-checkout-alert]");
  const form = root.querySelector("[data-checkout-form]");
  const groupsEl = root.querySelector("[data-checkout-groups]");
  const grandTotalEl = root.querySelector("[data-checkout-grand-total]");
  const submitBtn = root.querySelector("[data-checkout-submit]");
  const vietqrRadio = root.querySelector("[data-vietqr-radio]");
  const vietqrLabel = root.querySelector("[data-vietqr-option-label]");
  const vietqrDisabledNote = root.querySelector("[data-vietqr-disabled-note]");

  let cartItems = readCart();
  let idempotencyKey =
    typeof window.crypto?.randomUUID === "function"
      ? window.crypto.randomUUID()
      : `${Date.now()}-${Math.random().toString(16).slice(2)}`;

  function showAlert(message) {
    alertEl.textContent = message || "";
    alertEl.hidden = !message;
  }

  function renderPreview(preview) {
    groupsEl.replaceChildren();
    const groups = Array.isArray(preview.groups) ? preview.groups : [];
    if (groups.length === 0) {
      emptyEl.hidden = false;
      layoutEl.hidden = true;
      return;
    }
    emptyEl.hidden = true;
    layoutEl.hidden = false;

    const allSupportVietqr = groups.every((group) => Boolean(group.supports_vietqr));
    if (vietqrRadio instanceof HTMLInputElement) {
      vietqrRadio.disabled = !allSupportVietqr;
      if (!allSupportVietqr) {
        if (vietqrRadio.checked) {
          const codRadio = form.querySelector('input[name="payment_method"][value="cod"]');
          if (codRadio instanceof HTMLInputElement) {
            codRadio.checked = true;
          }
        }
        vietqrDisabledNote.hidden = false;
        vietqrLabel.classList.add("opacity-60", "cursor-not-allowed");
        vietqrLabel.classList.remove("cursor-pointer");
      } else {
        vietqrDisabledNote.hidden = true;
        vietqrLabel.classList.remove("opacity-60", "cursor-not-allowed");
        vietqrLabel.classList.add("cursor-pointer");
      }
    }

    const warnings = Array.isArray(preview.warnings) ? preview.warnings : [];
    if (warnings.some((entry) => entry && entry.warning === "unavailable")) {
      showAlert(i18n.warnings.unavailable || "");
    } else {
      showAlert("");
    }

    groups.forEach((group) => {
      const card = makeEl("div", "surface-subtle space-y-3 p-4");
      const header = makeEl("div", "flex flex-wrap items-center justify-between gap-2");
      header.appendChild(makeEl("h3", "font-display text-base font-bold text-ink", group.workshop_name));
      if (group.supports_vietqr) {
        header.appendChild(
          makeEl(
            "span",
            "rounded-full bg-cobalt-soft px-2.5 py-0.5 text-[11px] font-semibold text-cobalt",
            i18n.vietqrBadge
          )
        );
      }
      card.appendChild(header);

      const list = makeEl("ul", "divide-y divide-clay-border/60 text-sm");
      (group.items || []).forEach((item) => {
        const row = makeEl("li", "space-y-1 py-2");
        const top = makeEl("div", "flex items-start justify-between gap-2");
        top.appendChild(makeEl("span", "min-w-0 text-ink break-words", `${item.name} × ${item.quantity}`));
        top.appendChild(makeEl("span", "shrink-0 font-medium text-ink", item.line_total_formatted));
        row.appendChild(top);
        if (item.warning === "sale_disabled") {
          row.appendChild(makeEl("p", "text-xs font-medium text-terracotta", i18n.warnings.sale_disabled));
        } else if (item.warning === "insufficient_stock") {
          const msg = String(i18n.warnings.insufficient_stock || "").replace(
            "{available}",
            String(item.stock_quantity)
          );
          row.appendChild(makeEl("p", "text-xs font-medium text-terracotta", msg));
        }
        list.appendChild(row);
      });
      card.appendChild(list);

      const totals = makeEl("dl", "space-y-1 border-t border-clay-border/60 pt-2.5 text-xs");
      const addRow = (label, value, strong = false) => {
        const line = makeEl("div", "flex justify-between gap-2");
        line.appendChild(makeEl("dt", strong ? "font-semibold text-ink" : "text-ink-muted", label));
        line.appendChild(makeEl("dd", strong ? "font-bold text-cobalt" : "font-medium text-ink", value));
        totals.appendChild(line);
      };
      addRow(i18n.subtotalLabel, group.subtotal_formatted);
      addRow(
        i18n.shippingLabel,
        group.shipping_fee_vnd === 0 ? i18n.shippingFree : group.shipping_fee_formatted
      );
      addRow(i18n.totalLabel, group.total_formatted, true);
      card.appendChild(totals);
      groupsEl.appendChild(card);
    });

    grandTotalEl.textContent = preview.grand_total_formatted || "0 đ";
  }

  async function loadPreview() {
    cartItems = readCart();
    if (cartItems.length === 0) {
      emptyEl.hidden = false;
      layoutEl.hidden = true;
      return;
    }
    try {
      const result = await apiFetch("/api/cart/preview", {
        method: "POST",
        body: { items: cartItems },
      });
      renderPreview(result.data);
    } catch (error) {
      emptyEl.hidden = true;
      layoutEl.hidden = false;
      showAlert(error instanceof ApiClientError && error.message ? error.message : i18n.actionFailed);
    }
  }

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    clearErrors(form, alertEl);

    const formData = new FormData(form);
    const recipientName = String(formData.get("recipient_name") || "").trim();
    const recipientPhone = String(formData.get("recipient_phone") || "").trim();
    const shippingAddress = String(formData.get("shipping_address") || "").trim();
    const buyerNote = String(formData.get("buyer_note") || "").trim();
    const paymentMethod = String(formData.get("payment_method") || "cod");

    let hasClientError = false;
    if (recipientName.length < 2) {
      setFieldError(form, "recipient_name", i18n.errors.recipient_name);
      hasClientError = true;
    }
    if (recipientPhone.replace(/\D/g, "").length < 8) {
      setFieldError(form, "recipient_phone", i18n.errors.recipient_phone);
      hasClientError = true;
    }
    if (shippingAddress.length < 5) {
      setFieldError(form, "shipping_address", i18n.errors.shipping_address);
      hasClientError = true;
    }
    if (buyerNote.length > 500) {
      setFieldError(form, "buyer_note", i18n.errors.buyer_note);
      hasClientError = true;
    }
    if (hasClientError) {
      return;
    }

    submitBtn.disabled = true;
    submitBtn.textContent = i18n.submittingOrder;
    try {
      const result = await apiFetch("/api/orders", {
        method: "POST",
        headers: { "Idempotency-Key": idempotencyKey },
        body: {
          recipient_name: recipientName,
          recipient_phone: recipientPhone,
          shipping_address: shippingAddress,
          buyer_note: buyerNote || null,
          payment_method: paymentMethod,
          items: cartItems,
        },
      });
      const created = Array.isArray(result.data) ? result.data : [];
      window.localStorage.removeItem(STORAGE_KEY);
      window.dispatchEvent(new CustomEvent("vcraft:cart-updated"));
      if (created.length === 1 && created[0].order_code) {
        window.location.href = `/don-hang/${encodeURIComponent(created[0].order_code)}`;
      } else if (created.length > 1) {
        const codes = created.map((o) => o.order_code).join(",");
        window.location.href = `/don-hang?created=${encodeURIComponent(codes)}`;
      } else {
        window.location.href = "/don-hang";
      }
    } catch (error) {
      if (error instanceof ApiClientError && error.fieldErrors) {
        Object.entries(error.fieldErrors).forEach(([field, msg]) => setFieldError(form, field, msg));
      }
      showAlert(error instanceof ApiClientError && error.message ? error.message : i18n.actionFailed);
      submitBtn.disabled = false;
      submitBtn.textContent = i18n.submitOrder;
    }
  });

  void loadPreview();
}

document.querySelectorAll("[data-order-checkout-root]").forEach(initCheckout);
