/**
 * Accessible drawer controller and CSRF-protected logout handler shared across layouts.
 */

import { apiFetch } from "./api.js";

function setDrawerState(drawerName, open) {
  const drawer = document.querySelector(`[data-drawer="${drawerName}"]`);
  const backdrop = document.querySelector(`[data-drawer-backdrop="${drawerName}"]`);
  const toggles = document.querySelectorAll(`[data-drawer-toggle="${drawerName}"]`);

  if (!drawer) {
    return;
  }

  drawer.hidden = !open;
  if (backdrop) {
    backdrop.hidden = !open;
  }
  toggles.forEach((button) => {
    button.setAttribute("aria-expanded", String(open));
  });
}

function initDrawers() {
  const toggles = document.querySelectorAll("[data-drawer-toggle]");
  toggles.forEach((button) => {
    button.addEventListener("click", () => {
      const name = button.getAttribute("data-drawer-toggle");
      if (!name) {
        return;
      }
      const isExpanded = button.getAttribute("aria-expanded") === "true";
      setDrawerState(name, !isExpanded);
    });
  });

  const closers = document.querySelectorAll("[data-drawer-close]");
  closers.forEach((closer) => {
    closer.addEventListener("click", () => {
      const name = closer.getAttribute("data-drawer-close");
      if (name) {
        setDrawerState(name, false);
      }
    });
  });

  document.addEventListener("keydown", (event) => {
    if (event.key !== "Escape") {
      return;
    }
    document.querySelectorAll("[data-drawer]:not([hidden])").forEach((drawer) => {
      const name = drawer.getAttribute("data-drawer");
      if (name) {
        setDrawerState(name, false);
      }
    });
  });
}

function setDropdownState(name, open, { restoreFocus = false } = {}) {
  const panel = document.querySelector(`[data-dropdown-panel="${name}"]`);
  const toggles = document.querySelectorAll(`[data-dropdown-toggle="${name}"]`);
  if (!panel) {
    return;
  }
  panel.hidden = !open;
  toggles.forEach((button) => {
    button.setAttribute("aria-expanded", String(open));
  });
  if (!open && restoreFocus && toggles[0] instanceof HTMLElement) {
    toggles[0].focus();
  }
}

function initDropdownMenus() {
  document.querySelectorAll("[data-dropdown-toggle]").forEach((button) => {
    button.addEventListener("click", (event) => {
      event.stopPropagation();
      const name = button.getAttribute("data-dropdown-toggle");
      if (!name) {
        return;
      }
      const nextOpen = button.getAttribute("aria-expanded") !== "true";
      document.querySelectorAll("[data-dropdown-toggle]").forEach((other) => {
        const otherName = other.getAttribute("data-dropdown-toggle");
        if (otherName && otherName !== name) {
          setDropdownState(otherName, false);
        }
      });
      setDropdownState(name, nextOpen);
    });
  });

  document.addEventListener("click", (event) => {
    const target = event.target instanceof Node ? event.target : null;
    document.querySelectorAll("[data-dropdown-root]").forEach((root) => {
      const name = root.getAttribute("data-dropdown-root");
      if (!name || (target && root.contains(target))) {
        return;
      }
      setDropdownState(name, false);
    });
  });

  document.addEventListener("keydown", (event) => {
    if (event.key !== "Escape") {
      return;
    }
    document.querySelectorAll("[data-dropdown-panel]:not([hidden])").forEach((panel) => {
      const name = panel.getAttribute("data-dropdown-panel");
      if (name) {
        setDropdownState(name, false, { restoreFocus: true });
      }
    });
  });
}

function initLogoutForms() {
  document.querySelectorAll("[data-logout-form]").forEach((form) => {
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      const nextInput = form.querySelector('input[name="next"]');
      const nextValue =
        nextInput instanceof HTMLInputElement &&
        nextInput.value.startsWith("/") &&
        !nextInput.value.startsWith("//")
          ? nextInput.value
          : "/";
      try {
        await apiFetch("/api/auth/logout", { method: "POST" });
        window.location.assign(nextValue);
        return;
      } catch {
        // Fall through to standard form submission if fetch fails.
      }
      form.submit();
    });
  });
}

function initServiceWorker() {
  if (!("serviceWorker" in navigator)) {
    return;
  }
  const register = () => {
    navigator.serviceWorker.register("/sw.js", { scope: "/" }).catch(() => {
      // Ignore registration failures in unsupported or restricted browsing contexts.
    });
  };
  if (document.readyState === "complete") {
    register();
  } else {
    window.addEventListener("load", register, { once: true });
  }
}

initDrawers();
initDropdownMenus();
initLogoutForms();
initServiceWorker();
