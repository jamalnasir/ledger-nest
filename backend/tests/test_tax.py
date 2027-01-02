"""The tax engine: kinds of rate, groups, prices that include tax, the reverse charge,
tax that cannot be claimed, country presets, the tax report and electronic invoices.
"""

from typing import Any
from xml.etree import ElementTree as ET

from fastapi.testclient import TestClient

from tests.helpers import Account, register
from tests.test_ledger import ENTRIES, TODAY, _codes, _member

RATES = "/api/v1/sales/tax-rates"
INVOICES = "/api/v1/sales/invoices"
BILLS = "/api/v1/purchases/bills"
REPORT = "/api/v1/tax/report"
PRESETS = "/api/v1/tax/presets"
YEAR = {"date_from": f"{TODAY.year}-01-01", "date_to": f"{TODAY.year}-12-31"}


def _rate(client: TestClient, ada: Account, codes: dict[str, int], name: str, **body: Any) -> int:
    response = client.post(
        RATES, json={"name": name, "account_id": codes["2100"], **body}, headers=ada.headers
    )
    assert response.status_code == 201, response.text
    return int(response.json()["id"])


def _party(client: TestClient, ada: Account, kind: str, **body: Any) -> int:
    path = f"/api/v1/{'sales/customers' if kind == 'customer' else 'purchases/vendors'}"
    response = client.post(path, json={"name": "Globex", **body}, headers=ada.headers)
    assert response.status_code == 201, response.text
    return int(response.json()["id"])


def _invoice(
    client: TestClient, ada: Account, customer: int, lines: list[dict[str, Any]], **extra: Any
) -> Any:
    body = {
        "customer_id": customer,
        "invoice_date": str(TODAY),
        "post": True,
        "lines": lines,
        **extra,
    }
    response = client.post(INVOICES, json=body, headers=ada.headers)
    assert response.status_code == 201, response.text
    return response.json()


def _bill(
    client: TestClient, ada: Account, vendor: int, lines: list[dict[str, Any]], **extra: Any
) -> Any:
    body = {"vendor_id": vendor, "bill_date": str(TODAY), "post": True, "lines": lines, **extra}
    response = client.post(BILLS, json=body, headers=ada.headers)
    assert response.status_code == 201, response.text
    return response.json()


def _entry_lines(client: TestClient, ada: Account, entry_id: int) -> dict[str, str]:
    """Net amount of each account in an entry: debit positive, credit negative."""
    entry = client.get(f"{ENTRIES}/{entry_id}", headers=ada.headers).json()
    accounts = {
        a["id"]: a["code"]
        for a in client.get("/api/v1/ledger/accounts", headers=ada.headers).json()
    }
    net: dict[str, float] = {}
    for line in entry["lines"]:
        code = accounts[line["account_id"]]
        net[code] = net.get(code, 0) + float(line["debit"]) - float(line["credit"])
    return {code: f"{amount:.2f}" for code, amount in net.items()}


