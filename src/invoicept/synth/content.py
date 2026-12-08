"""Random but internally consistent invoice content."""

from __future__ import annotations

import random
import string
from datetime import date, timedelta
from decimal import Decimal

from .. import nif
from ..schema import Invoice, LineItem, Party, VatLine
from ..validate import money

SURNAMES = (
    "Silva",
    "Ferreira",
    "Costa",
    "Martins",
    "Rodrigues",
    "Lopes",
    "Gomes",
    "Carvalho",
    "Pinto",
    "Teixeira",
    "Moreira",
    "Correia",
    "Mendes",
    "Nunes",
    "Soares",
    "Vieira",
    "Ribeiro",
    "Fonseca",
    "Machado",
    "Azevedo",
)
SECTORS = (
    "Distribuição",
    "Informática",
    "Comércio",
    "Serviços",
    "Soluções Técnicas",
    "Alimentar",
    "Equipamentos",
    "Logística",
    "Papelaria",
    "Engenharia",
)
FIRST_NAMES = ("Ana", "João", "Maria", "Pedro", "Rita", "Miguel", "Sofia", "Tiago", "Inês", "Rui")
STREETS = (
    "Rua da Liberdade",
    "Avenida da República",
    "Rua de Santa Catarina",
    "Rua Central",
    "Avenida dos Combatentes",
    "Rua do Comércio",
    "Travessa do Carmo",
    "Rua das Flores",
    "Avenida Dom João II",
    "Rua Nova do Almada",
)
CITIES = (
    ("4000", "Porto"),
    ("1000", "Lisboa"),
    ("3000", "Coimbra"),
    ("4700", "Braga"),
    ("8000", "Faro"),
    ("3800", "Aveiro"),
    ("4450", "Matosinhos"),
    ("2400", "Leiria"),
    ("4900", "Viana do Castelo"),
    ("7000", "Évora"),
)
# (description, VAT rate, typical unit price range, integer quantities only)
CATALOG = (
    ("Pão de forma integral", 6, (1.2, 3.5), True),
    ("Leite meio-gordo 1L", 6, (0.7, 1.2), True),
    ("Água mineral 1,5L", 6, (0.3, 0.9), True),
    ("Azeite virgem extra 750ml", 6, (5.0, 11.0), True),
    ("Fruta da época (kg)", 6, (1.0, 4.0), False),
    ("Livro técnico", 6, (18.0, 65.0), True),
    ("Refeição de grupo", 13, (9.0, 25.0), True),
    ("Vinho tinto 75cl", 13, (3.5, 18.0), True),
    ("Conserva de atum", 13, (1.1, 3.9), True),
    ("Serviço de manutenção", 23, (40.0, 250.0), False),
    ("Licença de software (mensal)", 23, (9.0, 120.0), True),
    ("Cabo HDMI 2m", 23, (4.0, 15.0), True),
    ("Toner para impressora", 23, (25.0, 90.0), True),
    ("Consultoria técnica (hora)", 23, (35.0, 95.0), False),
    ("Papel A4 500 folhas", 23, (3.5, 7.0), True),
    ("Cadeira de escritório", 23, (60.0, 320.0), True),
    ("Deslocação", 23, (15.0, 80.0), True),
    ("Monitor 27 polegadas", 23, (150.0, 420.0), True),
)
SERIES = ("2026A", "A", "001", "FT26", "B2026")


def company_name(rng: random.Random) -> str:
    a, b = rng.sample(SURNAMES, 2)
    pattern = rng.choice(
        (
            f"{a} & {b}, Lda",
            f"{a} {rng.choice(SECTORS)}, S.A.",
            f"{a} {rng.choice(SECTORS)} Unipessoal, Lda",
            f"{rng.choice(SECTORS)} {a}, Lda",
        )
    )
    return pattern


def address(rng: random.Random) -> str:
    code, city = rng.choice(CITIES)
    return f"{rng.choice(STREETS)}, {rng.randint(1, 450)}, {code}-{rng.randint(0, 999):03d} {city}"


def random_invoice(rng: random.Random) -> Invoice:
    supplier = Party(name=company_name(rng), nif=nif.generate(rng, "5"), address=address(rng))
    kind = rng.random()
    if kind < 0.25:
        customer = Party(name="Consumidor final", nif=nif.FINAL_CONSUMER)
    elif kind < 0.6:
        person = f"{rng.choice(FIRST_NAMES)} {rng.choice(SURNAMES)}"
        customer = Party(
            name=person, nif=nif.generate(rng, rng.choice("123")), address=address(rng)
        )
    else:
        customer = Party(name=company_name(rng), nif=nif.generate(rng, "5"), address=address(rng))

    lines = []
    for desc, rate, (lo, hi), whole in rng.sample(CATALOG, rng.randint(1, 8)):
        qty = Decimal(rng.randint(1, 12)) if whole else Decimal(str(round(rng.uniform(0.5, 9), 2)))
        price = Decimal(str(round(rng.uniform(lo, hi), 2)))
        lines.append(
            LineItem(
                description=desc,
                quantity=qty,
                unit_price=price,
                vat_rate=Decimal(rate),
                net_amount=money(qty * price),
            )
        )

    breakdown = []
    for rate in sorted({line.vat_rate for line in lines}):
        base = sum((x.net_amount for x in lines if x.vat_rate == rate), Decimal(0))
        breakdown.append(VatLine(rate=rate, base=base, amount=money(base * rate / 100)))
    net = sum((v.base for v in breakdown), Decimal(0))
    vat = sum((v.amount for v in breakdown), Decimal(0))

    seq = rng.randint(1, 4999)
    code = "".join(rng.choices(string.ascii_uppercase + string.digits, k=8))
    return Invoice(
        invoice_number=f"FT {rng.choice(SERIES)}/{seq}",
        atcud=f"{code}-{seq}",
        issue_date=date(2026, 1, 1) + timedelta(days=rng.randint(0, 330)),
        supplier=supplier,
        customer=customer,
        lines=lines,
        vat_breakdown=breakdown,
        net_total=net,
        vat_total=vat,
        gross_total=net + vat,
    )
