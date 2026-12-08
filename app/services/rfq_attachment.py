"""Private logo files, served only through the RFQ authorization boundary."""

import io
import logging
import re
from collections.abc import Iterator
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import BinaryIO
from urllib.parse import quote

from fastapi import UploadFile
from fastapi.responses import StreamingResponse
from PIL import Image
from pypdf import PdfReader
from pypdf.errors import PyPdfError
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.background import BackgroundTask

from app.models.auth import UserRole
from app.models.rfq import Rfq, RfqTarget
from app.models.workshop import Workshop
from app.repositories.workshop_repository import WorkshopRepository
from app.services.auth_service import AuthenticatedUser
from app.services.rfq_service import require_draft, rfq_error

MAX_BYTES = 10 * 1024 * 1024
_MIME = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".pdf": "application/pdf",
}


def validate_logo(name: str, declared: str | None, data: bytes) -> str:
    if len(data) > MAX_BYTES:
        raise rfq_error(413, "size")
    mime = _MIME.get(Path(name).suffix.lower())
    if not mime or mime != declared:
        raise rfq_error(422, "format")
    if mime == "application/pdf":
        if not re.match(rb"%PDF-[0-9]\.[0-9]", data) or not data.rstrip().endswith(b"%%EOF"):
            raise rfq_error(422, "format")
        try:
            document = PdfReader(io.BytesIO(data), strict=True)
            if document.is_encrypted or document.root_object.get("/Type") != "/Catalog":
                raise rfq_error(422, "format")
        except (PyPdfError, ValueError, KeyError, TypeError, OSError) as exc:
            raise rfq_error(422, "format") from exc
    else:
        try:
            with Image.open(
                io.BytesIO(data), formats=["PNG"] if mime == "image/png" else ["JPEG"]
            ) as image:
                image.verify()
        except (ValueError, OSError, SyntaxError, Image.DecompressionBombError) as exc:
            raise rfq_error(422, "format") from exc
    return mime


def save_logo(db: Session, row: Rfq, upload: UploadFile, root: Path) -> None:
    require_draft(row)
    name = (upload.filename or "").replace("\\", "/").rsplit("/", 1)[-1]
    if not name or len(name) > 255 or any(ord(c) < 32 or ord(c) == 127 for c in name):
        raise rfq_error(422, "format")
    data = upload.file.read(MAX_BYTES + 1)
    mime = validate_logo(name, upload.content_type, data)
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    previous = row.attachment_path
    path: Path | None = None
    try:
        with NamedTemporaryFile(dir=root, delete=False) as output:
            path = Path(output.name)
            output.write(data)
        row.attachment_path = path.name
        row.attachment_filename = name
        row.attachment_mime = mime
        row.attachment_size_bytes = len(data)
        row.version += 1
        db.commit()
    except Exception:
        db.rollback()
        if path is not None:
            path.unlink(missing_ok=True)
        raise
    if previous:
        try:
            (root / previous).unlink(missing_ok=True)
        except OSError:
            logging.getLogger(__name__).exception("Could not remove superseded RFQ attachment")


def _chunks(file: BinaryIO) -> Iterator[bytes]:
    with file:
        while chunk := file.read(64 * 1024):
            yield chunk


def download_logo(db: Session, row: Rfq, user: AuthenticatedUser, root: Path) -> StreamingResponse:
    if user.role != UserRole.ADMIN and user.id != row.buyer_user_id:
        invited = user.role == UserRole.ARTISAN and db.scalar(
            select(RfqTarget.id)
            .join(Workshop)
            .where(
                RfqTarget.rfq_id == row.id,
                Workshop.owner_user_id == user.id,
                *WorkshopRepository.public_filter(),
            )
        )
        if not invited:
            raise rfq_error(403, "forbidden")
    if not row.attachment_path or not row.attachment_filename:
        raise rfq_error(404, "missing")
    try:
        file = (root / row.attachment_path).open("rb")
    except FileNotFoundError as exc:
        raise rfq_error(404, "missing") from exc
    filename = row.attachment_filename
    fallback = re.sub(r"[^a-zA-Z0-9._ -]", "_", filename)
    encoded = quote(filename, safe="")
    headers = {
        "Content-Disposition": f"""attachment; filename="{fallback}"; filename*=UTF-8''{encoded}""",
        "Cache-Control": "private, no-store",
        "X-Content-Type-Options": "nosniff",
    }
    return StreamingResponse(
        _chunks(file),
        media_type=row.attachment_mime,
        headers=headers,
        background=BackgroundTask(file.close),
    )
