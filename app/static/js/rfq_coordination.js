import { apiFetch } from "./api.js";

document.addEventListener("submit", async event => {
  const form = event.target.closest("[data-adjust-form], [data-invite-form]");
  if (!form) return;
  event.preventDefault();
  const panel = form.closest("#coordination");
  if (form.querySelector("fieldset").disabled || !form.reportValidity()) return;
  const inviting = form.matches("[data-invite-form]");
  const alert = panel.querySelector("[role=alert]");
  const refresh = panel.querySelector("[data-refresh]");
  alert.hidden = refresh.hidden = true;
  panel.querySelector("[data-feedback]").textContent = "";
  let body;
  if (inviting) {
    const ids = new FormData(form).getAll("workshop_ids");
    if (!ids.length || ids.length > 50) {
      alert.textContent = form.dataset.selection;
      alert.hidden = false;
      alert.focus();
      return;
    }
    body = { workshop_ids: ids };
  } else {
    const allocations = Array.from(form.querySelectorAll("input"), input => ({
      bid_id: input.name, quantity: input.valueAsNumber,
    })).filter(line => line.quantity > 0);
    body = { expected_version: Number(panel.dataset.version), allocations };
  }
  const fieldsets = panel.querySelectorAll("fieldset");
  for (const fields of fieldsets) fields.disabled = true;
  let saved = false;
  try {
    const action = inviting ? "invitations" : "allocations";
    const { data } = await apiFetch(`/api/admin/rfqs/${encodeURIComponent(panel.dataset.code)}/${action}`, {
      method: inviting ? "POST" : "PATCH", body,
    });
    saved = true;
    const response = await fetch(refresh.href, {cache: "no-store"});
    if (!response.ok) throw new Error();
    const updated = new DOMParser().parseFromString(await response.text(), "text/html").querySelector("#coordination");
    if (!updated) throw new Error();
    panel.replaceWith(updated);
    const feedback = updated.querySelector("[data-feedback]");
    feedback.textContent = inviting
      ? (data.invited_count ? updated.dataset.invited : updated.dataset.alreadyInvited)
      : updated.dataset.saved;
    feedback.focus();
  } catch (failure) {
    const invalid = inviting ? form.dataset.selection : panel.dataset.invalid;
    alert.textContent = saved ? panel.dataset.refreshSaved : failure.message || invalid;
    alert.hidden = false;
    alert.focus();
    refresh.hidden = !saved && failure.status !== 409;
    for (const fields of fieldsets) fields.disabled = !refresh.hidden;
  }
});
