"""Synthetic Portuguese invoices with exact ground truth.

Real supplier invoices contain personal and commercial data, so the benchmark is
built from generated documents instead: fictitious companies with valid NIFs,
realistic line items and VAT rates, several layouts, and scanner-like noise.
"""

from .content import random_invoice
from .noise import NOISE_LEVELS, degrade
from .render import LAYOUTS, render

__all__ = ["LAYOUTS", "NOISE_LEVELS", "degrade", "random_invoice", "render"]