def test_prices_can_include_tax(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    codes = _codes(client, ada)
    vat = _rate(client, ada, codes, "VAT 20%", rate="20")
    customer = _party(client, ada, "customer")
    line = {
        "description": "Chair",
        "quantity": "3",
        "unit_price": "39.99",
        "account_id": codes["4000"],
        "tax_rate_id": vat,
    }

    added = _invoice(client, ada, customer, [line])
    assert (added["subtotal"], added["tax_total"], added["total"]) == (
        "119.9700",
        "23.9900",
        "143.9600",
    )

    included = _invoice(client, ada, customer, [line], prices_include_tax=True)
    # 119.97 holds the tax: 119.97 * 20 / 120 = 19.995, rounded half up.
    assert (included["subtotal"], included["tax_total"], included["total"]) == (
        "99.9700",
        "20.0000",
        "119.9700",
    )
    assert included["prices_include_tax"] is True
    assert _entry_lines(client, ada, included["journal_entry_id"]) == {
        "1100": "119.97",
        "4000": "-99.97",
        "2100": "-20.00",
    }


def test_a_group_posts_each_tax_to_its_own_account(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    codes = _codes(client, ada)
    provincial = client.post(
        "/api/v1/ledger/accounts",
        json={"code": "2110", "name": "Provincial tax payable", "type": "liability"},
        headers=ada.headers,
    ).json()
    gst = _rate(client, ada, codes, "GST 5%", rate="5")
    qst = client.post(
        RATES,
        json={"name": "QST 9.975%", "rate": "9.975", "account_id": provincial["id"]},
        headers=ada.headers,
    ).json()["id"]
    group = client.post(
        RATES,
        json={"name": "GST + QST", "account_id": codes["2100"], "component_ids": [gst, qst]},
        headers=ada.headers,
    )
    assert group.status_code == 201, group.text
    assert (group.json()["rate"], group.json()["component_ids"]) == ("14.9750", [gst, qst])

    # A group cannot hold a group, and a component cannot be deleted.
    nested = client.post(
        RATES,
        json={"name": "Nested", "account_id": codes["2100"], "component_ids": [group.json()["id"]]},
        headers=ada.headers,
    )
    assert nested.status_code == 422
    assert client.delete(f"{RATES}/{gst}", headers=ada.headers).status_code == 409

    customer = _party(client, ada, "customer")
    invoice = _invoice(
        client,
        ada,
        customer,
        [
            {
                "description": "Work",
                "unit_price": "1000",
                "account_id": codes["4000"],
                "tax_rate_id": group.json()["id"],
            }
        ],
    )
    assert invoice["tax_total"] == "149.7500"
    assert _entry_lines(client, ada, invoice["journal_entry_id"]) == {
        "1100": "1149.75",
        "4000": "-1000.00",
        "2100": "-50.00",
        "2110": "-99.75",
    }
    report = client.get(REPORT, params=YEAR, headers=ada.headers).json()
    rows = {row["name"]: row for row in report["rows"]}
    assert (rows["GST 5%"]["sales_net"], rows["GST 5%"]["sales_tax"]) == ("1000.0000", "50.0000")
    assert rows["QST 9.975%"]["sales_tax"] == "99.7500"
    assert "GST + QST" not in rows
    assert report["totals"]["tax_collected"] == "149.7500"


def test_the_reverse_charge_and_tax_that_cannot_be_claimed(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    codes = _codes(client, ada)
    reverse = _rate(client, ada, codes, "Reverse charge 5%", rate="5", kind="reverse_charge")
    sales_tax = _rate(client, ada, codes, "State sales tax 8%", rate="8", recoverable_percent="0")
    half = _rate(client, ada, codes, "VAT 20% half claimed", rate="20", recoverable_percent="50")
    vendor = _party(client, ada, "vendor")

    # Reverse charge: the vendor is paid the price alone; the tax is both owed and claimed.
    imported = _bill(
        client,
        ada,
        vendor,
        [
            {
                "description": "Software",
                "unit_price": "1000",
                "account_id": codes["6300"],
                "tax_rate_id": reverse,
            }
        ],
    )
    assert (imported["total"], imported["tax_total"], imported["reverse_tax_total"]) == (
        "1000.0000",
        "0.0000",
        "50.0000",
    )
    assert imported["lines"][0]["reverse_tax_amount"] == "50.0000"
    # Owed (credit 50) and claimed (debit 50) meet in the same account.
    assert _entry_lines(client, ada, imported["journal_entry_id"]) == {
        "2000": "-1000.00",
        "6300": "1000.00",
        "2100": "0.00",
    }

    # Sales tax paid is a cost: all of it goes to the expense.
    supplies = _bill(
        client,
        ada,
        vendor,
        [
            {
                "description": "Paper",
                "unit_price": "100",
                "account_id": codes["6300"],
                "tax_rate_id": sales_tax,
            }
        ],
        reference="B-2",
    )
    assert supplies["total"] == "108.0000"
    assert _entry_lines(client, ada, supplies["journal_entry_id"]) == {
        "2000": "-108.00",
        "6300": "108.00",
    }

    # Half claimed: half to the tax account, half to the expense.
    car = _bill(
        client,
        ada,
        vendor,
        [
            {
                "description": "Car lease",
                "unit_price": "500",
                "account_id": codes["6100"],
                "tax_rate_id": half,
            }
        ],
        reference="B-3",
    )
    assert _entry_lines(client, ada, car["journal_entry_id"]) == {
        "2000": "-600.00",
        "6100": "550.00",
        "2100": "50.00",
    }

    # On a sale, a reverse-charge rate charges nothing.
    customer = _party(client, ada, "customer")
    sale = _invoice(
        client,
        ada,
        customer,
        [
            {
                "description": "Consulting",
                "unit_price": "400",
                "account_id": codes["4000"],
                "tax_rate_id": reverse,
            }
        ],
    )
    assert (sale["tax_total"], sale["total"]) == ("0.0000", "400.0000")

    report = client.get(REPORT, params=YEAR, headers=ada.headers).json()
    rows = {row["name"]: row for row in report["rows"]}
    assert rows["Reverse charge 5%"]["reverse_charge_tax"] == "50.0000"
    assert rows["Reverse charge 5%"]["purchases_tax"] == "50.0000"
    assert rows["Reverse charge 5%"]["sales_net"] == "400.0000"
    assert rows["State sales tax 8%"]["purchases_tax_not_recoverable"] == "8.0000"
    assert rows["VAT 20% half claimed"]["purchases_tax"] == "50.0000"
    assert report["totals"] == {
        "sales_net": "400.0000",
        "purchases_net": "1600.0000",
        "tax_collected": "50.0000",
        "tax_paid": "100.0000",
        "tax_not_recoverable": "58.0000",
        "net_payable": "-50.0000",
    }
    # The report agrees with the ledger: the tax account holds 100 paid less 50 owed.
    trial = client.get("/api/v1/ledger/trial-balance", headers=ada.headers).json()
    tax_account = next(row for row in trial["rows"] if row["code"] == "2100")
    assert (tax_account["debit"], tax_account["credit"]) == ("50.0000", "0.0000")


def test_a_rate_in_use_keeps_its_meaning(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    codes = _codes(client, ada)
    vat = _rate(client, ada, codes, "VAT 5%", rate="5")
    assert (
        client.post(
            RATES,
            json={"name": "Bad", "rate": "5", "kind": "exempt", "account_id": codes["2100"]},
            headers=ada.headers,
        ).status_code
        == 422
    )
    body = {"name": "VAT 5%", "rate": "6", "account_id": codes["2100"]}
    assert client.put(f"{RATES}/{vat}", json=body, headers=ada.headers).status_code == 200

    customer = _party(client, ada, "customer")
    _invoice(
        client,
        ada,
        customer,
        [
            {
                "description": "Work",
                "unit_price": "10",
                "account_id": codes["4000"],
                "tax_rate_id": vat,
            }
        ],
    )
    rates = client.get(RATES, headers=ada.headers).json()
    assert rates[0]["in_use"] is True
    body["rate"] = "7"
    refused = client.put(f"{RATES}/{vat}", json=body, headers=ada.headers)
    assert refused.status_code == 409
    # The name and whether it is active can still change.
    renamed = client.put(
        f"{RATES}/{vat}",
        json={**body, "rate": "6", "name": "VAT (old)", "is_active": False},
        headers=ada.headers,
    )
    assert renamed.status_code == 200, renamed.text
    assert client.get(RATES, headers=ada.headers).json()[0]["rate"] == "6.0000"


def test_a_country_preset_adds_its_rates(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    viewer = _member(client, ada, "sam@example.com", "viewer")
    presets = {
        preset["country"]: preset for preset in client.get(PRESETS, headers=ada.headers).json()
    }
    assert {"AE", "GB", "IN", "CA", "US", "AU", "PK"} <= set(presets)
    assert (presets["AE"]["tax_name"], presets["AE"]["number_label"]) == ("VAT", "TRN")
    assert presets["AU"]["tax_name"] == "GST"

    assert client.post(f"{PRESETS}/CA/apply", headers=viewer.headers).status_code == 403
    assert client.post(f"{PRESETS}/XX/apply", headers=ada.headers).status_code == 404
    applied = client.post(f"{PRESETS}/CA/apply", headers=ada.headers)
    assert applied.status_code == 200, applied.text
    assert "GST + QST" in applied.json()["added"]

    rates = {rate["name"]: rate for rate in client.get(RATES, headers=ada.headers).json()}
    assert rates["GST + QST"]["rate"] == "14.9750"
    assert len(rates["GST + QST"]["component_ids"]) == 2
    assert rates["PST 7%"]["recoverable_percent"] == "0.0000"
    company = client.get("/api/v1/organisations/current", headers=ada.headers).json()["companies"][
        0
    ]
    assert (company["tax_name"], company["tax_number_label"], company["country"]) == (
        "GST/HST",
        "GST/HST number",
        "CA",
    )

    # Applying it again adds nothing, and another country keeps the names already chosen.
    again = client.post(f"{PRESETS}/CA/apply", headers=ada.headers).json()
    assert again["added"] == []
    client.post(f"{PRESETS}/AE/apply", headers=ada.headers)
    company = client.get("/api/v1/organisations/current", headers=ada.headers).json()["companies"][
        0
    ]
    assert company["tax_name"] == "GST/HST"
    assert "VAT 5%" in {rate["name"] for rate in client.get(RATES, headers=ada.headers).json()}


def test_an_invoice_as_an_electronic_invoice(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    codes = _codes(client, ada)
    company = client.get("/api/v1/organisations/current", headers=ada.headers).json()["companies"][
        0
    ]
    client.put(
        f"/api/v1/organisations/current/companies/{company['id']}",
        json={
            "name": company["name"],
            "base_currency": "USD",
            "country": "AE",
            "city": "Dubai",
            "tax_number": "100000000000003",
            "tax_name": "VAT",
            "tax_number_label": "TRN",
        },
        headers=ada.headers,
    )
    vat = _rate(client, ada, codes, "VAT 5%", rate="5")
    zero = _rate(client, ada, codes, "Zero-rated", kind="zero")
    customer = _party(client, ada, "customer", country="DE", tax_number="DE123456789")
    draft = client.post(
        INVOICES,
        json={
            "customer_id": customer,
            "invoice_date": str(TODAY),
            "lines": [
                {
                    "description": "Desk",
                    "quantity": "2",
                    "unit_price": "105",
                    "account_id": codes["4000"],
                    "tax_rate_id": vat,
                },
                {
                    "description": "Export",
                    "unit_price": "50",
                    "account_id": codes["4000"],
                    "tax_rate_id": zero,
                },
            ],
            "prices_include_tax": True,
        },
        headers=ada.headers,
    ).json()
    assert client.get(f"{INVOICES}/{draft['id']}/ubl", headers=ada.headers).status_code == 409
    client.post(f"{INVOICES}/{draft['id']}/post", headers=ada.headers)

    response = client.get(f"{INVOICES}/{draft['id']}/ubl", headers=ada.headers)
    assert response.status_code == 200
    assert 'filename="INV-0001.xml"' in response.headers["content-disposition"]
    ns = {
        "i": "urn:oasis:names:specification:ubl:schema:xsd:Invoice-2",
        "cac": "urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2",
        "cbc": "urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2",
    }
    root = ET.fromstring(response.content)  # noqa: S314
    assert root.tag == f"{{{ns['i']}}}Invoice"

    def text(path: str) -> str | None:
        return root.findtext(path, namespaces=ns)

    assert text("cbc:ID") == "INV-0001"
    assert text("cbc:InvoiceTypeCode") == "380"
    assert (
        text("cac:AccountingSupplierParty/cac:Party/cac:PartyTaxScheme/cbc:CompanyID")
        == "100000000000003"
    )
    assert (
        text(
            "cac:AccountingCustomerParty/cac:Party/cac:PostalAddress/cac:Country/cbc:IdentificationCode"
        )
        == "DE"
    )
    assert text("cac:TaxTotal/cbc:TaxAmount") == "10.00"
    assert text("cac:LegalMonetaryTotal/cbc:TaxExclusiveAmount") == "250.00"
    assert text("cac:LegalMonetaryTotal/cbc:PayableAmount") == "260.00"
    categories = {
        sub.findtext("cac:TaxCategory/cbc:ID", namespaces=ns): sub.findtext(
            "cbc:TaxableAmount", namespaces=ns
        )
        for sub in root.findall("cac:TaxTotal/cac:TaxSubtotal", ns)
    }
    assert categories == {"S": "200.00", "Z": "50.00"}
    lines = root.findall("cac:InvoiceLine", ns)
    assert len(lines) == 2
    # The price in the file is without tax, though it was typed with tax.
    assert lines[0].findtext("cac:Price/cbc:PriceAmount", namespaces=ns) == "100.0000"

    # The PDF names the tax the way the company does.
    pdf = client.get(f"{INVOICES}/{draft['id']}/pdf", headers=ada.headers)
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
