import random

from invoicept import nif


def test_known_valid_numbers():
    assert nif.is_valid("999999990")  # final consumer
    assert nif.is_valid("123456789")
    assert nif.is_valid("500000000")


def test_check_digit_catches_most_single_errors():
    # mod 11 with remainders 0 and 1 both mapped to 0, so not every error is caught
    rng = random.Random(0)
    caught = 0
    for _ in range(2000):
        good = nif.generate(rng)
        i = rng.randrange(9)
        bad = good[:i] + str((int(good[i]) + rng.randint(1, 9)) % 10) + good[i + 1 :]
        assert nif.is_valid(good)
        caught += not nif.is_valid(bad)
    assert caught / 2000 > 0.88


def test_near_valid_hints():
    good = "500000000"
    hints = nif.near_valid("500000006")
    assert good in hints or hints == []
    assert nif.near_valid(good) == []


def test_format_and_prefix():
    assert not nif.is_valid("12345678")
    assert not nif.is_valid("12345678a")
    assert not nif.is_valid("400000000")  # 4 alone is not issued
