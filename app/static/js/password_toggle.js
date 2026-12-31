/**
 * Reusable show/hide password toggle binding for [data-password-toggle] buttons.
 */

export function initPasswordToggles(scope = document) {
  scope.querySelectorAll("[data-password-toggle]").forEach((button) => {
    if (button.dataset.passwordToggleBound === "true") {
      return;
    }

    const targetId = button.getAttribute("data-password-toggle");
    if (!targetId) {
      return;
    }
    const input = document.getElementById(targetId);
    if (!(input instanceof HTMLInputElement)) {
      return;
    }

    const showIcon = button.querySelector('[data-password-icon="show"]');
    const hideIcon = button.querySelector('[data-password-icon="hide"]');

    button.dataset.passwordToggleBound = "true";
    button.addEventListener("click", () => {
      const reveal = input.type === "password";
      input.type = reveal ? "text" : "password";
      button.setAttribute("aria-pressed", String(reveal));
      if (showIcon) {
        showIcon.classList.toggle("hidden", reveal);
      }
      if (hideIcon) {
        hideIcon.classList.toggle("hidden", !reveal);
      }
    });
  });
}
