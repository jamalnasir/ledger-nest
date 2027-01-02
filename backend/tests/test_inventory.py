"""Inventory: warehouses, stock from bills and invoices, costing, adjustments, transfers."""

from decimal import Decimal
from typing import Any

from fastapi.testclient import TestClient

from tests.helpers import Account, register
from tests.test_everyday import _item
from tests.test_ledger import TODAY, _codes, _member
from tests.test_roles import _give, _role
from tests.test_tax import _entry_lines, _party, _rate

INVENTORY = "/api/v1/inventory"
ITEMS = "/api/v1/items"
INVOICES = "/api/v1/sales/invoices"
BILLS = "/api/v1/purchases/bills"
VOID = {"entry_date": str(TODAY)}


class Shop:
    """An organisation with one stock item, a customer and a vendor."""

    def __init__(self, client: TestClient, *, method: str = "average") -> None:
        self.client = client
        self.ada = register(client, "ada@example.com")
        self.codes = _codes(client, self.ada)
        if method != "average":
            self.settings(costing_method=method)
        self.widget = _item(
            client,
            self.ada,
            "WIDGET",
            kind="product",
            track_stock=True,
            reorder_level="5",
            income_account_id=self.codes["4000"],
        )["id"]
        self.customer = _party(client, self.ada, "customer")
        self.vendor = _party(client, self.ada, "vendor")

    def settings(self, **changes: Any) -> Any:
        body = {
            "costing_method": "average",
            "inventory_account_id": self.codes["1200"],
            "cogs_account_id": self.codes["5000"],
            **changes,
        }
        return self.client.put(f"{INVENTORY}/settings", json=body, headers=self.ada.headers)

    def _document(self, path: str, party: dict[str, int], dated: str, **line: Any) -> Any:
        body = {
            **party,
            **({"kind": line.pop("kind")} if "kind" in line else {}),
            dated: str(TODAY),
            "post": True,
            "lines": [{"description": "Widgets", "item_id": self.widget, **line}],
        }
        return self.client.post(path, json=body, headers=self.ada.headers)

    def buy(self, quantity: str, price: str, **extra: Any) -> Any:
        # The expense account sent is replaced by the inventory account.
        line = {"quantity": quantity, "unit_price": price, "account_id": self.codes["6300"]}
        response = self._document(
            BILLS, {"vendor_id": self.vendor}, "bill_date", **{**line, **extra}
        )
        assert response.status_code == 201, response.text
        return response.json()

    def sell(self, quantity: str, price: str = "50", **extra: Any) -> Any:
        line = {"quantity": quantity, "unit_price": price, "account_id": self.codes["4000"]}
        return self._document(
            INVOICES, {"customer_id": self.customer}, "invoice_date", **{**line, **extra}
        )

    def void(self, path: str, document: dict[str, Any]) -> Any:
        return self.client.post(
            f"{path}/{document['id']}/void", json=VOID, headers=self.ada.headers
        )

    def stock(self, **params: Any) -> Any:
        report = self.client.get(f"{INVENTORY}/stock", params=params, headers=self.ada.headers)
        assert report.status_code == 200, report.text
        return report.json()

    def on_hand(self) -> tuple[str, str]:
        """The quantity and value of widgets, checked against the inventory account."""
        report = self.stock()
        assert report["total_value"] == report["ledger_value"]
        row = next(row for row in report["rows"] if row["item_id"] == self.widget)
        return row["quantity"], row["value"]

    def entry(self, document: dict[str, Any]) -> dict[str, str]:
        return _entry_lines(self.client, self.ada, document["journal_entry_id"])


