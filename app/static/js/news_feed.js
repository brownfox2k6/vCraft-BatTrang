import { apiFetch } from "./api.js";

const feed = document.querySelector("[data-news-feed]");
const form = feed.querySelector("form");
const select = form.elements.category;
const categories = new Map(Array.from(select.options, option => [option.value, option.textContent]));
let pending;

async function show(url, push) {
  pending?.abort();
  const controller = new AbortController();
  pending = controller;
  try {
    const { data, meta } = await apiFetch("/api/news" + url.search, { signal: controller.signal });
    if (pending !== controller) return;
    const cards = data.map(item => {
      const card = feed.querySelector("template").content.cloneNode(true);
      const title = card.querySelector("[data-title]");
      title.textContent = item.title;
      title.href = "/tin-lang-nghe/" + encodeURIComponent(item.slug);
      card.querySelector("[data-category]").textContent = categories.get(item.category);
      card.querySelector("[data-summary]").textContent = item.summary;
      card.querySelector("[data-date]").textContent = item.date;
      card.querySelector("[data-pinned]").hidden = !item.is_pinned;
      const wrap = card.querySelector("[data-cover-wrap]");
      if (wrap) wrap.hidden = !item.cover;
      if (item.cover) {
        const image = card.querySelector("[data-cover]");
        image.src = item.cover;
        image.hidden = false;
      }
      return card;
    });
    feed.querySelector("[data-items]").replaceChildren(...cards);
    feed.querySelector("[data-empty]").hidden = cards.length > 0;
    select.value = url.searchParams.get("category") || "";
    for (const link of feed.querySelectorAll("[data-step]")) {
      const page = meta.page + Number(link.dataset.step);
      const next = new URL(url);
      next.searchParams.set("page", page);
      link.href = next.href;
      link.hidden = page < 1 || (page - 1) * meta.page_size >= meta.total;
    }
    if (push) history.pushState(null, "", url);
  } catch (error) {
    if (!controller.signal.aborted) location.assign(url);
  }
}

form.addEventListener("submit", event => {
  event.preventDefault();
  const url = new URL(form.action);
  url.search = new URLSearchParams(new FormData(form)).toString();
  void show(url, true);
});
select.addEventListener("change", () => form.requestSubmit());
for (const link of feed.querySelectorAll("[data-step]")) {
  link.addEventListener("click", event => {
    if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    void show(new URL(link.href), true);
  });
}
window.addEventListener("popstate", () => void show(new URL(location.href), false));
