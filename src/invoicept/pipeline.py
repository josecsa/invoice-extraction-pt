"""Page image in, checked invoice out."""

from __future__ import annotations

from dataclasses import asdict, dataclass

from PIL import Image, ImageDraw

from . import qr
from .extract.rules import extract
from .ocr import read_page
from .repair import Correction, repair
from .schema import Invoice
from .validate import Issue, validate

QR_FIELDS = (
    "invoice_number",
    "atcud",
    "issue_date",
    "net_total",
    "vat_total",
    "gross_total",
)


@dataclass
class Result:
    invoice: Invoice
    raw: Invoice
    corrections: list[Correction]
    issues: list[Issue]
    qr_found: bool = False

    @property
    def status(self) -> str:
        """``accepted`` can be booked without a human; ``review`` names what to check."""
        return "accepted" if not self.issues else "review"

    def to_dict(self) -> dict:
        return {
            "status": self.status,
            "qr_found": self.qr_found,
            "invoice": self.invoice.model_dump(mode="json"),
            "corrections": [asdict(c) for c in self.corrections],
            "issues": [asdict(i) for i in self.issues],
        }


def merge_qr(inv: Invoice, from_qr: Invoice) -> tuple[Invoice, list[Correction]]:
    """Take the fiscal fields from the QR code; keep OCR for names and line items."""
    inv = inv.model_copy(deep=True)
    log = []

    def note(field, old, new):
        if old != new:
            log.append(Correction(field, str(old), str(new), "QR code"))

    for field in QR_FIELDS:
        note(field, getattr(inv, field), getattr(from_qr, field))
        setattr(inv, field, getattr(from_qr, field))
    for party in ("supplier", "customer"):
        old, new = getattr(inv, party).nif, getattr(from_qr, party).nif
        note(f"{party}.nif", old, new)
        getattr(inv, party).nif = new
    if [v.model_dump() for v in inv.vat_breakdown] != [
        v.model_dump() for v in from_qr.vat_breakdown
    ]:
        log.append(Correction("vat_breakdown", "OCR", "QR", "QR code"))
    inv.vat_breakdown = from_qr.vat_breakdown
    return inv, log


def process_invoice(
    raw: Invoice, use_repair: bool = True, from_qr: Invoice | None = None
) -> Result:
    inv, log = merge_qr(raw, from_qr) if from_qr is not None else (raw, [])
    if use_repair:
        inv, more = repair(inv)
        log += more
    return Result(
        invoice=inv, raw=raw, corrections=log, issues=validate(inv), qr_found=from_qr is not None
    )


def blank(img: Image.Image, box: tuple[int, int, int, int] | None, pad: int = 12) -> Image.Image:
    """Paint over the QR code so that OCR does not read its modules as text."""
    if box is None:
        return img
    out = img.convert("L").copy()
    x0, y0, x1, y1 = box
    ImageDraw.Draw(out).rectangle((x0 - pad, y0 - pad, x1 + pad, y1 + pad), fill=255)
    return out


def process_image(
    img: Image.Image, use_repair: bool = True, use_qr: bool = True, lang: str = "por"
) -> Result:
    from_qr = None
    if use_qr:
        payload, box = qr.read(img)
        from_qr = qr.parse(payload) if payload else None
        img = blank(img, box)
    return process_invoice(extract(read_page(img, lang)), use_repair, from_qr)