def test_buying_and_selling_stock_at_average_cost(client: TestClient) -> None:
    shop = Shop(client)
    first = shop.buy("10", "10")
    assert shop.entry(first) == {"2000": "-100.00", "1200": "100.00"}
    assert first["lines"][0]["account_id"] == shop.codes["1200"]
    second = shop.buy("10", "20")
    assert shop.on_hand() == ("20.0000", "300.0000")

    # Four leave at the average of 15 each.
    sale = shop.sell("4")
    assert sale.status_code == 201, sale.text
    assert shop.entry(sale.json()) == {
        "1100": "200.00",
        "4000": "-200.00",
        "5000": "60.00",
        "1200": "-60.00",
    }
    assert shop.on_hand() == ("16.0000", "240.0000")
    assert sale.json()["lines"][0]["warehouse_id"] is not None

    # More than there is cannot be sold, and the refused invoice takes no number.
    refused = shop.sell("17")
    assert refused.status_code == 409
    assert "has 16 of WIDGET" in refused.json()["detail"]
    assert shop.on_hand() == ("16.0000", "240.0000")

    # A credit note brings one back at what a widget costs now.
    back = shop.sell("1", kind="credit_note")
    assert back.status_code == 201, back.text
    assert shop.entry(back.json()) == {
        "1100": "-50.00",
        "4000": "50.00",
        "5000": "-15.00",
        "1200": "15.00",
    }
    assert shop.on_hand() == ("17.0000", "255.0000")

    # Stock that was partly sold cannot be taken back by voiding the bill.
    stuck = shop.void(BILLS, first)
    assert stuck.status_code == 409
    assert "has since been sold" in stuck.json()["detail"]

    # Voiding the sale puts its four back at what they left for; then the bill can go.
    assert shop.void(INVOICES, sale.json()).status_code == 200
    assert shop.on_hand() == ("21.0000", "315.0000")
    assert shop.void(BILLS, second).status_code == 200
    assert shop.on_hand() == ("11.0000", "115.0000")

    item = next(
        item
        for item in client.get(ITEMS, headers=shop.ada.headers).json()
        if item["code"] == "WIDGET"
    )
    assert (item["track_stock"], item["quantity_on_hand"]) == (True, "11.0000")


def test_first_in_first_out(client: TestClient) -> None:
    shop = Shop(client, method="fifo")
    first = shop.buy("10", "10")
    second = shop.buy("10", "20")
    # Twelve leave: the ten bought first, and two of the next.
    sale = shop.sell("12")
    assert sale.status_code == 201, sale.text
    assert shop.entry(sale.json())["5000"] == "140.00"
    assert shop.on_hand() == ("8.0000", "160.0000")

    # Both receipts have been drawn on, so neither bill can be voided.
    assert shop.void(BILLS, first).status_code == 409
    assert shop.void(BILLS, second).status_code == 409
    # Neither the method nor the inventory account changes once stock has moved.
    assert shop.settings(costing_method="average").status_code == 409
    assert (
        shop.settings(costing_method="fifo", inventory_account_id=shop.codes["1300"]).status_code
        == 409
    )
    assert (
        shop.settings(costing_method="fifo", cogs_account_id=shop.codes["6900"]).status_code == 200
    )

    # A third receipt is untouched, so its bill can still be voided.
    third = shop.buy("5", "30")
    assert shop.void(BILLS, third).status_code == 200
    assert shop.on_hand() == ("8.0000", "160.0000")
    # The rest leaves at 20 each, to the account now chosen for cost of goods sold.
    rest = shop.sell("8")
    assert shop.entry(rest.json())["6900"] == "160.00"
    assert shop.on_hand() == ("0.0000", "0.0000")


def test_a_vendor_credit_sends_stock_back_at_cost(client: TestClient) -> None:
    shop = Shop(client)
    shop.buy("10", "10")
    # The vendor gives 12 each for two that cost 10 each: the 4 over lowers cost of sales.
    credit = shop.buy("2", "12", kind="vendor_credit")
    assert shop.entry(credit) == {"2000": "24.00", "1200": "-20.00", "5000": "-4.00"}
    assert shop.on_hand() == ("8.0000", "80.0000")
    assert shop.void(BILLS, credit).status_code == 200
    assert shop.on_hand() == ("10.0000", "100.0000")


