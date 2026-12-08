import random
import shutil

import pytest

from invoicept.synth import random_invoice

has_tesseract = shutil.which("tesseract") is not None
needs_ocr = pytest.mark.skipif(not has_tesseract, reason="tesseract not installed")


@pytest.fixture
def invoice():
    return random_invoice(random.Random(42))
