"""Portuguese tax number (NIF / NIPC) validation.

A NIF has nine digits. The last one is a mod-11 check digit over the first eight,
weighted 9 down to 2. The first digit encodes the kind of entity, and only some
prefixes are issued.
"""

from __future__ import annotations

import random

# 1-3: individuals, 45: non-residents, 5: companies, 6: public bodies,
# 70-79: inheritances and other, 8: sole traders (legacy), 9: irregular entities.
VALID_PREFIXES = ("1", "2", "3", "45", "5", "6", "70", "71", "72", "74", "75", "77", "79", "8", "9")

# Used on invoices to anonymous consumers ("consumidor final").
FINAL_CONSUMER = "999999990"


def check_digit(first_eight: str) -> int:
    total = sum(int(d) * (9 - i) for i, d in enumerate(first_eight))
    rest = total % 11
    return 0 if rest < 2 else 11 - rest


def is_valid(nif: str) -> bool:
    if len(nif) != 9 or not nif.isdigit():
        return False
    if not nif.startswith(VALID_PREFIXES):
        return False
    return int(nif[8]) == check_digit(nif[:8])


def generate(rng: random.Random, prefix: str = "5") -> str:
    body = prefix + "".join(str(rng.randint(0, 9)) for _ in range(8 - len(prefix)))
    return body + str(check_digit(body))


# Digits that OCR engines confuse with each other on printed text.
DIGIT_CONFUSIONS = {
    "0": "689",
    "1": "74",
    "2": "73",
    "3": "8952",
    "4": "19",
    "5": "6839",
    "6": "5809",
    "7": "12",
    "8": "36095",
    "9": "8034",
}


def near_valid(value: str) -> list[str]:
    """Valid NIFs one OCR confusion away from an invalid reading, as review hints.

    Identity fields are never corrected automatically: the check digit catches most
    misreads but cannot say which digit was wrong, and booking an invoice against
    the wrong supplier is worse than asking.
    """
    if is_valid(value) or len(value) != 9 or not value.isdigit():
        return []
    out = set()
    for i, d in enumerate(value):
        for alt in DIGIT_CONFUSIONS[d]:
            cand = value[:i] + alt + value[i + 1 :]
            if is_valid(cand):
                out.add(cand)
    return sorted(out)
