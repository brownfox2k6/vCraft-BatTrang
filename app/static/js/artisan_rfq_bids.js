import { apiFetch } from "./api.js";

const inbox = document.querySelector("#bid-inbox");
const labels = inbox.dataset;
const en = document.documentElement.lang === "en";
const numbers = new Intl.NumberFormat(en ? "en-US" : "vi-VN");

for (const form of inbox.querySelectorAll("[data-bid-form]")) {
  const card = form.closest("[data-code]");
  const field = (name) => form.elements.namedItem(name);
  const estimate = form.querySelector("[data-total]");
  function updateEstimate() {
    const price = field("unit_price_vnd");
    const quantity = field("max_quantity");
    estimate.textContent = "—";
    if ([price, quantity].every(input => /^[0-9]+$/.test(input.value) && input.validity.valid)) {
      const total = BigInt(price.value) * BigInt(quantity.value);
      estimate.textContent = numbers.format(total) + (en ? " VND" : " đ");
    }
  }
  form.addEventListener("input", updateEstimate);
  updateEstimate();

  const submit = form.querySelector('[type="submit"]');
  if (!submit) continue;
  const withdraw = form.querySelector("[data-withdraw]");
  const error = form.querySelector("[role=alert]");
  const feedback = form.querySelector("[data-feedback]");
  const fields = form.querySelector("fieldset");
  async function mutate(method, body) {
    if (submit.disabled) return;
    fields.disabled = submit.disabled = withdraw.disabled = true;
    error.hidden = true;
    feedback.textContent = "";
    try {
      const { data } = await apiFetch(`/api/rfqs/${card.dataset.code}/bids`, { method, body });
      const active = data.my_bid.status === "active";
      form.dataset.state = data.my_bid.status;
      card.querySelector("[data-request-status]").textContent = labels.bidding;
      card.querySelector("[data-bid-status]").textContent = active ? labels.active : labels.withdrawn;
      submit.textContent = active ? labels.revise : labels.submit;
      withdraw.hidden = !active;
      feedback.textContent = active ? labels.active : labels.withdrawn;
      // Withdrawal discards unsaved edits and restores the last acknowledged terms.
      if (!active) form.reset();
      else {
        for (const input of fields.querySelectorAll("input, textarea")) input.defaultValue = input.value;
      }
      updateEstimate();
    } catch (failure) {
      error.textContent = failure.message || labels.error;
      error.hidden = false;
    } finally {
      fields.disabled = submit.disabled = withdraw.disabled = false;
    }
  }
  form.addEventListener("submit", event => {
    event.preventDefault();
    if (!form.reportValidity()) return;
    const body = {};
    for (const name of ["unit_price_vnd","max_quantity","lead_time_days"]) {
      const input = field(name);
      if (!/^[0-9]+$/.test(input.value) || BigInt(input.value) > BigInt(input.max)) {
        input.setCustomValidity(labels.error);
        input.reportValidity();
        input.setCustomValidity("");
        return;
      }
      body[name] = input.value;
    }
    for (const name of ["notes_vi","notes_en"]) body[name] = field(name).value.trim() || null;
    mutate(form.dataset.state === "active" ? "PATCH" : "POST", body);
  });
  withdraw.addEventListener("click", () => mutate("DELETE"));
}
