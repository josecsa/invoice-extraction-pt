from datetime import date
from decimal import Decimal

from invoicept.extract.parse import parse_date, parse_money, parse_number, parse_rate


def test_portuguese_amounts():
    assert parse_money("1.234,56 €") == Decimal("1234.56")
    assert parse_money("0,99") == Decimal("0.99")
    assert parse_money("12.345.678,90") == Decimal("12345678.90")


def test_ocr_damaged_amounts():
    assert parse_money("229.91") == Decimal("229.91")  # comma read as dot
    assert parse_money("4115") == Decimal("41.15")  # decimal mark lost
    assert parse_money("231€") == Decimal("2.31")
    assert parse_money("1O,5O") == Decimal("10.50")  # letter O for zero
    assert parse_money("abc") is None
    assert parse_money("6,2") is None  # a digit is missing: refuse to guess


def test_quantities_and_rates():
    assert parse_number("5,35") == Decimal("5.35")
    assert parse_number("12") == Decimal("12")
    assert parse_rate("23%") == Decimal("23")
    assert parse_rate("13 %") == Decimal("13")
    assert parse_rate("e") is None


def test_dates():
    assert parse_date("Data: 27-08-2026") == date(2026, 8, 27)
    assert parse_date("Emitida em: 27.08.2026") == date(2026, 8, 27)
    assert parse_date("Data de emissão: 2026-08-27") == date(2026, 8, 27)
    assert parse_date("31-02-2026") is None
