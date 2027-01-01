/** Order detail interactions (clipboard copy & buyer cancellation) for /don-hang/{code}. */

import { ApiClientError, apiFetch } from "./api.js";

function copyTextFallback(text) {
  const textarea = document.createElement("textarea");
  textarea.value = text;
  textarea.setAttribute("readonly", "");
  textarea.style.position = "fixed";
  textarea.style.opacity = "0";
  document.body.appendChild(textarea);
  textarea.select();
  try {
    document.execCommand("copy");
  } finally {
    document.body.removeChild(textarea);
  }
}

function initOrderDetail(root) {
  const orderCode = root.dataset.orderCode || "";
  const copyLabel = root.dataset.copyLabel || "Copy";
  const copiedLabel = root.dataset.copiedLabel || "Copied";
  const cancelConfirm = root.dataset.cancelConfirm || "";
  const actionFailed = root.dataset.actionFailed || "";
  const feedbackEl = root.querySelector("[data-order-detail-feedback]");

  function showError(message) {
    if (feedbackEl instanceof HTMLElement) {
      feedbackEl.textContent = message || actionFailed;
      feedbackEl.hidden = false;
    }
  }

  root.querySelectorAll("[data-copy-value]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const value = btn.dataset.copyValue || "";
      if (!value) {
        return;
      }
      try {
        if (navigator.clipboard?.writeText) {
          await navigator.clipboard.writeText(value);
        } else {
          copyTextFallback(value);
        }
      } catch {
        copyTextFallback(value);
      }
      btn.textContent = copiedLabel;
      window.setTimeout(() => {
        btn.textContent = copyLabel;
      }, 1800);
    });
  });

  const cancelBtn = root.querySelector("[data-order-cancel-btn]");
  if (cancelBtn instanceof HTMLButtonElement && orderCode) {
    cancelBtn.addEventListener("click", async () => {
      if (cancelConfirm && !window.confirm(cancelConfirm)) {
        return;
      }
      cancelBtn.disabled = true;
      try {
        await apiFetch(`/api/orders/${encodeURIComponent(orderCode)}/cancel`, {
          method: "POST",
        });
        window.location.reload();
      } catch (error) {
        showError(error instanceof ApiClientError && error.message ? error.message : actionFailed);
        cancelBtn.disabled = false;
      }
    });
  }
}

document.querySelectorAll("[data-order-detail-root]").forEach(initOrderDetail);
