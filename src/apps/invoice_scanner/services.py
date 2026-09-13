"""Serverless fallback OCR client for the invoice scanner.

Sends invoice images to a free Hugging Face serverless inference model
(impira/layoutlm-document-qa) and normalizes the answers into invoice fields.

Uses only the Python standard library (urllib) so no extra dependency is needed.
"""

import base64
import json
import logging
import re
import urllib.error
import urllib.request

from django.conf import settings

logger = logging.getLogger(__name__)

HF_MODEL_URL = "https://api-inference.huggingface.co/models/impira/layoutlm-document-qa"

MAX_FILE_BYTES = 8 * 1024 * 1024
HF_TIMEOUT_SECONDS = 30

KEY_QUESTIONS: dict[str, str] = {
    "total_amount": "What is the total invoice amount?",
    "invoice_number": "What is the invoice number or bill number?",
    "date": "What is the invoice date?",
    "client_name": "What is the name of the customer or bill-to party?",
}

_AMOUNT_RE = re.compile(r"(\d[\d,]*(?:\.\d{1,2})?)")
_DATE_RE = re.compile(r"(\d{1,4})[\/\-.](\d{1,2})[\/\-.](\d{1,4})")


def _hf_token() -> str:
    return getattr(settings, "HUGGING_FACE_TOKEN", "") or ""


def query_hf_image(image_bytes: bytes, question: str) -> str | None:
    """Ask one question about the image. Returns a raw answer string or None."""
    token = _hf_token()
    if not token:
        return None

    payload = {
        "inputs": {
            "image": base64.b64encode(image_bytes).decode("ascii"),
            "question": question,
        }
    }
    request = urllib.request.Request(
        HF_MODEL_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
    )

    try:
        with urllib.request.urlopen(request, timeout=HF_TIMEOUT_SECONDS) as response:
            body = json.loads(response.read().decode("utf-8"))
    except (urllib.error.HTTPError, urllib.error.URLError, json.JSONDecodeError, TimeoutError) as exc:
        logger.warning("HuggingFace inference request failed: %s", exc)
        return None
    except Exception as exc:  # noqa: BLE001 - the fallback must never raise
        logger.exception("Unexpected HuggingFace inference error: %s", exc)
        return None

    if isinstance(body, dict) and body.get("error"):
        logger.warning("HuggingFace API error payload: %s", body.get("error"))
        return None

    answers = body if isinstance(body, list) else []
    if not answers:
        return None

    best = max(answers, key=lambda item: item.get("score", 0))
    answer = best.get("answer")
    return answer.strip() if isinstance(answer, str) and answer.strip() else None


def _normalize_amount(answer: str) -> float | None:
    raw = (
        str(answer)
        .replace("Rs.", "")
        .replace("Rs", "")
        .replace("रु", "")
        .replace("NPR", "")
        .replace("$", "")
        .replace(",", "")
        .strip()
    )
    match = _AMOUNT_RE.search(raw)
    if not match:
        return None
    try:
        value = float(match.group(1).replace(",", ""))
        return value if value >= 0 else None
    except ValueError:
        return None


def _normalize_date(answer: str) -> str | None:
    match = _DATE_RE.search(str(answer))
    if not match:
        return None
    a, b, c = match.groups()
    limit = 2050
    if c.isdigit() and int(c) > limit:
        return None
    if c.isdigit() and int(c) < 100:
        c = str(int(c) + (1900 if int(c) > 30 else 2000))
    return f"{int(c):04d}-{int(b):02d}-{int(a):02d}"


def extract_invoice_fields(
    image_bytes: bytes, requested_fields: list[str] | None = None
) -> tuple[dict, list[str]]:
    """Extract invoice fields from the image via the HF model.

    Returns (data, missing_fields). Never raises.
    """
    requested = [key for key in (requested_fields or list(KEY_QUESTIONS)) if key in KEY_QUESTIONS]
    data: dict = {}
    missing: list[str] = []

    for key in requested:
        answer = query_hf_image(image_bytes, KEY_QUESTIONS[key])
        if answer is None:
            missing.append(key)
            continue
        if key == "total_amount":
            value = _normalize_amount(answer)
            if value is None:
                missing.append(key)
            else:
                data[key] = value
        elif key == "date":
            value = _normalize_date(answer)
            if value is None:
                missing.append(key)
            else:
                data[key] = value
        else:
            cleaned = " ".join(str(answer).split())
            if cleaned:
                data[key] = cleaned
            else:
                missing.append(key)

    return data, missing