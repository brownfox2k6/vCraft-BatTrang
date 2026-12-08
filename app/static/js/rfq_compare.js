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
let revision = 0;

function message(text) {
  warning.textContent = text;
  warning.hidden = !text;
}

function display(total, formattedCost, count, days) {
  page.querySelector("[data-total]").textContent = number.format(total);
  page.querySelector("[data-cost]").textContent = formattedCost;
  page.querySelector("[data-lead]").textContent = days || "—";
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
  for (const input of inputs) {
    if (!input.valueAsNumber) continue;
    const item = document.createElement("li");
    const name = input.closest("[data-workshop]").querySelector("[data-shop-name]").textContent.trim();
    item.textContent = name + " · " + number.format(input.valueAsNumber);
    list.append(item);
  }
  page.querySelector("dialog").showModal();
});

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
