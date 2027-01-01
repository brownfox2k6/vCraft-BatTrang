/**
 * Two-layer validated household workshop registration form handler (/dang-ky-xuong).
 * Uses apiFetch (auto X-CSRF-Token) and renders the APP-xxx confirmation card in-place.
 */

import { ApiClientError, apiFetch } from "./api.js";
import { initPasswordToggles } from "./password_toggle.js";

const EMAIL_PATTERN = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
const PHONE_PATTERN = /^[0-9+\-\s().]{8,32}$/;
const TIME_PATTERN = /^([01]\d|2[0-3]):[0-5]\d$/;

function setAlert(alertEl, message) {
  if (!alertEl) {
    return;
  }
  alertEl.textContent = message || "";
  alertEl.hidden = !message;
}

function setFieldError(form, fieldName, message) {
  const mappedField = fieldName === "opening_hours" ? "opening_time" : fieldName;
  const input = form.querySelector(`[name="${mappedField}"]`);
  const errorEl = form.querySelector(`[data-field-error="${mappedField}"]`);
  if (input) {
    input.setAttribute("aria-invalid", message ? "true" : "false");
    input.classList.toggle("form-input-error", Boolean(message));
  }
  if (errorEl) {
    errorEl.textContent = message || "";
    errorEl.hidden = !message;
  }
}

function clearErrors(form, alertEl) {
  setAlert(alertEl, "");
  form.querySelectorAll("[data-field-error]").forEach((el) => {
    const fieldName = el.getAttribute("data-field-error");
    if (fieldName) {
      setFieldError(form, fieldName, "");
    }
  });
}

function parseMediaIds(raw) {
  return String(raw || "")
    .split(",")
    .map((v) => v.trim())
    .filter(Boolean);
}

function validateForm(form, values) {
  const errors = {};
  const artisanName = String(values.artisan_name || "").trim().replace(/\s+/g, " ");
  const email = String(values.email || "").trim();
  const phone = String(values.phone || "").trim();
  const digits = phone.replace(/\D/g, "");
  const password = String(values.password || "");
  const confirmPassword = String(values.confirm_password || "");
  const nameVi = String(values.name_vi || "").trim();
  const addressVi = String(values.address_vi || "").trim();
  const historyVi = String(values.history_vi || "").trim();
  const openingTime = String(values.opening_time || "").trim();
  const closingTime = String(values.closing_time || "").trim();
  const latRaw = String(values.latitude || "").trim();
  const lngRaw = String(values.longitude || "").trim();

  if (artisanName.length < 2 || artisanName.length > 120) {
    errors.artisan_name = form.dataset.msgArtisanName || "";
  }
  if (!form.hasAttribute("data-editing") && !EMAIL_PATTERN.test(email)) {
    errors.email = form.dataset.msgEmailInvalid || "";
  }
  if (!PHONE_PATTERN.test(phone) || digits.length < 8 || digits.length > 15) {
    errors.phone = form.dataset.msgPhoneInvalid || "";
  }
  if (!form.hasAttribute("data-editing")) {
    if (password.length < 8) {
      errors.password = form.dataset.msgPasswordShort || "";
    } else if (password.length > 128) {
      errors.password = form.dataset.msgPasswordLong || "";
    } else if (!(/\p{L}/u.test(password) && /\p{Nd}/u.test(password))) {
      errors.password = form.dataset.msgPasswordWeak || "";
    }
    if (password !== confirmPassword) {
      errors.confirm_password = form.dataset.msgPasswordMismatch || "";
    }
  }
  if (nameVi.length < 2 || nameVi.length > 160) {
    errors.name_vi = form.dataset.msgNameVi || "";
  }
  if (addressVi.length < 5 || addressVi.length > 255) {
    errors.address_vi = form.dataset.msgAddressVi || "";
  }
  if (historyVi.length < 10) {
    errors.history_vi = form.dataset.msgHistoryVi || "";
  }
  if (!TIME_PATTERN.test(openingTime)) {
    errors.opening_time = form.dataset.msgOpeningHours || "";
  }
  if (!TIME_PATTERN.test(closingTime)) {
    errors.closing_time = form.dataset.msgOpeningHours || "";
  } else if (TIME_PATTERN.test(openingTime) && closingTime <= openingTime) {
    errors.closing_time = form.dataset.msgClosingTime || "";
  }
  if (latRaw || lngRaw) {
    const lat = Number(latRaw);
    const lng = Number(lngRaw);
    if (!latRaw || !lngRaw) {
      errors.latitude = form.dataset.msgCoordsPair || "";
      errors.longitude = form.dataset.msgCoordsPair || "";
    } else {
      if (!Number.isFinite(lat) || lat < -90 || lat > 90) {
        errors.latitude = form.dataset.msgLatitude || "";
      }
      if (!Number.isFinite(lng) || lng < -180 || lng > 180) {
        errors.longitude = form.dataset.msgLongitude || "";
      }
    }
  }
  if (parseMediaIds(values.workshop_media_ids).length === 0) {
    errors.workshop_media_ids = form.dataset.msgWorkshopMedia || "";
  }
  if (parseMediaIds(values.certificate_media_ids).length === 0) {
    errors.certificate_media_ids = form.dataset.msgCertificateMedia || "";
  }
  return errors;
}

