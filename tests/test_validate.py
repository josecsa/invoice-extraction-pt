from decimal import Decimal

from invoicept.validate import validate


def codes(inv):
    return {(i.field, i.code) for i in validate(inv)}


def test_generated_invoice_is_valid(invoice):
    assert validate(invoice) == []


def test_wrong_line_amount(invoice):
    invoice.lines[0].net_amount += Decimal("1.00")
    found = codes(invoice)
    assert ("lines[0].net_amount", "arithmetic") in found
    assert ("net_total", "sum") in found


def test_invalid_rate_and_nif(invoice):
    invoice.lines[0].vat_rate = Decimal("2")
    invoice.supplier.nif = invoice.supplier.nif[:-1] + str((int(invoice.supplier.nif[-1]) + 1) % 10)
    found = codes(invoice)
    assert ("lines[0].vat_rate", "rate") in found
    assert ("supplier.nif", "checksum") in found


def test_atcud_must_match_document_sequence(invoice):
    invoice.atcud = invoice.atcud.rsplit("-", 1)[0] + "-99999"
    assert ("atcud", "sequence") in codes(invoice)


def test_totals(invoice):
    invoice.gross_total += Decimal("0.10")
    assert ("gross_total", "sum") in codes(invoice)


def test_missing_values_are_reported_not_crashing(invoice):
    invoice.lines[0].quantity = None
    invoice.vat_breakdown[0].amount = None
    invoice.net_total = None
    found = codes(invoice)
    assert ("lines[0].quantity", "missing") in found
    assert ("net_total", "missing") in found
