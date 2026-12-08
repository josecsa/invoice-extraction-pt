"""The fiscal QR code printed on Portuguese invoices since 2022.

Portaria n.º 195/2020 requires certified invoicing software to print a QR code
that repeats the fiscal content of the document: both NIFs, date, document id,
ATCUD, the VAT summary per rate and the totals. When it can be read it is the
most reliable source on the page, and it gives the OCR'd line items an exact
target to be checked against.

Payload: ``key:value`` pairs joined by ``*``, for example
``A:500000000*B:999999990*C:PT*D:FT*E:N*F:20260115*G:FT A/1*H:ABCD1234-1*I1:PT*
I7:100.00*I8:23.00*N:23.00*O:123.00*Q:ab12*R:0000``.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal, InvalidOperation

import cv2
import numpy as np
import segno
import zxingcpp
from PIL import Image

from .schema import Invoice, Party, VatLine

# mainland tax space: (base key, VAT key) per rate
RATE_KEYS = {Decimal("6"): ("I3", "I4"), Decimal("13"): ("I5", "I6"), Decimal("23"): ("I7", "I8")}


def encode(inv: Invoice, software_cert: str = "0000") -> str:
    fields = [
        ("A", inv.supplier.nif),
        ("B", inv.customer.nif or "999999990"),
        ("C", "PT"),
        ("D", inv.invoice_number.split()[0]),
        ("E", "N"),
        ("F", inv.issue_date.strftime("%Y%m%d")),
        ("G", inv.invoice_number),
        ("H", inv.atcud),
        ("I1", "PT"),
    ]
    by_rate = {v.rate: v for v in inv.vat_breakdown}
    for rate, (kb, kv) in RATE_KEYS.items():
        if rate in by_rate:
            fields += [(kb, f"{by_rate[rate].base:.2f}"), (kv, f"{by_rate[rate].amount:.2f}")]
    fields += [
        ("N", f"{inv.vat_total:.2f}"),
        ("O", f"{inv.gross_total:.2f}"),
        ("Q", "x7Qe"),
        ("R", software_cert),
    ]
    return "*".join(f"{k}:{v}" for k, v in fields)


def image(payload: str, size_px: int) -> Image.Image:
    qr = segno.make(payload, error="m", micro=False)
    matrix = np.array([list(row) for row in qr.matrix], dtype=np.uint8)
    matrix = np.pad(matrix, 2)  # quiet zone
    scale = max(1, size_px // matrix.shape[0])
    pixels = np.kron(1 - matrix, np.ones((scale, scale), dtype=np.uint8)) * 255
    return Image.fromarray(pixels.astype(np.uint8))


def parse(payload: str) -> Invoice | None:
    """Turn a payload into a partial invoice (no line items). None if it is not an AT code."""
    data = {}
    for part in payload.split("*"):
        key, sep, value = part.partition(":")
        if sep:
            data[key.strip()] = value.strip()
    if not {"A", "F", "G", "H", "O"} <= data.keys():
        return None
    try:
        breakdown = [
            VatLine(rate=rate, base=Decimal(data[kb]), amount=Decimal(data[kv]))
            for rate, (kb, kv) in RATE_KEYS.items()
            if kb in data and kv in data
        ]
        vat = Decimal(data["N"]) if "N" in data else sum((v.amount for v in breakdown), Decimal(0))
        gross = Decimal(data["O"])
        return Invoice(
            invoice_number=data["G"],
            atcud=data["H"],
            issue_date=datetime.strptime(data["F"], "%Y%m%d").date(),
            supplier=Party(nif=data["A"]),
            customer=Party(nif=data.get("B")),
            vat_breakdown=breakdown,
            net_total=gross - vat,
            vat_total=vat,
            gross_total=gross,
        )
    except (InvalidOperation, ValueError):
        return None


def _zxing(gray: np.ndarray, scale: float = 1.0):
    try:
        results = zxingcpp.read_barcodes(gray, formats=zxingcpp.BarcodeFormat.QRCode)
    except ValueError:  # raised on some damaged symbols
        return None
    for result in results:
        if result.text:
            pos = result.position
            corners = (pos.top_left, pos.top_right, pos.bottom_left, pos.bottom_right)
            xs, ys = [c.x / scale for c in corners], [c.y / scale for c in corners]
            return result.text, (int(min(xs)), int(min(ys)), int(max(xs)), int(max(ys)))
    return None


def read(img: Image.Image | np.ndarray) -> tuple[str | None, tuple[int, int, int, int] | None]:
    """Decode the QR code. Returns the payload and the code's box (x0, y0, x1, y1).

    ZXing reads far more degraded codes than OpenCV's detector, and an unsharp mask
    first recovers most blurred phone captures (on the heavy-noise set: 22 of 40
    pages as is, 36 of 40 with the mask). The box is returned even when decoding
    fails, so that the caller can blank the code before OCR.
    """
    gray = np.asarray(img.convert("L")) if isinstance(img, Image.Image) else img
    attempts = (
        (gray, 1.0),
        (cv2.addWeighted(gray, 1.8, cv2.GaussianBlur(gray, (0, 0), 2), -0.8, 0), 1.0),
        (cv2.resize(gray, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC), 2.0),
    )
    for candidate, scale in attempts:
        if found := _zxing(candidate, scale):
            return found
    detector = cv2.QRCodeDetector()
    text, points, _ = detector.detectAndDecode(gray)
    box = None
    if points is not None and len(points):
        pts = points.reshape(-1, 2)
        x0, y0 = int(pts[:, 0].min()), int(pts[:, 1].min())
        x1, y1 = int(pts[:, 0].max()), int(pts[:, 1].max())
        w, h = x1 - x0, y1 - y0
        # OpenCV also "finds" codes in table rules; accept only a small, square box
        if w > 0 and h > 0 and 0.8 < w / h < 1.25 and w * h < 0.05 * gray.size:
            box = (x0, y0, x1, y1)
    return (text or None), box
