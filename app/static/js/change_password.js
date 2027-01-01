import { apiFetch } from "./api.js";
import { initPasswordToggles } from "./password_toggle.js";

const form = document.querySelector("#change-password");
initPasswordToggles(form);
form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const error = form.querySelector('[role="alert"]');
  const submit = form.querySelector('[type="submit"]');
  error.hidden = true;
  submit.disabled = true;
  try {
    const { data } = await apiFetch(form.action, {
      method: "POST", body: Object.fromEntries(new FormData(form)),
    });
    form.reset();
    window.location.replace(data.redirect_to);
  } catch (exc) {
    error.textContent = Object.values(exc.fieldErrors || {})[0] || exc.message || form.dataset.error;
    error.hidden = false;
    submit.disabled = false;
  }
});
