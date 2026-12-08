import { apiFetch } from "./api.js";

const form = document.querySelector("#rfq-form");
const alert = form.querySelector("[role=alert]");
const shops = form.querySelector("[data-shops]");
let code = form.dataset.code;
let busy = false;

function showError(message) {
  alert.textContent = message || form.dataset.error;
  alert.hidden = false;
}

function setBusy(value) {
  busy = value;
  for (const button of form.querySelectorAll("button")) button.disabled = value;
  form.setAttribute("aria-busy", String(value));
}

for (const radio of form.querySelectorAll("[name=audience]")) {
  radio.addEventListener("change", () => {
    shops.hidden = radio.value === "all";
  });
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (busy) return;
  alert.hidden = true;
  const data = new FormData(form);
  const file = data.get("file");
  if (file?.name && file.size > 10 * 1024 * 1024) return showError(form.dataset.size);
  if (file?.name && !/\.(png|jpe?g|pdf)$/i.test(file.name)) return showError(form.dataset.format);

  const payload = {};
  for (const key of ["title_vi","title_en","description_vi","description_en","glaze_requirement","category_id","source_product_id","deadline"]) {
    payload[key] = data.get(key)?.trim() || null;
  }
  payload.quantity = Number(data.get("quantity"));
  payload.custom_logo_required = data.has("custom_logo_required");
  payload.target_workshop_ids = data.get("audience") === "all" ? null : data.getAll("shop");
  if (payload.target_workshop_ids?.length === 0) return showError(form.dataset.targets);
  setBusy(true);
  try {
    const send = event.submitter?.value === "send";
    const direct = send && !code && !file?.name;
    const saved = await apiFetch(code ? `/api/rfqs/${code}` : "/api/rfqs", {
      method: code ? "PATCH" : "POST",
      body: direct ? {...payload, action:"send"} : payload,
    });
    code = saved.data.rfq_code;
    const detail = `/yeu-cau-bao-gia/${code}`;
    history.replaceState(null, "", detail);
    if (file?.name) {
      const body = new FormData();
      body.append("file", file);
      await apiFetch(`/api/rfqs/${code}/attachment`, { method:"POST", body });
      form.elements.file.value = "";
    }
    if (send && !direct) await apiFetch(`/api/rfqs/${code}/send`, { method:"POST" });
    location.replace(detail);
  } catch (error) {
    showError(error.message);
  } finally {
    setBusy(false);
  }
});

const cancel = form.querySelector("[data-cancel]");
cancel?.addEventListener("click", async () => {
  if (busy || !window.confirm(cancel.dataset.confirm)) return;
  setBusy(true);
  try {
    await apiFetch(`/api/rfqs/${code}/cancel`, {method:"POST"});
    location.reload();
  } catch (error) {
    showError(error.message);
  } finally {
    setBusy(false);
  }
});
