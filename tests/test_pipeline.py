import io
import random

import pytest
from fastapi.testclient import TestClient

from invoicept.api import app
from invoicept.extract.rules import extract, parse_item
from invoicept.ocr import Line, Word
from invoicept.pipeline import process_image
from invoicept.synth import random_invoice, render

from .conftest import needs_ocr


def line(text: str) -> Line:
    words = [Word(t, 10 * i, 0, 10 * i + 8, 10, 90.0) for i, t in enumerate(text.split())]
    return Line(words, [words])


def test_parse_row_shapes():
    item = parse_item(line("Cabo HDMI 2m 3 4,50 23% 13,50 €"))
    assert (item.description, item.quantity, item.vat_rate) == ("Cabo HDMI 2m", 3, 23)
    lost_qty = parse_item(line("Conserva de atum 1,36 13% 6,80"))
    assert lost_qty.quantity is None and lost_qty.unit_price is not None
    lost_rate = parse_item(line("Livro técnico 56,27 e 337,62"))
    assert lost_rate.vat_rate is None and lost_rate.net_amount is not None
    assert parse_item(line("Processado por programa certificado")) is None


def test_extract_from_text_lines():
    lines = [
        line("Silva & Costa, Lda"),
        line("NIF: 500000000"),
        line("Fatura n.º FT A/12"),
        line("Data: 03-04-2026"),
        line("ATCUD: ABCD1234-12"),
        line("NIF adquirente: 999999990"),
        line("Descrição Qtd. Preço IVA Total"),
        line("Papel A4 500 folhas 2 5,00 23% 10,00"),
        line("Subtotal 10,00"),
        line("Total IVA 2,30"),
        line("Total a Pagar 12,30"),
    ]
    inv = extract(lines)
    assert inv.invoice_number == "FT A/12"
    assert inv.atcud == "ABCD1234-12"
    assert (inv.supplier.nif, inv.customer.nif) == ("500000000", "999999990")
    assert len(inv.lines) == 1
    assert str(inv.gross_total) == "12.30"


@needs_ocr
@pytest.mark.ocr
@pytest.mark.parametrize("layout", ["classic", "modern", "compact", "serif"])
def test_end_to_end_clean_page(layout):
    truth = random_invoice(random.Random(5))
    result = process_image(render(truth, layout, with_qr=False))
    assert result.invoice.gross_total == truth.gross_total
    assert result.invoice.supplier.nif == truth.supplier.nif
    assert len(result.invoice.lines) == len(truth.lines)


@needs_ocr
@pytest.mark.ocr
def test_api_roundtrip():
    truth = random_invoice(random.Random(9))
    buf = io.BytesIO()
    render(truth, "classic").save(buf, format="PNG")
    client = TestClient(app)
    resp = client.post("/extract", files={"file": ("f.png", buf.getvalue(), "image/png")})
    assert resp.status_code == 200
    body = resp.json()
    assert body["qr_found"] is True
    assert body["invoice"]["atcud"] == truth.atcud
    assert body["status"] == "accepted"


def test_api_rejects_non_images():
    client = TestClient(app)
    resp = client.post("/extract", files={"file": ("x.txt", b"hello", "text/plain")})
    assert resp.status_code == 415


def test_vat_summary_styles():
    lines = [
        line("Descrição Qtd. Preço IVA Total"),
        line("Papel A4 500 folhas 2 5,00 23% 10,00"),
        line("Leite meio-gordo 1L 1 1,00 6% 1,00"),
        line("IVA 23% Base 10,00 Valor 2,30"),
        line("6% 1,00 € 0,06 €"),
    ]
    rows = {(v.rate, v.base, v.amount) for v in extract(lines).vat_breakdown}
    assert {(r, str(b), str(a)) for r, b, a in rows} == {(23, "10.00", "2.30"), (6, "1.00", "0.06")}
