import { apiFetch } from "./api.js";

for (const panel of document.querySelectorAll("[data-production]")) {
  const base = "/api/artisan/rfq-allocations/" + panel.dataset.production;
  const start = panel.querySelector("[data-start]");
  const form = panel.querySelector("[data-progress]");
  const fields = form.querySelector("fieldset");
  const trace = panel.querySelector("[data-trace]");
  const feedback = panel.querySelector("[data-feedback]");
  const error = panel.querySelector("[role=alert]");
  const photo = form.elements.namedItem("photo");
  const stage = form.elements.namedItem("stage");
  const quantity = form.elements.namedItem("completed_quantity");
  let uploadedPhoto;
  photo.addEventListener("change", () => { uploadedPhoto = undefined; });

  async function save(starting) {
    if (start.disabled) return;
    start.disabled = fields.disabled = true;
    error.hidden = true;
    feedback.textContent = "";
    try {
      let body;
      if (!starting) {
        body = { stage: stage.value, completed_quantity: quantity.valueAsNumber };
        for (const input of fields.querySelectorAll("[name^=milestone_]")) {
          if (input.value.trim()) body[input.name] = input.value.trim();
        }
        if (photo.files.length) {
          if (!uploadedPhoto) {
            const upload = new FormData();
            upload.append("category", "milestone");
            upload.append("files", photo.files[0]);
            const result = await apiFetch("/api/media/upload", {method: "POST", body: upload});
            uploadedPhoto = result.data[0].id;
          }
          body.milestone_media_id = uploadedPhoto;
        }
      }
      const {data} = await apiFetch(base + (starting ? "/start-production" : "/progress"), {
        method: starting ? "POST" : "PATCH", body,
      });
      form.reset();
      uploadedPhoto = undefined;
      stage.value = data.stage;
      quantity.value = data.completed_quantity;
      panel.querySelector("[data-done]").textContent = data.completed_quantity;
      panel.querySelector("[data-stage-label]").textContent = stage.selectedOptions[0].textContent;
      panel.closest("[data-code]").querySelector("[data-request-status]").textContent =
        data.rfq_status === "delivered" ? panel.dataset.delivered : panel.dataset.inProduction;
      trace.href = "/lo-gom/" + encodeURIComponent(data.batch_code);
      trace.querySelector("span").textContent = data.batch_code;
      trace.hidden = false;
      start.hidden = true;
      form.hidden = data.stage === "delivered";
      feedback.textContent = panel.dataset.saved;
    } catch (failure) {
      error.textContent = failure.message || panel.dataset.error;
      error.hidden = false;
    } finally {
      start.disabled = fields.disabled = false;
    }
  }

  start.addEventListener("click", () => save(true));
  form.addEventListener("submit", event => {
    event.preventDefault();
    if (form.reportValidity()) save(false);
  });
}