function initUploadedPreviews(form) {
  form.addEventListener("media:uploaded", (event) => {
    const target = event.target;
    if (!(target instanceof HTMLElement)) {
      return;
    }
    const group = target.dataset.uploaderGroup;
    const listEl = group ? form.querySelector(`[data-uploaded-list="${group}"]`) : null;
    const detail = event instanceof CustomEvent ? event.detail : null;
    const assets = detail && Array.isArray(detail.assets) ? detail.assets : [];

    if (group === "workshop") {
      setFieldError(form, "workshop_media_ids", "");
    } else if (group === "certificate") {
      setFieldError(form, "certificate_media_ids", "");
    }

    if (!listEl) {
      return;
    }
    const ids = target.querySelector("[data-media-ids]");
    const sync = () => {
      const cards = Array.from(listEl.querySelectorAll("[data-asset-id]"));
      ids.value = cards.map((card) => card.dataset.assetId).join(",");
      target.dataset.managedCount = String(cards.length);
    };
    for (const asset of assets) {
      const card = document.createElement("div");
      card.className = "overflow-hidden rounded-lg border border-clay-border bg-surface p-2";
      const img = document.createElement("img");
      img.src = asset.thumb_url;
      img.alt = group || "uploaded";
      img.loading = "lazy";
      img.decoding = "async";
      img.className = "w-full rounded-md";
      card.append(img);
      if (form.hasAttribute("data-editing")) {
        card.dataset.assetId = asset.id;
        const remove = document.createElement("button");
        remove.type = "button";
        remove.className = "mt-2 w-full text-sm font-medium text-terracotta hover:underline";
        remove.textContent = form.dataset.remove;
        remove.addEventListener("click", () => {
          card.remove();
          sync();
        });
        card.append(remove);
      }
      listEl.append(card);
    }
    if (form.hasAttribute("data-editing")) sync();
  });
}

function fillApplication(form, data) {
  const values = data.application;
  for (const [name, value] of Object.entries(values)) {
    const field = form.elements.namedItem(name);
    if (!field || Array.isArray(value)) continue;
    if (field.type === "checkbox") field.checked = Boolean(value);
    else field.value = value ?? "";
  }
  const [start, end] = values.opening_hours.split(/\s*[-–]\s*/);
  form.elements.opening_time.value = start;
  form.elements.closing_time.value = end || "";
  form.querySelector("[data-rejection-reason]").textContent = data.rejection_reason;
  for (const group of ["workshop", "certificate"]) {
    const uploader = form.querySelector(`[data-uploader-group="${group}"]`);
    uploader.querySelector("[data-uploaded-list]").replaceChildren();
    uploader.dispatchEvent(new CustomEvent("media:uploaded", {
      bubbles: true, detail: { assets: data[group + "_media"] },
    }));
  }
  form.hidden = false;
  window.dispatchEvent(new Event("resize"));
  form.elements.latitude.dispatchEvent(new Event("change"));
}

