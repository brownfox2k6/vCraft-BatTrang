"""Pure-Python EMVCo NAPAS247 VietQR payload and PNG generator (no external calls)."""

from __future__ import annotations

import io
import re
import unicodedata
from dataclasses import dataclass

import qrcode

_NON_ASCII_HOLDER_RE = re.compile(r"[^A-Z0-9 ]+")
_NON_ASCII_CONTENT_RE = re.compile(r"[^A-Za-z0-9 \-./]+")
_ACCOUNT_NUMBER_RE = re.compile(r"^\d{6,19}$")
_BANK_BIN_RE = re.compile(r"^\d{6}$")


@dataclass(frozen=True)
class VietQrBank:
    """Supported Vietnamese NAPAS247 bank entry for workshop VietQR setup."""

    bin_code: str
    short_name: str


SUPPORTED_BANKS: tuple[VietQrBank, ...] = (
    VietQrBank("970436", "Vietcombank"),
    VietQrBank("970418", "BIDV"),
    VietQrBank("970415", "VietinBank"),
    VietQrBank("970407", "Techcombank"),
    VietQrBank("970422", "MBBank"),
    VietQrBank("970416", "ACB"),
    VietQrBank("970432", "VPBank"),
    VietQrBank("970423", "TPBank"),
    VietQrBank("970405", "Agribank"),
    VietQrBank("970403", "Sacombank"),
    VietQrBank("970441", "VIB"),
    VietQrBank("970437", "HDBank"),
)

SUPPORTED_BANK_BINS: dict[str, str] = {bank.bin_code: bank.short_name for bank in SUPPORTED_BANKS}


def is_supported_bank_bin(bin_code: str) -> bool:
    """Return True if bin_code is a 6-digit NAPAS BIN in the supported bank list."""
    return bool(_BANK_BIN_RE.fullmatch(bin_code)) and bin_code in SUPPORTED_BANK_BINS


def is_valid_bank_account_number(account_number: str) -> bool:
    """Return True if account_number contains 6 to 19 ASCII digits."""
    return bool(_ACCOUNT_NUMBER_RE.fullmatch(account_number))


def _fold_to_ascii(raw: str) -> str:
    nfd = unicodedata.normalize("NFD", raw)
    stripped = "".join(ch for ch in nfd if unicodedata.category(ch) != "Mn")
    return stripped.replace("Đ", "D").replace("đ", "d")


def normalize_bank_account_holder(raw: str) -> str:
    """Fold Vietnamese accents and return a clean uppercase bank account holder name."""
    folded = _fold_to_ascii(raw).upper()
    cleaned = _NON_ASCII_HOLDER_RE.sub(" ", folded)
    return " ".join(cleaned.split())[:100]


def _sanitize_transfer_content(raw: str) -> str:
    folded = _fold_to_ascii(raw)
    cleaned = _NON_ASCII_CONTENT_RE.sub(" ", folded)
    return " ".join(cleaned.split())[:25]


def _tlv(tag: str, value: str) -> str:
    if len(value) > 99:
        raise ValueError(f"EMVCo TLV field {tag} exceeds 99 characters")
    return f"{tag}{len(value):02d}{value}"


def crc16_ccitt_false(payload: str) -> str:
    """Compute EMVCo CRC-16/CCITT-FALSE (poly 0x1021, init 0xFFFF) as 4 uppercase hex chars."""
    crc = 0xFFFF
    for byte in payload.encode("utf-8"):
        crc ^= byte << 8
        for _ in range(8):
            crc = (((crc << 1) ^ 0x1021) if (crc & 0x8000) else (crc << 1)) & 0xFFFF
    return f"{crc:04X}"


def build_vietqr_payload(
    bin_code: str,
    account_number: str,
    amount_vnd: int,
    content: str,
) -> str:
    """Build a dynamic EMVCo NAPAS247 VietQR string using pure Python."""
    cleaned_bin = bin_code.strip()
    cleaned_account = account_number.strip()
    if not is_supported_bank_bin(cleaned_bin):
        raise ValueError(f"Unsupported NAPAS bank BIN: {cleaned_bin!r}")
    if not _ACCOUNT_NUMBER_RE.fullmatch(cleaned_account):
        raise ValueError("Account number must contain 6 to 19 ASCII digits")
    if isinstance(amount_vnd, bool) or not isinstance(amount_vnd, int) or amount_vnd <= 0:
        raise ValueError("amount_vnd must be a positive integer")

    beneficiary = _tlv("00", cleaned_bin) + _tlv("01", cleaned_account)
    merchant_info = _tlv("00", "A000000727") + _tlv("01", beneficiary) + _tlv("02", "QRIBFTTA")
    clean_content = _sanitize_transfer_content(content)

    parts = [
        _tlv("00", "01"),
        _tlv("01", "12"),
        _tlv("38", merchant_info),
        _tlv("53", "704"),
        _tlv("54", str(amount_vnd)),
        _tlv("58", "VN"),
    ]
    if clean_content:
        parts.append(_tlv("62", _tlv("08", clean_content)))
    body = "".join(parts) + "6304"
    return body + crc16_ccitt_false(body)


def build_vietqr_png(
    bin_code: str,
    account_number: str,
    amount_vnd: int,
    content: str,
    *,
    box_size: int = 8,
    border: int = 2,
) -> bytes:
    """Render an EMVCo VietQR payload directly to PNG bytes using qrcode + Pillow."""
    payload = build_vietqr_payload(bin_code, account_number, amount_vnd, content)
    qr = qrcode.QRCode(
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=box_size,
        border=border,
    )
    qr.add_data(payload)
    qr.make(fit=True)
    image = qr.make_image(fill_color="black", back_color="white")
    buffer = io.BytesIO()
    image.save(buffer, "PNG")
    return buffer.getvalue()
