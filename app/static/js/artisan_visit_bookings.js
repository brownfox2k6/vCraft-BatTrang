import { apiFetch, ApiClientError } from "./api.js";

for (const form of document.querySelectorAll("form[data-visit]")) {
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const status = event.submitter?.value;
    if (!status || (status === "cancelled" && !window.confirm(form.dataset.cancel))) return;
    const error = form.querySelector('[role="alert"]');
    error.hidden = true;
    const buttons = form.querySelectorAll("button");
    buttons.forEach((button) => { button.disabled = true; });
    try {
      await apiFetch(`/api/artisan/bookings/${form.dataset.visit}`, {
        method: "PATCH",
        body: { status, artisan_note: form.elements.artisan_note.value.trim() },
      });
      window.location.reload();
    } catch (exc) {
      error.textContent = (exc instanceof ApiClientError && exc.message) || form.dataset.error;
      error.hidden = false;
      buttons.forEach((button) => { button.disabled = false; });
    }
  });
}