def test_tax_that_cannot_be_claimed_is_part_of_the_cost(client: TestClient) -> None:
    shop = Shop(client)
    sales_tax = _rate(client, shop.ada, shop.codes, "Sales tax", rate="10", recoverable_percent="0")
    bill = shop.buy("10", "10", tax_rate_id=sales_tax)
    assert shop.entry(bill) == {"2000": "-110.00", "1200": "110.00"}
    assert shop.on_hand() == ("10.0000", "110.0000")


def test_adjustments_transfers_and_warehouses(client: TestClient) -> None:
    shop = Shop(client)
    ada, codes, headers = shop.ada, shop.codes, shop.ada.headers
    viewer = _member(client, ada, "vera@example.com", "viewer")

    def warehouse(code: str, **body: Any) -> Any:
        return client.post(
            f"{INVENTORY}/warehouses", json={"code": code, "name": code, **body}, headers=headers
        )

    main = warehouse("MAIN", is_default=True).json()["id"]
    shop_floor = warehouse("SHOP").json()["id"]
    assert warehouse("SHOP").status_code == 409
    assert warehouse("X", is_default=True, is_active=False).status_code == 422

    def adjust(lines: list[dict[str, Any]], account: str, who: Account = ada, **extra: Any) -> Any:
        body = {
            "adjustment_date": str(TODAY),
            "warehouse_id": main,
            "account_id": codes[account],
            "lines": lines,
            **extra,
        }
        return client.post(f"{INVENTORY}/adjustments", json=body, headers=who.headers)

    # Opening stock: five at 8 each, against owner's equity.
    opening = adjust(
        [{"item_id": shop.widget, "quantity": "5", "unit_cost": "8"}],
        "3000",
        reason="Opening stock",
    )
    assert opening.status_code == 201, opening.text
    assert opening.json()["value"] == "40.0000"
    assert shop.entry(opening.json()) == {"1200": "40.00", "3000": "-40.00"}
    assert adjust([{"item_id": shop.widget, "quantity": "1"}], "3000", viewer).status_code == 403
    assert adjust([{"item_id": shop.widget, "quantity": "1"}], "1200").status_code == 422
    assert adjust([{"item_id": shop.widget, "quantity": "0"}], "6900").status_code == 422
    assert adjust([{"item_id": shop.widget, "quantity": "-6"}], "6900").status_code == 409

    # Two are lost: they leave at cost.
    lost = adjust([{"item_id": shop.widget, "quantity": "-2"}], "6900", reason="Damaged")
    assert lost.json()["lines"][0]["value"] == "-16.0000"
    assert shop.entry(lost.json()) == {"6900": "16.00", "1200": "-16.00"}
    assert shop.on_hand() == ("3.0000", "24.0000")
    # Three is at or below the reorder level of five.
    assert shop.stock()["rows"][0]["is_low"] is True

    def transfer(quantity: str, source: int = main, destination: int = shop_floor) -> Any:
        body = {
            "transfer_date": str(TODAY),
            "from_warehouse_id": source,
            "to_warehouse_id": destination,
            "lines": [{"item_id": shop.widget, "quantity": quantity}],
        }
        return client.post(f"{INVENTORY}/transfers", json=body, headers=headers)

    assert transfer("1", main, main).status_code == 422
    assert transfer("4").status_code == 409
    moved = transfer("2")
    assert moved.status_code == 201, moved.text
    assert moved.json()["value"] == "16.0000"
    places = {
        place["warehouse_id"]: (place["quantity"], place["value"])
        for place in shop.stock()["rows"][0]["warehouses"]
    }
    assert places == {main: ("1.0000", "8.0000"), shop_floor: ("2.0000", "16.0000")}
    assert shop.stock(warehouse_id=shop_floor)["total_value"] == "16.0000"
    assert shop.on_hand() == ("3.0000", "24.0000")

    # A sale from the shop floor takes its stock there, not from the main warehouse.
    assert shop.sell("2", warehouse_id=main).status_code == 409
    sale = shop.sell("2", warehouse_id=shop_floor)
    assert sale.status_code == 201, sale.text
    # What was moved has been sold, so the transfer cannot be undone.
    assert (
        client.post(
            f"{INVENTORY}/transfers/{moved.json()['id']}/void", json=VOID, headers=headers
        ).status_code
        == 409
    )
    assert shop.void(INVOICES, sale.json()).status_code == 200
    undone = client.post(
        f"{INVENTORY}/transfers/{moved.json()['id']}/void", json=VOID, headers=headers
    )
    assert undone.status_code == 200, undone.text
    assert undone.json()["status"] == "void"

    # A warehouse that holds stock stays active; an unused one can be deleted.
    keep = {"code": "MAIN", "name": "Main", "is_default": True, "is_active": True}
    assert (
        client.put(
            f"{INVENTORY}/warehouses/{main}",
            json={**keep, "is_default": False, "is_active": False},
            headers=headers,
        ).status_code
        == 409
    )
    assert client.delete(f"{INVENTORY}/warehouses/{main}", headers=headers).status_code == 409
    spare = warehouse("SPARE").json()["id"]
    assert client.delete(f"{INVENTORY}/warehouses/{spare}", headers=headers).status_code == 204

    # The history of the item, newest first, with what was on hand after each movement.
    history = client.get(f"{INVENTORY}/items/{shop.widget}/movements", headers=headers).json()
    assert history["total"] == 8
    assert (history["items"][0]["balance_quantity"], history["items"][0]["balance_value"]) == (
        "3.0000",
        "24.0000",
    )
    assert history["items"][-1]["quantity"] == "5.0000"
    assert sum(Decimal(row["quantity"]) for row in history["items"]) == Decimal(3)

    # Voiding the adjustments empties the warehouse and the inventory account.
    for document in (lost, opening):
        voided = client.post(
            f"{INVENTORY}/adjustments/{document.json()['id']}/void", json=VOID, headers=headers
        )
        assert voided.status_code == 200, voided.text
    assert shop.on_hand() == ("0.0000", "0.0000")
    listed = client.get(f"{INVENTORY}/adjustments", headers=viewer.headers).json()
    assert [row["status"] for row in listed["items"]] == ["void", "void"]


