from invoicept import qr
from invoicept.pipeline import merge_qr
from invoicept.schema import Invoice


def test_payload_roundtrip(invoice):
    payload = qr.encode(invoice)
    assert payload.startswith(f"A:{invoice.supplier.nif}*B:{invoice.customer.nif}*C:PT*D:FT")
    back = qr.parse(payload)
    for field in ("invoice_number", "atcud", "issue_date", "net_total", "vat_total", "gross_total"):
        assert getattr(back, field) == getattr(invoice, field)
    assert back.vat_breakdown == invoice.vat_breakdown


def test_image_roundtrip(invoice):
    payload = qr.encode(invoice)
    text, box = qr.read(qr.image(payload, 220))
    assert text == payload
    assert box is not None


def test_not_an_at_code():
    assert qr.parse("https://example.com") is None


def test_merge_takes_fiscal_fields_keeps_lines(invoice):
    ocr = invoice.model_copy(deep=True)
    ocr.atcud = "WRONG000-1"
    ocr.gross_total = None
    merged, log = merge_qr(ocr, qr.parse(qr.encode(invoice)))
    assert merged.atcud == invoice.atcud
    assert merged.gross_total == invoice.gross_total
    assert merged.lines == invoice.lines
    assert {c.field for c in log} >= {"atcud", "gross_total"}


def test_merge_into_empty_extraction(invoice):
    merged, _ = merge_qr(Invoice(), qr.parse(qr.encode(invoice)))
    assert merged.supplier.nif == invoice.supplier.nif
