/**
 * Light / Dark mode controller syncing localStorage, prefers-color-scheme, and toggle controls.
 */

const STORAGE_KEY = "vcraft-theme";
const DARK_MEDIA_QUERY = "(prefers-color-scheme: dark)";
const TRANSITION_CLASS = "theme-transition";
const TRANSITION_FALLBACK_MS = 500;

let transitionTimerId = null;
let transitionToken = 0;

function getStoredTheme() {
  try {
    const value = localStorage.getItem(STORAGE_KEY);
    return value === "dark" || value === "light" ? value : null;
  } catch {
    return null;
  }
}

function saveTheme(theme) {
  try {
    localStorage.setItem(STORAGE_KEY, theme);
  } catch {
    // Storage may be unavailable in restricted browser contexts.
  }
}

function resolveInitialDark(mediaQuery) {
  const stored = getStoredTheme();
  if (stored !== null) {
    return stored === "dark";
  }
  return mediaQuery.matches;
}

function finishTransition(token) {
  if (token !== transitionToken) {
    return;
  }
  if (transitionTimerId !== null) {
    window.clearTimeout(transitionTimerId);
    transitionTimerId = null;
  }
  document.documentElement.classList.remove(TRANSITION_CLASS);
}

function scheduleTransitionCleanup(root, token) {
  if (transitionTimerId !== null) {
    window.clearTimeout(transitionTimerId);
  }
  transitionTimerId = window.setTimeout(() => {
    finishTransition(token);
  }, TRANSITION_FALLBACK_MS);

  window.requestAnimationFrame(() => {
    if (token !== transitionToken || typeof root.getAnimations !== "function") {
      return;
    }
    const colorAnims = root
      .getAnimations({ subtree: false })
      .filter(
        (anim) =>
          typeof anim.transitionProperty === "string" &&
          anim.transitionProperty.startsWith("--color-")
      );
    Promise.allSettled(colorAnims.map((anim) => anim.finished)).then(() => {
      if (token !== transitionToken) {
        return;
      }
      window.requestAnimationFrame(() => finishTransition(token));
    });
  });
}

function applyTheme(isDark, { animate = false } = {}) {
  const root = document.documentElement;
  let token = transitionToken;
  if (animate) {
    token = ++transitionToken;
    if (!root.classList.contains(TRANSITION_CLASS)) {
      root.classList.add(TRANSITION_CLASS);
      // Force style flush once before toggling .dark so :root transitions start from previous palette.
      void root.offsetWidth;
    }
  }

  root.classList.toggle("dark", isDark);
  document.querySelectorAll("[data-theme-toggle]").forEach((button) => {
    button.setAttribute("aria-pressed", String(isDark));
  });

  if (animate) {
    scheduleTransitionCleanup(root, token);
  }
}

function initThemeToggle() {
  const mediaQuery = window.matchMedia(DARK_MEDIA_QUERY);
  applyTheme(resolveInitialDark(mediaQuery));

  document.querySelectorAll("[data-theme-toggle]").forEach((button) => {
    button.addEventListener("click", () => {
      const nextDark = !document.documentElement.classList.contains("dark");
      saveTheme(nextDark ? "dark" : "light");
      applyTheme(nextDark, { animate: true });
    });
  });

  mediaQuery.addEventListener("change", (event) => {
    if (getStoredTheme() === null) {
      applyTheme(event.matches, { animate: true });
    }
  });
}

initThemeToggle();
