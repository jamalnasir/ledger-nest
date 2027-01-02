from datetime import date

from pydantic import BaseModel

from app.ledger.schemas import MoneyOut
from app.sales.models import TaxKind


class PresetRateOut(BaseModel):
    name: str
    rate: MoneyOut
    kind: TaxKind
    recoverable_percent: MoneyOut
    components: list[str]


class PresetOut(BaseModel):
    country: str
    country_name: str
    # What the tax is called there: VAT, GST, sales tax.
    tax_name: str
    # What a business's tax registration number is called there.
    number_label: str
    note: str
    rates: list[PresetRateOut]


class PresetAppliedOut(BaseModel):
    # Names of the rates that were added. Rates the company already had are left alone.
    added: list[str]
    skipped: list[str]


class TaxReportRowOut(BaseModel):
    # None: lines with no tax rate.
    tax_rate_id: int | None
    name: str
    kind: TaxKind | None
    rate: MoneyOut
    # Sales without tax, and the tax charged on them. Credit notes count as negative.
    sales_net: MoneyOut
    sales_tax: MoneyOut
    # Purchases without tax, and the tax on them that can be claimed back.
    purchases_net: MoneyOut
    purchases_tax: MoneyOut
    # Tax on purchases that cannot be claimed; it was added to the cost.
    purchases_tax_not_recoverable: MoneyOut
    # Tax the company owes on purchases under the reverse charge.
    reverse_charge_tax: MoneyOut


class TaxReportTotalsOut(BaseModel):
    sales_net: MoneyOut
    purchases_net: MoneyOut
    # Tax on sales, plus tax owed under the reverse charge.
    tax_collected: MoneyOut
    # Tax on purchases that can be claimed back.
    tax_paid: MoneyOut
    tax_not_recoverable: MoneyOut
    # Collected less paid: owed to the tax office, or due back when negative.
    net_payable: MoneyOut


class TaxReportOut(BaseModel):
    date_from: date
    date_to: date
    tax_name: str
    rows: list[TaxReportRowOut]
    totals: TaxReportTotalsOut
