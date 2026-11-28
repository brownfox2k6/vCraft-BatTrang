/**
 * Light / Dark mode controller syncing localStorage, prefers-color-scheme, and toggle controls.
 * Uses document.startViewTransition() for artifact-free full-frame crossfades, falling back to
 * standard CSS property transitions on browsers without View Transition support.
 */

const STORAGE_KEY = "vcraft-theme";
const DARK_MEDIA_QUERY = "(prefers-color-scheme: dark)";
const REDUCED_MOTION_QUERY = "(prefers-reduced-motion: reduce)";
const VIEW_TRANSITION_CLASS = "theme-view-transition";
const FALLBACK_TRANSITION_CLASS = "theme-transition";
const FALLBACK_CLEANUP_MS = 280;

let fallbackTimerId = null;
let fallbackToken = 0;
let activeViewTransition = null;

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

function applyDomTheme(isDark) {
  const root = document.documentElement;
  root.classList.toggle("dark", isDark);
  document.querySelectorAll("[data-theme-toggle]").forEach((button) => {
    button.setAttribute("aria-pressed", String(isDark));
  });
}

function applyTheme(isDark, { animate = false } = {}) {
  const root = document.documentElement;
  const reducedMotion = window.matchMedia(REDUCED_MOTION_QUERY).matches;

  if (!animate || reducedMotion) {
    if (activeViewTransition) {
      activeViewTransition.skipTransition();
      activeViewTransition = null;
    }
    root.classList.remove(VIEW_TRANSITION_CLASS, FALLBACK_TRANSITION_CLASS);
    applyDomTheme(isDark);
    return;
  }

  if (typeof document.startViewTransition === "function") {
    if (activeViewTransition) {
      activeViewTransition.skipTransition();
      activeViewTransition = null;
    }
    root.classList.remove(FALLBACK_TRANSITION_CLASS);
    root.classList.add(VIEW_TRANSITION_CLASS);
    const transition = document.startViewTransition(() => {
      applyDomTheme(isDark);
    });
    activeViewTransition = transition;
    // Silence AbortError rejections when rapid clicks invoke skipTransition().
    transition.ready.catch(() => {});
    transition.updateCallbackDone.catch(() => {});
    transition.finished
      .catch(() => {})
      .finally(() => {
        if (activeViewTransition === transition) {
          activeViewTransition = null;
          root.classList.remove(VIEW_TRANSITION_CLASS);
        }
      });
    return;
  }

  const token = ++fallbackToken;
  if (fallbackTimerId !== null) {
    window.clearTimeout(fallbackTimerId);
  }
  if (!root.classList.contains(FALLBACK_TRANSITION_CLASS)) {
    root.classList.add(FALLBACK_TRANSITION_CLASS);
    void root.offsetWidth;
  }
  applyDomTheme(isDark);
  fallbackTimerId = window.setTimeout(() => {
    if (token === fallbackToken) {
      root.classList.remove(FALLBACK_TRANSITION_CLASS);
      fallbackTimerId = null;
    }
  }, FALLBACK_CLEANUP_MS);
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
