"""Extraction with a vision-language model behind an OpenAI-compatible API.

Works with a local server (vLLM, Ollama, llama.cpp) or a hosted one. The model is
asked for JSON that matches :class:`Invoice`; the reply then goes through the same
repair and validation as the OCR path, so a model that hallucinates a total is
caught the same way a misread digit is.

    INVOICEPT_VLM_URL=http://localhost:8000/v1 INVOICEPT_VLM_MODEL=Qwen/Qwen2.5-VL-7B-Instruct \\
        invoicept extract invoice.png --backend vlm
"""

from __future__ import annotations

import base64
import io
import json
import os

import httpx
from PIL import Image

from ..schema import Invoice

PROMPT = (
    "Extract the data of this Portuguese invoice. Answer with one JSON object only, matching "
    "this JSON schema. Copy numbers exactly as printed but write decimals with a dot. "
    "issue_date is YYYY-MM-DD. vat_rate and rate are percentages such as 23. "
    "invoice_number keeps the printed form, e.g. 'FT 2026A/15'. atcud is the code after "
    "'ATCUD:'. Use null for anything you cannot read.\n\nSchema:\n"
)


def _image_url(img: Image.Image) -> str:
    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


def _first_json(text: str) -> dict:
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < start:
        raise ValueError("model reply contains no JSON object")
    return json.loads(text[start : end + 1])


def extract(
    img: Image.Image,
    url: str | None = None,
    model: str | None = None,
    api_key: str | None = None,
    timeout: float = 120.0,
) -> Invoice:
    url = (url or os.environ.get("INVOICEPT_VLM_URL", "http://localhost:8000/v1")).rstrip("/")
    model = model or os.environ.get("INVOICEPT_VLM_MODEL", "Qwen/Qwen2.5-VL-7B-Instruct")
    api_key = api_key or os.environ.get("INVOICEPT_VLM_API_KEY", "none")
    schema = json.dumps(Invoice.model_json_schema())
    body = {
        "model": model,
        "temperature": 0,
        "messages": [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": PROMPT + schema},
                    {"type": "image_url", "image_url": {"url": _image_url(img)}},
                ],
            }
        ],
    }
    resp = httpx.post(
        f"{url}/chat/completions",
        json=body,
        headers={"Authorization": f"Bearer {api_key}"},
        timeout=timeout,
    )
    resp.raise_for_status()
    content = resp.json()["choices"][0]["message"]["content"]
    return Invoice.model_validate(_first_json(content))