def test_stock_on_an_earlier_day(client: TestClient) -> None:
    shop = Shop(client)
    shop.buy("10", "10")
    yesterday = str(TODAY.replace(day=1)) if TODAY.day > 1 else None
    if yesterday is not None:
        assert shop.stock(as_of=yesterday)["total_value"] == "0.0000"
    today = shop.stock(as_of=str(TODAY))
    assert (today["total_value"], today["ledger_value"]) == ("100.0000", "100.0000")


def test_item_rules_and_roles(client: TestClient) -> None:
    shop = Shop(client)
    headers = shop.ada.headers
    service = client.post(
        ITEMS, json={"code": "HOUR", "name": "Hour", "track_stock": True}, headers=headers
    )
    assert service.status_code == 422
    shop.buy("1", "10")
    item = next(
        item for item in client.get(ITEMS, headers=headers).json() if item["id"] == shop.widget
    )
    untracked = client.put(
        f"{ITEMS}/{shop.widget}", json={**item, "track_stock": False}, headers=headers
    )
    assert untracked.status_code == 409
    assert client.delete(f"{ITEMS}/{shop.widget}", headers=headers).status_code == 409

    # A role with no level for inventory cannot read stock, but can still name a
    # warehouse on an invoice.
    sam = _member(client, shop.ada, "sam@example.com", "viewer")
    role = _role(client, shop.ada, "Sales desk", permissions={"sales": "post"})
    _give(client, shop.ada, "sam@example.com", custom_role_id=role["id"])
    assert client.get(f"{INVENTORY}/stock", headers=sam.headers).status_code == 403
    assert client.get(f"{INVENTORY}/warehouses", headers=sam.headers).status_code == 200
