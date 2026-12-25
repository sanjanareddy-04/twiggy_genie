"""Razorpay API helpers. Card data and OTPs are exclusively handled by Razorpay Checkout."""

import base64
import hashlib
import hmac
import json
import time
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from fastapi import HTTPException

from app.config import settings

API_BASE = "https://api.razorpay.com/v1"


class RazorpayGateway:
    def __init__(self) -> None:
        if not settings.razorpay_key_id or not settings.razorpay_key_secret:
            raise HTTPException(503, "Online payments are unavailable: configure Razorpay sandbox credentials")
        self.key_id = settings.razorpay_key_id
        self.key_secret = settings.razorpay_key_secret
        self.authorization = "Basic " + base64.b64encode(f"{self.key_id}:{self.key_secret}".encode()).decode()

    def request(self, method: str, path: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        data = json.dumps(payload).encode() if payload is not None else None
        request = Request(
            f"{API_BASE}{path}",
            data=data,
            method=method,
            headers={"Authorization": self.authorization, "Content-Type": "application/json"},
        )
        try:
            with urlopen(request, timeout=15) as response:
                return json.loads(response.read().decode())
        except HTTPError as exc:
            try:
                detail = json.loads(exc.read().decode()).get("error", {}).get("description")
            except (ValueError, AttributeError):
                detail = None
            raise HTTPException(502, detail or "Payment provider request failed") from exc
        except (URLError, TimeoutError) as exc:
            raise HTTPException(502, "Payment provider is temporarily unavailable") from exc

    def create_order(self, amount_paise: int, receipt: str, notes: dict[str, str]) -> dict[str, Any]:
        return self.request(
            "POST",
            "/orders",
            {"amount": amount_paise, "currency": "INR", "receipt": receipt[:40], "notes": notes},
        )

    def create_upi_qr(self, amount_paise: int, reference: str, notes: dict[str, str]) -> dict[str, Any]:
        return self.request(
            "POST",
            "/payments/qr_codes",
            {
                "type": "upi_qr",
                "name": "Twiggy + Genie",
                "usage": "single_use",
                "fixed_amount": True,
                "payment_amount": amount_paise,
                "description": f"Twiggy order {reference[:8]}",
                "close_by": int(time.time()) + 600,
                "notes": notes,
            },
        )

    def payment(self, payment_id: str) -> dict[str, Any]:
        return self.request("GET", f"/payments/{payment_id}")

    def capture(self, payment_id: str, amount_paise: int) -> dict[str, Any]:
        return self.request("POST", f"/payments/{payment_id}/capture", {"amount": amount_paise, "currency": "INR"})

    def qr_payments(self, qr_id: str) -> dict[str, Any]:
        return self.request("GET", f"/payments/qr_codes/{qr_id}/payments")

    def refund(self, payment_id: str, amount_paise: int) -> dict[str, Any]:
        return self.request("POST", f"/payments/{payment_id}/refund", {"amount": amount_paise})


def verify_checkout_signature(order_id: str, payment_id: str, signature: str) -> bool:
    if not settings.razorpay_key_secret:
        return False
    digest = hmac.new(
        settings.razorpay_key_secret.encode(),
        f"{order_id}|{payment_id}".encode(),
        hashlib.sha256,
    ).hexdigest()
    return hmac.compare_digest(digest, signature)


def verify_webhook_signature(body: bytes, signature: str | None) -> bool:
    if not settings.razorpay_webhook_secret or not signature:
        return False
    digest = hmac.new(settings.razorpay_webhook_secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(digest, signature)
