from decimal import Decimal

from invoicept.repair import repair
from invoicept.validate import validate


def test_clean_invoice_untouched(invoice):
    fixed, log = repair(invoice)
    assert log == []
    assert fixed == invoice


def test_lost_digit_in_amount(invoice):
    truth = invoice.lines[0].net_amount
    invoice.lines[0].net_amount = truth / 10  # e.g. "11,57" read as "1,57"
    fixed, log = repair(invoice)
    assert fixed.lines[0].net_amount == truth
    assert validate(fixed) == []
    assert any(c.field == "lines[0].net_amount" for c in log)


def test_missing_quantity_and_garbled_rate(invoice):
    truth = invoice.lines[0].model_copy()
    invoice.lines[0].quantity = None
    invoice.lines[0].vat_rate = Decimal("2")  # "23%" read as "2%"
    fixed, _ = repair(invoice)
    assert fixed.lines[0].quantity == truth.quantity
    assert fixed.lines[0].vat_rate == truth.vat_rate


def test_total_outvoted(invoice):
    truth = invoice.gross_total
    invoice.gross_total = truth + Decimal("100")
    fixed, _ = repair(invoice)
    assert fixed.gross_total == truth


def test_identity_fields_never_auto_corrected(invoice):
    good = invoice.supplier.nif
    bad = good[:-1] + str((int(good[-1]) + 1) % 10)
    invoice.supplier.nif = bad
    fixed, _ = repair(invoice)
    assert fixed.supplier.nif == bad
    issue = next(i for i in validate(fixed) if i.field == "supplier.nif")
    assert issue.code == "checksum"


def test_ambiguity_is_left_for_review(invoice):
    # two lines lose their amount and the totals are gone: nothing to arbitrate with
    invoice.lines[0].net_amount = None
    invoice.lines[0].quantity = None
    invoice.vat_breakdown = []
    invoice.net_total = invoice.vat_total = invoice.gross_total = None
    fixed, _ = repair(invoice)
    assert validate(fixed)
