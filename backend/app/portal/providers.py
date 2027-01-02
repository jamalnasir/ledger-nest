"""Payment providers. Each makes a payment page and reads its own notifications.

Adding one means a class with `create_checkout` and `read_event`, and a line in
`PROVIDERS`. Nothing else in the application knows which provider is in use.
"""

import hashlib
import hmac
import json
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal
from typing import Protocol

from app.core.config import get_settings
from app.ledger.documents import money_places


class ProviderError(Exception):
    """The provider refused, could not be reached, or sent something that is not its own."""


@dataclass(frozen=True)
class Checkout:
    reference: str
    url: str


@dataclass(frozen=True)
class Event:
    reference: str
    paid: bool


class Provider(Protocol):
    def create_checkout(
        self,
        secret_key: str,
        *,
        amount: Decimal,
        currency: str,
        description: str,
        return_url: str,
        company_id: int,
    ) -> Checkout: ...

    def read_event(
        self, headers: Mapping[str, str], body: bytes, webhook_secret: str
    ) -> Event | None:
        """The payment a notification is about, or None for one of no interest.

        Raises `ProviderError` if the notification is not signed by the provider.
        """
        ...


def _signature(secret: str, payload: bytes) -> str:
    return hmac.new(secret.encode(), payload, hashlib.sha256).hexdigest()


class StripeProvider:
    """Stripe Checkout: the customer pays on Stripe's page, and Stripe notifies us."""

    API = "https://api.stripe.com/v1/checkout/sessions"
    TOLERANCE_SECONDS = 300

    def create_checkout(
        self,
        secret_key: str,
        *,
        amount: Decimal,
        currency: str,
        description: str,
        return_url: str,
        company_id: int,
    ) -> Checkout:
        # Stripe takes amounts in the smallest unit of the currency: cents, not dollars.
        units = int(amount.scaleb(money_places(currency)).to_integral_value())
        form = {
            "mode": "payment",
            "success_url": return_url,
            "cancel_url": return_url,
            "line_items[0][quantity]": "1",
            "line_items[0][price_data][currency]": currency.lower(),
            "line_items[0][price_data][unit_amount]": str(units),
            "line_items[0][price_data][product_data][name]": description,
        }
        request = urllib.request.Request(  # noqa: S310 (a fixed https address)
            self.API,
            data=urllib.parse.urlencode(form).encode(),
            headers={"Authorization": f"Bearer {secret_key}"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=20) as response:  # noqa: S310
                answer = json.loads(response.read())
        except urllib.error.HTTPError as error:
            detail = error.read().decode(errors="replace")[:300]
            raise ProviderError(f"Stripe refused the payment page: {detail}") from error
        except (OSError, ValueError) as error:
            raise ProviderError("Stripe could not be reached") from error
        return Checkout(reference=str(answer["id"]), url=str(answer["url"]))

    def read_event(
        self, headers: Mapping[str, str], body: bytes, webhook_secret: str
    ) -> Event | None:
        parts = dict(
            part.split("=", 1)
            for part in headers.get("stripe-signature", "").split(",")
            if "=" in part
        )
        timestamp, given = parts.get("t", ""), parts.get("v1", "")
        expected = _signature(webhook_secret, f"{timestamp}.".encode() + body)
        if not timestamp.isdigit() or not hmac.compare_digest(expected, given):
            raise ProviderError("The notification is not signed by Stripe")
        if abs(time.time() - int(timestamp)) > self.TOLERANCE_SECONDS:
            raise ProviderError("The notification is too old")
        event = json.loads(body)
        if event.get("type") != "checkout.session.completed":
            return None
        session = event.get("data", {}).get("object", {})
        return Event(
            reference=str(session.get("id", "")), paid=session.get("payment_status") == "paid"
        )


class FakeProvider:
    """A stand-in for trying the flow with no provider account. It takes no money: its
    payment page is a page of this application with a button.
    """

    def create_checkout(
        self,
        secret_key: str,
        *,
        amount: Decimal,
        currency: str,
        description: str,
        return_url: str,
        company_id: int,
    ) -> Checkout:
        reference = f"fake_{secrets.token_urlsafe(18)}"
        query = urllib.parse.urlencode(
            {
                "ref": reference,
                "company": company_id,
                "amount": f"{amount:.2f}",
                "currency": currency,
                "what": description,
                "back": return_url,
            }
        )
        return Checkout(reference, f"{get_settings().app_url.rstrip('/')}/pay/test?{query}")

    def read_event(
        self, headers: Mapping[str, str], body: bytes, webhook_secret: str
    ) -> Event | None:
        if not hmac.compare_digest(
            _signature(webhook_secret, body), headers.get("x-signature", "")
        ):
            raise ProviderError("The notification is not signed")
        event = json.loads(body)
        return Event(reference=str(event.get("reference", "")), paid=bool(event.get("paid")))


PROVIDERS: dict[str, Provider] = {"stripe": StripeProvider(), "fake": FakeProvider()}
PROVIDER_LABELS = {"stripe": "Stripe", "fake": "Test provider (takes no money)"}
