import { apiFetch } from "./api.js";

const page = document.querySelector("#rfq-compare");
const cards = Array.from(page.querySelectorAll("[data-workshop]"));
const inputs = cards.map(card => card.querySelector("[data-quantity]")).filter(Boolean);
const mode = page.querySelector("[data-mode]");
const accept = page.querySelector("[data-accept]");
const required = Number(page.dataset.required);
const en = document.documentElement.lang === "en";
const number = new Intl.NumberFormat(en ? "en-US" : "vi-VN");
const warning = page.querySelector("[data-warning]");
const lateWarning = page.querySelector("[data-plan-late]");
const dialog = page.querySelector("dialog");
const confirmPlan = dialog?.querySelector("[data-confirm-plan]");
const reload = page.querySelector("[data-reload]");
let reviewedAllocations = [];
let revision = 0;

function message(text) {
  warning.textContent = text;
  warning.hidden = !text;
}

function display(total, formattedCost, count, days) {
  page.querySelector("[data-total]").textContent = number.format(total);
  page.querySelector("[data-cost]").textContent = formattedCost;
  page.querySelector("[data-lead]").textContent = days || "—";
  const late = days - Number(page.dataset.daysAvailable);
  lateWarning.hidden = !(late > 0);
  lateWarning.textContent = late > 0 ? page.dataset.late.replace("{days}", late) : "";
  page.querySelector("[data-plan-title]").textContent = page.dataset.plan.replace("{count}", number.format(count));
  const difference = required - total;
  const template = difference > 0 ? page.dataset.short : page.dataset.excess;
  message(difference ? template.replace("{count}", number.format(Math.abs(difference))) : "");
}

async function simulate(manual) {
  const current = ++revision;
  if (accept) accept.disabled = true;
  const body = { mode: mode.value };
  if (manual) {
    if (inputs.some(input => !input.validity.valid)) {
      page.querySelector("[data-total]").textContent = "—";
      page.querySelector("[data-cost]").textContent = "—";
      page.querySelector("[data-lead]").textContent = "—";
      lateWarning.hidden = true;
      message(page.dataset.invalid);
      return;
    }
    let total = 0;
    let cost = 0n;
    let days = 0;
    const allocations = [];
    for (const card of cards) {
      const quantity = card.querySelector("[data-quantity]").valueAsNumber;
      total += quantity;
      cost += BigInt(quantity) * BigInt(card.dataset.price);
      if (quantity) {
        allocations.push({ workshop_id: card.dataset.workshop, quantity });
        days = Math.max(days, Number(card.dataset.days));
      }
    }
    display(total, number.format(cost) + (en ? " VND" : " đ"), allocations.length, days);
    if (total !== required) return;
    body.manual_allocations = allocations;
  }
  try {
    const { data, meta } = await apiFetch(`/api/rfqs/${page.dataset.code}/simulate-allocation`, { method: "POST", body });
    if (current !== revision) return;
    for (const input of inputs) {
      input.value = data.allocations[input.closest("[data-workshop]").dataset.workshop] || 0;
    }
    display(data.total_quantity, meta.formatted_cost, Object.keys(data.allocations).length, data.lead_time_days);
    if (accept) accept.disabled = !inputs.length || !data.is_sufficient;
  } catch (error) {
    if (current === revision) message(error.message || page.dataset.invalid);
  }
}

mode?.addEventListener("change", () => simulate(false));
for (const input of inputs) input.addEventListener("input", () => simulate(true));

accept?.addEventListener("click", () => {
  const list = page.querySelector("[data-review]");
  list.replaceChildren();
  reviewedAllocations = [];
  for (const input of inputs) {
    if (!input.valueAsNumber) continue;
    const card = input.closest("[data-workshop]");
    reviewedAllocations.push({
      bid_id: card.dataset.bid,
      expected_bid_version: Number(card.dataset.version),
      quantity: input.valueAsNumber,
    });
    const item = document.createElement("li");
    const name = card.querySelector("[data-shop-name]").textContent.trim();
    const price = number.format(BigInt(card.dataset.price)) + (en ? "\u00a0VND" : "\u00a0đ");
    const lead = card.dataset.days + "\u00a0" + page.dataset.daysLabel;
    item.textContent = [name, number.format(input.valueAsNumber) + " × " + price, lead].join(" · ");
    list.append(item);
  }
  dialog.showModal();
});

confirmPlan?.addEventListener("click", async () => {
  if (confirmPlan.disabled) return;
  confirmPlan.disabled = true;
  const close = dialog.querySelector("button:not([data-confirm-plan])");
  close.disabled = true;
  try {
    await apiFetch(`/api/rfqs/${page.dataset.code}/accept`, {
      method: "POST",
      body: { expected_version: Number(page.dataset.version), allocations: reviewedAllocations },
    });
    location.reload();
  } catch (error) {
    dialog.close();
    message(error.message || page.dataset.invalid);
    if (error.status === 409) {
      accept.disabled = true;
      for (const input of inputs) input.disabled = true;
      mode.disabled = true;
      reload.hidden = false;
      reload.focus();
    }
    confirmPlan.disabled = close.disabled = false;
  }
});
dialog?.addEventListener("cancel", event => {
  if (confirmPlan.disabled) event.preventDefault();
});
reload?.addEventListener("click", () => location.reload());

const cancel = page.querySelector("[data-cancel]");
cancel?.addEventListener("click", async () => {
  if (!window.confirm(cancel.dataset.confirm)) return;
  cancel.disabled = true;
  try {
    await apiFetch(`/api/rfqs/${page.dataset.code}/cancel`, { method: "POST" });
    location.reload();
  } catch (error) {
    message(error.message || page.dataset.invalid);
    cancel.disabled = false;
  }
});
