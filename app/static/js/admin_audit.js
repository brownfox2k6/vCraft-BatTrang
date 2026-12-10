import { apiFetch } from "./api.js";

const audit = document.querySelector("#audit");
const form = audit.querySelector("form");
const table = audit.querySelector("table");
const body = table.tBodies[0];
const template = document.querySelector("#audit-row");
const previous = audit.querySelector("[data-prev]");
const next = audit.querySelector("[data-next]");
const status = audit.querySelector("[role=status]");
const error = audit.querySelector("[role=alert]");
const limit = Number(audit.dataset.limit);
let total = Number(audit.dataset.total);
let offset = 0;
let filters = new URLSearchParams();
let pending;

function showPage(entries) {
  const rows = entries.map(entry => {
    const row = template.content.firstElementChild.cloneNode(true);
    const time = row.querySelector("[data-time]");
    time.dateTime = entry.created_at;
    time.textContent = entry.created_at_display;
    row.querySelector("[data-action]").textContent = entry.action;
    row.querySelector("[data-actor]").textContent = entry.actor_email || "—";
    row.querySelector("[data-type]").textContent = entry.target_type || "—";
    row.querySelector("[data-id]").textContent = entry.target_id || "";
    return row;
  });
  body.replaceChildren(...rows);
  table.hidden = !rows.length;
  status.textContent = rows.length ? audit.dataset.range.replace("{first}", offset + 1)
    .replace("{last}", offset + rows.length).replace("{total}", total) : audit.dataset.empty;
}

async function loadPage(wanted, selected) {
  pending?.abort();
  const request = new AbortController();
  pending = request;
  previous.disabled = next.disabled = true;
  error.hidden = true;
  const previousStatus = status.textContent;
  status.textContent = audit.dataset.loading;
  const query = new URLSearchParams(selected);
  query.set("limit", limit);
  query.set("offset", wanted);
  try {
    const result = await apiFetch("/api/admin/audit-logs?" + query, {signal: request.signal});
    if (request.signal.aborted) return;
    offset = wanted;
    total = result.meta.total;
    filters = selected;
    showPage(result.data);
  } catch (failure) {
    if (request.signal.aborted) return;
    status.textContent = previousStatus === audit.dataset.loading ? "" : previousStatus;
    error.textContent = failure.message || audit.dataset.failed;
    error.hidden = false;
  } finally {
    if (!request.signal.aborted) {
      previous.disabled = offset === 0;
      next.disabled = offset + limit >= total;
    }
  }
}

form.addEventListener("submit", event => {
  event.preventDefault();
  const selected = new URLSearchParams();
  for (const [key, value] of new FormData(form)) {
    if (value.trim()) selected.set(key, value.trim());
  }
  loadPage(0, selected);
});
form.elements.from_date.addEventListener("input", () => {
  form.elements.to_date.min = form.elements.from_date.value;
});
form.addEventListener("reset", () => {
  form.elements.to_date.removeAttribute("min");
  loadPage(0, new URLSearchParams());
});
previous.addEventListener("click", () => loadPage(Math.max(offset - limit, 0), filters));
next.addEventListener("click", () => loadPage(offset + limit, filters));
