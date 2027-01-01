import { apiFetch, ApiClientError } from "./api.js";

const panel = document.querySelector("#dat-lich-trai-nghiem");
if (panel) {
  const openFromMap = () => {
    if (window.location.hash !== "#" + panel.id) return;
    panel.open = true;
    panel.scrollIntoView({ block: "start" });
  };
  openFromMap();
  window.addEventListener("hashchange", openFromMap);

  const form = panel.querySelector("form");
  const submit = form.querySelector("button");
  const error = form.querySelector('[role="alert"]');
  window.addEventListener("pageshow", () => { submit.disabled = false; });
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (submit.disabled) return;
    const body = Object.fromEntries(new FormData(form));
    body.guest_count = Number(body.guest_count);
    body.visitor_email = body.visitor_email.trim() || null;
    submit.disabled = true;
    error.hidden = true;
    try {
      const { data } = await apiFetch(form.action, { method: "POST", body });
      window.location.assign(data.ticket_url);
    } catch (exc) {
      error.textContent = (exc instanceof ApiClientError && exc.message) || form.dataset.error;
      error.hidden = false;
      submit.disabled = false;
    }
  });
}
