import { apiFetch } from "./api.js";

document.addEventListener("submit", async event => {
  const form = event.target.closest("[data-adjust-form]");
  if (!form) return;
  event.preventDefault();
  const panel = form.closest("#coordination");
  const fields = form.querySelector("fieldset");
  if (fields.disabled || !form.reportValidity()) return;
  const allocations = Array.from(form.querySelectorAll("input"), input => ({
    bid_id: input.name, quantity: input.valueAsNumber,
  })).filter(line => line.quantity > 0);

  const alert = panel.querySelector("[role=alert]");
  const refresh = panel.querySelector("[data-refresh]");
  alert.hidden = refresh.hidden = true;
  panel.querySelector("[data-feedback]").textContent = "";
  fields.disabled = true;
  let saved = false;
  try {
    await apiFetch("/api/admin/rfqs/" + encodeURIComponent(panel.dataset.code) + "/allocations", {
      method: "PATCH", body: {expected_version: Number(panel.dataset.version), allocations},
    });
    saved = true;
    const response = await fetch(refresh.href, {cache: "no-store"});
    if (!response.ok) throw new Error();
    const updated = new DOMParser().parseFromString(await response.text(), "text/html").querySelector("#coordination");
    if (!updated) throw new Error();
    panel.replaceWith(updated);
    updated.querySelector("[data-feedback]").textContent = updated.dataset.saved;
    updated.querySelector("summary")?.focus();
  } catch (failure) {
    alert.textContent = saved ? panel.dataset.refreshSaved : failure.message || panel.dataset.invalid;
    alert.hidden = false;
    refresh.hidden = !saved && failure.status !== 409;
    fields.disabled = !refresh.hidden;
  }
});