function initWorkshopApplyForm(form) {
  const card = form.closest(".surface-card") || document;
  const alertEl = card.querySelector("[data-apply-alert]");
  const successEl = card.querySelector("[data-apply-success]");
  const submitBtn = form.querySelector("[data-apply-submit]");
  const endpoint = form.dataset.endpoint || "/api/workshop-applications";

  form.noValidate = true;
  initUploadedPreviews(form);

  const lookup = document.querySelector("#resubmit-lookup");
  let edit = null;
  lookup?.addEventListener("submit", async (event) => {
    event.preventDefault();
    const submit = lookup.querySelector('[type="submit"]');
    submit.disabled = true;
    setAlert(alertEl, "");
    const body = Object.fromEntries(new FormData(lookup));
    body.application_code = body.application_code.trim().toUpperCase();
    try {
      const { data } = await apiFetch(lookup.action, { method: "POST", body });
      edit = { token: data.token, code: body.application_code };
      lookup.reset();
      lookup.hidden = true;
      card.querySelector("[data-apply-lead]").hidden = true;
      fillApplication(form, data);
    } catch (error) {
      setAlert(alertEl, error.message || form.dataset.msgGeneric);
    } finally {
      submit.disabled = false;
    }
  });

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    clearErrors(form, alertEl);

    const formData = new FormData(form);
    const values = Object.fromEntries(formData.entries());
    const clientErrors = validateForm(form, values);
    const entries = Object.entries(clientErrors);

    if (entries.length > 0) {
      entries.forEach(([field, msg]) => setFieldError(form, field, msg));
      setAlert(alertEl, form.dataset.msgValidation || "");
      const firstInvalid = form.querySelector('[aria-invalid="true"]:not([type="hidden"])');
      if (firstInvalid instanceof HTMLElement) {
        firstInvalid.focus();
      }
      return;
    }

    const latRaw = String(values.latitude || "").trim();
    const lngRaw = String(values.longitude || "").trim();
    const openingTime = String(values.opening_time || "").trim();
    const closingTime = String(values.closing_time || "").trim();
    const payload = {
      artisan_name: String(values.artisan_name || ""),
      email: String(values.email || ""),
      phone: String(values.phone || ""),
      password: String(values.password || ""),
      name_vi: String(values.name_vi || ""),
      name_en: String(values.name_en || "") || null,
      tagline_vi: String(values.tagline_vi || "") || null,
      tagline_en: String(values.tagline_en || "") || null,
      address_vi: String(values.address_vi || ""),
      address_en: String(values.address_en || "") || null,
      history_vi: String(values.history_vi || ""),
      history_en: String(values.history_en || "") || null,
      opening_hours: `${openingTime} - ${closingTime}`,
      is_open_now: form.querySelector('[name="is_open_now"]')?.checked ?? true,
      has_experience: form.querySelector('[name="has_experience"]')?.checked ?? false,
      experience_desc_vi: String(values.experience_desc_vi || "") || null,
      experience_desc_en: String(values.experience_desc_en || "") || null,
      latitude: latRaw ? Number(latRaw) : null,
      longitude: lngRaw ? Number(lngRaw) : null,
      workshop_media_ids: parseMediaIds(values.workshop_media_ids),
      certificate_media_ids: parseMediaIds(values.certificate_media_ids),
    };

    if (submitBtn instanceof HTMLButtonElement) {
      submitBtn.disabled = true;
      submitBtn.textContent = form.dataset.msgSubmitting || submitBtn.textContent;
    }

    try {
      if (lookup && !edit) return;
      let url = endpoint;
      const options = { method: "POST", body: payload };
      if (edit) {
        delete payload.password;
        delete payload.email;
        url += `/${encodeURIComponent(edit.code)}/resubmit`;
        options.method = "PATCH";
        options.headers = { Authorization: `Bearer ${edit.token}` };
      }
      const result = await apiFetch(url, options);
      edit = null;
      const data = result.data || {};
      if (successEl) {
        const codeEl = successEl.querySelector("[data-success-code]");
        const slugEl = successEl.querySelector("[data-success-slug]");
        const msgEl = successEl.querySelector("[data-success-message]");
        if (codeEl) codeEl.textContent = data.application_code || "";
        if (slugEl) slugEl.textContent = data.proposed_slug ? `/xuong/${data.proposed_slug}` : "";
        if (msgEl && data.message) msgEl.textContent = data.message;
        successEl.hidden = false;
      }
      form.hidden = true;
      window.scrollTo({ top: 0, behavior: "smooth" });
    } catch (error) {
      if (error instanceof ApiClientError) {
        if (edit && error.code === "RESUBMIT_DENIED") {
          edit = null;
          form.hidden = true;
          lookup.hidden = false;
          lookup.elements.application_code.focus();
        }
        Object.entries(error.fieldErrors).forEach(([field, msg]) => {
          setFieldError(form, field, String(msg));
        });
        setAlert(alertEl, error.message || form.dataset.msgGeneric || "");
      } else {
        setAlert(alertEl, form.dataset.msgGeneric || "");
      }
    } finally {
      if (submitBtn instanceof HTMLButtonElement) {
        submitBtn.disabled = false;
        submitBtn.textContent = form.dataset.msgSubmit || submitBtn.textContent;
      }
    }
  });
}

document.querySelectorAll("[data-workshop-apply-form]").forEach(initWorkshopApplyForm);
initPasswordToggles();
