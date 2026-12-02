/** Admin community news CRUD controller for /quan-tri/tin-cong-dong. */

import { ApiClientError, apiFetch } from "./api.js";

function readBootstrap() {
  const element = document.getElementById("admin-news-bootstrap");
  if (!element?.textContent) {
    return null;
  }
  try {
    return JSON.parse(element.textContent);
  } catch {
    return null;
  }
}

function makeElement(tag, className = "", text = null) {
  const element = document.createElement(tag);
  if (className) {
    element.className = className;
  }
  if (text !== null) {
    element.textContent = String(text);
  }
  return element;
}

function localizedValue(item, field, lang) {
  const english = item[`${field}_en`];
  const vietnamese = item[`${field}_vi`];
  return lang === "en" ? english || vietnamese || "" : vietnamese || english || "";
}

function formatPublishedAt(value, lang) {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) {
    return String(value || "");
  }
  return new Intl.DateTimeFormat(lang === "en" ? "en-US" : "vi-VN", {
    timeZone: "Asia/Ho_Chi_Minh",
    year: "numeric",
    month: lang === "en" ? "short" : "2-digit",
    day: lang === "en" ? "numeric" : "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  }).format(date);
}

function initAdminNews(root) {
  const bootstrap = readBootstrap();
  if (!bootstrap) {
    return;
  }

  const lang = bootstrap.lang === "en" ? "en" : "vi";
  const i18n = bootstrap.i18n;
  const list = root.querySelector("[data-news-list]");
  const filterForm = root.querySelector("#news-filter-form");
  const editor = root.querySelector("[data-news-editor]");
  const form = root.querySelector("#news-editor-form");
  const status = root.querySelector("#news-status");
  const error = root.querySelector("[data-news-form-error]");
  const coverInput = form.elements.namedItem("cover_media_id");
  const coverPreview = root.querySelector("[data-news-current-cover]");
  let posts = Array.isArray(bootstrap.items) ? bootstrap.items : [];
  let editingPostId = null;

  function setStatus(message, isError = false) {
    status.textContent = message || "";
    status.hidden = !message;
    status.classList.toggle("text-terracotta", isError);
    status.classList.toggle("text-ink-muted", !isError);
  }

  function setFormError(message) {
    error.textContent = message || "";
    error.hidden = !message;
  }

  function setCoverPreview(url) {
    if (url) {
      coverPreview.src = url;
      coverPreview.hidden = false;
    } else {
      coverPreview.removeAttribute("src");
      coverPreview.hidden = true;
    }
  }

  function renderPosts() {
    list.replaceChildren();
    if (posts.length === 0) {
      list.appendChild(makeElement("p", "surface-card p-5 text-sm text-ink-muted", i18n.empty));
      return;
    }

    posts.forEach((post) => {
      const card = makeElement("article", "surface-card space-y-3 p-5 sm:p-6");
      card.dataset.newsCard = post.id;
      if (post.cover_image_url) {
        const image = makeElement("img", "max-h-64 w-full rounded-lg object-cover");
        image.src = post.cover_image_url;
        image.alt = "";
        card.appendChild(image);
      }

      const badges = makeElement("div", "flex flex-wrap items-center gap-2 text-xs text-ink-muted");
      badges.append(
        makeElement("span", "rounded-full bg-cobalt-soft px-2.5 py-1 text-cobalt", i18n.categories[post.category]),
        makeElement("span", "rounded-full bg-cream-deep px-2.5 py-1 text-ink", i18n.visibility[post.visibility])
      );
      if (post.is_pinned) {
        badges.appendChild(
          makeElement("span", "rounded-full bg-terracotta-soft px-2.5 py-1 text-terracotta", i18n.pinned)
        );
      }
      const time = makeElement("time", "ml-auto");
      time.dateTime = post.published_at;
      time.textContent = post.published_at_display || formatPublishedAt(post.published_at, lang);
      badges.appendChild(time);
      card.appendChild(badges);

      const title = makeElement("h2", "font-display text-xl font-bold text-cobalt break-words", localizedValue(post, "title", lang));
      card.appendChild(title);
      const summary = localizedValue(post, "summary", lang);
      if (summary) {
        card.appendChild(makeElement("p", "text-sm leading-relaxed text-ink-muted break-words", summary));
      }

      const actions = makeElement("div", "flex flex-wrap gap-2");
      const edit = makeElement("button", "btn-secondary", i18n.actions.edit);
      edit.type = "button";
      edit.addEventListener("click", () => openEditor(post));
      actions.appendChild(edit);

      const pin = makeElement("button", "btn-secondary", post.is_pinned ? i18n.actions.unpin : i18n.actions.pin);
      pin.type = "button";
      pin.addEventListener("click", () => runPostAction(post.id, { is_pinned: !post.is_pinned }));
      actions.appendChild(pin);

      const nextVisibility = post.visibility === "public" ? "internal" : "public";
      const visibility = makeElement(
        "button",
        "btn-secondary",
        `${i18n.actions.changeVisibility}: ${i18n.visibility[nextVisibility]}`
      );
      visibility.type = "button";
      visibility.addEventListener("click", () => runPostAction(post.id, { visibility: nextVisibility }));
      actions.appendChild(visibility);

      const remove = makeElement("button", "btn-secondary text-terracotta", i18n.actions.delete);
      remove.type = "button";
      remove.addEventListener("click", () => deletePost(post));
      actions.appendChild(remove);
      card.appendChild(actions);
      list.appendChild(card);
    });
  }

  async function loadPosts({ showError = true } = {}) {
    const params = new URLSearchParams(new FormData(filterForm));
    for (const [key, value] of [...params.entries()]) {
      if (!value) {
        params.delete(key);
      }
    }
    try {
      const query = params.toString();
      const result = await apiFetch(`/api/admin/news${query ? `?${query}` : ""}`);
      posts = Array.isArray(result.data) ? result.data : [];
      renderPosts();
      setStatus("");
    } catch {
      if (showError) {
        setStatus(i18n.messages.loadFailed, true);
      }
    }
  }

  function openEditor(post = null) {
    editingPostId = post?.id || null;
    form.reset();
    setFormError("");
    root.querySelector("[data-news-editor-heading]").textContent = post ? i18n.actions.edit : i18n.actions.create;
    if (post) {
      for (const field of [
        "title_vi", "title_en", "summary_vi", "summary_en", "content_vi", "content_en", "category", "visibility",
      ]) {
        form.elements.namedItem(field).value = post[field] || "";
      }
      form.elements.namedItem("is_pinned").checked = post.is_pinned;
      coverInput.value = post.cover_media_id || "";
      setCoverPreview(post.cover_image_url);
    } else {
      coverInput.value = "";
      setCoverPreview("");
    }
    editor.hidden = false;
    editor.scrollIntoView({ behavior: "smooth", block: "start" });
    form.elements.namedItem("title_vi").focus();
  }

  function closeEditor() {
    editor.hidden = true;
    form.reset();
    coverInput.value = "";
    setCoverPreview("");
    setFormError("");
    editingPostId = null;
  }

  async function runPostAction(postId, patch) {
    try {
      await apiFetch(`/api/admin/news/${encodeURIComponent(postId)}`, {
        method: "PATCH",
        body: patch,
      });
      await loadPosts({ showError: false });
      setStatus(i18n.messages.updated);
    } catch (actionError) {
      setStatus(actionError instanceof ApiClientError && actionError.message ? actionError.message : i18n.messages.actionFailed, true);
    }
  }

  async function deletePost(post) {
    if (!window.confirm(i18n.actions.confirmDelete)) {
      return;
    }
    try {
      await apiFetch(`/api/admin/news/${encodeURIComponent(post.id)}`, { method: "DELETE" });
      await loadPosts({ showError: false });
      setStatus(i18n.messages.deleted);
    } catch (actionError) {
      setStatus(actionError instanceof ApiClientError && actionError.message ? actionError.message : i18n.messages.actionFailed, true);
    }
  }

  root.querySelector("[data-news-create]").addEventListener("click", () => openEditor());
  root.querySelector("[data-news-cancel]").addEventListener("click", closeEditor);
  root.querySelector("[data-news-remove-cover]").addEventListener("click", () => {
    coverInput.value = "";
    setCoverPreview("");
  });
  root.querySelector("[data-media-uploader]").addEventListener("media:uploaded", (event) => {
    const asset = event.detail?.assets?.[0];
    if (asset?.medium_url) {
      setCoverPreview(asset.medium_url);
    }
  });
  filterForm.addEventListener("submit", (event) => {
    event.preventDefault();
    void loadPosts();
  });
  filterForm.querySelectorAll("select").forEach((select) => {
    select.addEventListener("change", () => void loadPosts());
  });
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    setFormError("");
    const title = form.elements.namedItem("title_vi");
    const content = form.elements.namedItem("content_vi");
    if (!title.value.trim() || !content.value.trim()) {
      setFormError(i18n.messages.validationFailed);
      (!title.value.trim() ? title : content).focus();
      return;
    }
    const payload = {
      title_vi: title.value,
      title_en: form.elements.namedItem("title_en").value,
      summary_vi: form.elements.namedItem("summary_vi").value,
      summary_en: form.elements.namedItem("summary_en").value,
      content_vi: content.value,
      content_en: form.elements.namedItem("content_en").value,
      category: form.elements.namedItem("category").value,
      visibility: form.elements.namedItem("visibility").value,
      is_pinned: form.elements.namedItem("is_pinned").checked,
      cover_media_id: coverInput.value || null,
    };
    const submit = root.querySelector("[data-news-save]");
    const wasEditing = Boolean(editingPostId);
    submit.disabled = true;
    try {
      await apiFetch(editingPostId ? `/api/admin/news/${encodeURIComponent(editingPostId)}` : "/api/admin/news", {
        method: editingPostId ? "PATCH" : "POST",
        body: payload,
      });
      closeEditor();
      await loadPosts({ showError: false });
      setStatus(wasEditing ? i18n.messages.updated : i18n.messages.created);
    } catch (saveError) {
      const apiMessage = saveError instanceof ApiClientError ? saveError.message : "";
      setFormError(apiMessage || i18n.messages.actionFailed);
    } finally {
      submit.disabled = false;
    }
  });

  renderPosts();
  void loadPosts({ showError: false });
}

document.querySelectorAll("[data-admin-news-root]").forEach(initAdminNews);
