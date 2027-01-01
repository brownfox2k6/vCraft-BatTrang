/** Management Board retail orders oversight interactions for /quan-tri/don-hang. */

import { ApiClientError, apiFetch } from "./api.js";

function initAdminOrders(root) {
  const statusEl = root.querySelector("[data-admin-orders-status]");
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

  root.querySelectorAll("[data-admin-cancel-form]").forEach((form) => {
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      const orderCode = form.dataset.orderCode || "";
      const input = form.elements.namedItem("cancel_reason");
      const reason = input instanceof HTMLInputElement ? input.value.trim() : "";
      if (cancelConfirm && !window.confirm(cancelConfirm)) {
        return;
      }
      const btn = form.querySelector("button[type='submit']");
      if (btn instanceof HTMLButtonElement) {
        btn.disabled = true;
      }
      try {
        await apiFetch(`/api/admin/orders/${encodeURIComponent(orderCode)}/cancel`, {
          method: "POST",
          body: { cancel_reason: reason },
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
}

document.querySelectorAll("[data-admin-orders-root]").forEach(initAdminOrders);
