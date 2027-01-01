/** Artisan retail order management interactions for /nghe-nhan/don-hang. */

import { ApiClientError, apiFetch } from "./api.js";

function initArtisanOrders(root) {
  const statusEl = root.querySelector("[data-artisan-orders-status]");
  const cancelConfirm = root.dataset.cancelConfirm || "";
  const actionFailed = root.dataset.actionFailed || "";

  function setStatus(message, isError = false) {
    if (!(statusEl instanceof HTMLElement)) {
      return;
    }
    statusEl.textContent = message || "";
    statusEl.hidden = !message;
    statusEl.className = isError ? "alert-error text-pretty" : "alert-success text-pretty";
    statusEl.setAttribute("role", isError ? "alert" : "status");
    if (isError) {
      statusEl.removeAttribute("aria-live");
    } else {
      statusEl.setAttribute("aria-live", "polite");
    }
  }

  root.querySelectorAll("[data-batch-link-form]").forEach((form) => {
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      const orderCode = form.dataset.orderCode || "";
      const itemId = form.dataset.itemId || "";
      const select = form.elements.namedItem("batch_id");
      const batchId = select instanceof HTMLSelectElement ? select.value || null : null;
      const btn = form.querySelector("button[type='submit']");
      if (btn instanceof HTMLButtonElement) {
        btn.disabled = true;
      }
      try {
        const result = await apiFetch(
          `/api/artisan/orders/${encodeURIComponent(orderCode)}/items/${encodeURIComponent(itemId)}/batch`,
          { method: "PATCH", body: { batch_id: batchId } }
        );
        setStatus(result.meta?.message || "", false);
      } catch (error) {
        setStatus(error instanceof ApiClientError && error.message ? error.message : actionFailed, true);
      } finally {
        if (btn instanceof HTMLButtonElement) {
          btn.disabled = false;
        }
      }
    });
  });

  root.querySelectorAll("[data-confirm-payment-form]").forEach((form) => {
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      const orderCode = form.dataset.orderCode || "";
      const input = form.elements.namedItem("payment_reference");
      const reference = input instanceof HTMLInputElement ? input.value.trim() : "";
      const btn = form.querySelector("button[type='submit']");
      if (btn instanceof HTMLButtonElement) {
        btn.disabled = true;
      }
      try {
        await apiFetch(`/api/artisan/orders/${encodeURIComponent(orderCode)}/confirm-payment`, {
          method: "POST",
          body: { payment_reference: reference },
        });
        window.location.reload();
      } catch (error) {
        setStatus(error instanceof ApiClientError && error.message ? error.message : actionFailed, true);
        if (btn instanceof HTMLButtonElement) {
          btn.disabled = false;
        }
      }
    });
  });

  root.querySelectorAll("[data-status-btn]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const orderCode = btn.dataset.orderCode || "";
      const nextStatus = btn.dataset.nextStatus || "";
      btn.disabled = true;
      try {
        await apiFetch(`/api/artisan/orders/${encodeURIComponent(orderCode)}/status`, {
          method: "PATCH",
          body: { status: nextStatus },
        });
        window.location.reload();
      } catch (error) {
        setStatus(error instanceof ApiClientError && error.message ? error.message : actionFailed, true);
        btn.disabled = false;
      }
    });
  });

  root.querySelectorAll("[data-artisan-cancel-btn]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      if (cancelConfirm && !window.confirm(cancelConfirm)) {
        return;
      }
      const orderCode = btn.dataset.orderCode || "";
      btn.disabled = true;
      try {
        await apiFetch(`/api/artisan/orders/${encodeURIComponent(orderCode)}/status`, {
          method: "PATCH",
          body: { status: "cancelled" },
        });
        window.location.reload();
      } catch (error) {
        setStatus(error instanceof ApiClientError && error.message ? error.message : actionFailed, true);
        btn.disabled = false;
      }
    });
  });
}

document.querySelectorAll("[data-artisan-orders-root]").forEach(initArtisanOrders);
