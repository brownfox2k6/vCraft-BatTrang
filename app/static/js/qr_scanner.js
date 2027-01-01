import { apiFetch } from "./api.js";

const scanner = document.querySelector("[data-scanner]");
const openButton = scanner.querySelector("[data-open-camera]");
const closeButton = scanner.querySelector("[data-close-camera]");
const preview = scanner.querySelector("[data-viewfinder]");
const video = scanner.querySelector("video");
const error = scanner.querySelector("[role=alert]");
let active;

function batchCode(raw) {
  const value = raw.trim();
  const path = value.startsWith(location.origin + "/") ? value.slice(location.origin.length) : value;
  const match = /^(?:\/lo-gom\/)?([A-Za-z0-9-]{3,32})$/.exec(path);
  return match ? match[1].toUpperCase() : null;
}

function release(stream) {
  stream?.getTracks().forEach(track => track.stop());
}

function closeCamera(message = "") {
  active?.abort();
  active = null;
  release(video.srcObject);
  video.srcObject = null;
  preview.hidden = true;
  openButton.hidden = false;
  error.textContent = message;
  error.hidden = !message;
}

async function scan(signal) {
  if (!window.BarcodeDetector || !navigator.mediaDevices?.getUserMedia) {
    closeCamera(scanner.dataset.unsupported);
    return;
  }
  let failure = scanner.dataset.unsupported;
  try {
    if (BarcodeDetector.getSupportedFormats) {
      const formats = await BarcodeDetector.getSupportedFormats();
      if (signal.aborted) return;
      if (!formats.includes("qr_code")) {
        closeCamera(failure);
        return;
      }
    }
    const detector = new BarcodeDetector({ formats: ["qr_code"] });
    failure = scanner.dataset.denied;
    const stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: "environment" } });
    // The permission prompt can outlive this scan or even the page.
    if (signal.aborted) {
      release(stream);
      return;
    }
    video.srcObject = stream;
    await video.play();
    while (!signal.aborted) {
      const [result] = await detector.detect(video);
      if (signal.aborted) return;
      if (!result) {
        await new Promise(resolve => setTimeout(resolve, 150));
        continue;
      }
      release(stream);
      video.srcObject = null;
      const code = batchCode(result.rawValue);
      if (!code) {
        closeCamera(scanner.dataset.invalid);
        return;
      }
      failure = scanner.dataset.failed;
      const { data } = await apiFetch(`/api/batches/lookup?code=${code}`, { signal });
      if (signal.aborted) return;
      if (!data?.exists || data.batch_code !== code) {
        closeCamera(scanner.dataset.missing);
        return;
      }
      closeCamera();
      location.assign(`/lo-gom/${code}`);
      return;
    }
  } catch {
    if (!signal.aborted) closeCamera(failure);
  }
}

openButton.hidden = false;
openButton.addEventListener("click", () => {
  active = new AbortController();
  openButton.hidden = true;
  error.hidden = true;
  preview.hidden = false;
  closeButton.focus();
  void scan(active.signal);
});
closeButton.addEventListener("click", () => {
  closeCamera();
  openButton.focus();
});
window.addEventListener("pagehide", () => closeCamera());
document.addEventListener("visibilitychange", () => {
  if (document.hidden && active) closeCamera();
});
