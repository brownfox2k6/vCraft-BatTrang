"""QR code PNG generation service for ProductionBatch traceability links."""

import io
import re

import segno

from app.core.config import Settings

_SAFE_BATCH_CODE_RE = re.compile(r"^[A-Za-z0-9_-]{1,32}$")


class BatchQrService:
    """Build canonical traceability URLs and render scannable PNG QR codes."""

    def __init__(
        self,
        *,
        settings: Settings,
        scale: int = 8,
        border: int = 2,
    ) -> None:
        self._public_base_url = settings.public_base_url
        self.scale = scale
        self.border = border

    @staticmethod
    def is_safe_batch_code(batch_code: str) -> bool:
        """Return True if batch_code contains only safe URL & filename characters."""
        return bool(_SAFE_BATCH_CODE_RE.fullmatch(batch_code))

    @staticmethod
    def trace_path(batch_code: str) -> str:
        """Return the relative semantic traceability path `/lo-gom/{batch_code}`."""
        return f"/lo-gom/{batch_code}"

    @staticmethod
    def qr_url(batch_code: str) -> str:
        """Return the inline QR PNG API endpoint `/api/batches/{batch_code}/qr`."""
        return f"/api/batches/{batch_code}/qr"

    @staticmethod
    def qr_download_url(batch_code: str) -> str:
        """Return the attachment QR PNG download URL for a batch."""
        return f"/api/batches/{batch_code}/qr?download=1"

    @staticmethod
    def download_filename(batch_code: str) -> str:
        """Return the safe Content-Disposition attachment filename `QR-{batch_code}.png`."""
        return f"QR-{batch_code}.png"

    def build_trace_url(self, batch_code: str) -> str:
        """Build the canonical traceability URL `{PUBLIC_BASE_URL}/lo-gom/{batch_code}`."""
        if not self.is_safe_batch_code(batch_code):
            raise ValueError("Unsafe batch_code for QR URL generation")
        return f"{self._public_base_url}{self.trace_path(batch_code)}"

    def render_qr_png(self, batch_code: str) -> bytes:
        """Encode the batch's traceability URL into a high-contrast PNG QR image."""
        url = self.build_trace_url(batch_code)
        qr = segno.make(url, error="m")
        buffer = io.BytesIO()
        qr.save(
            buffer,
            kind="png",
            scale=self.scale,
            border=self.border,
            dark="#000000",
            light="#ffffff",
        )
        return buffer.getvalue()
