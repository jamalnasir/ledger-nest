"""Starting points for a country's taxes: what the tax is called there, what its
registration number is called, and the usual rates.

This is data, not rules: applying a preset only adds rates to a company, which can then be
changed freely. Rates change, and many countries have more rates than are listed, so a
preset is somewhere to start from and must be checked against the tax office's own
figures before it is relied on.
"""

from dataclasses import dataclass, field
from decimal import Decimal

from app.sales.models import TaxKind

S, Z, E, O, RC = (  # noqa: E741
    TaxKind.STANDARD,
    TaxKind.ZERO,
    TaxKind.EXEMPT,
    TaxKind.OUT_OF_SCOPE,
    TaxKind.REVERSE_CHARGE,
)


@dataclass(frozen=True)
class PresetRate:
    name: str
    rate: str = "0"
    kind: TaxKind = S
    # The share of tax on purchases that can be claimed back.
    recoverable: str = "100"
    # Names of other rates in the same preset that this one is made of.
    components: tuple[str, ...] = ()

    @property
    def percent(self) -> Decimal:
        return Decimal(self.rate)


@dataclass(frozen=True)
class Preset:
    country: str
    country_name: str
    tax_name: str
    number_label: str
    rates: tuple[PresetRate, ...] = field(default_factory=tuple)
    note: str = ""


def _vat(standard: str, *reduced: str, reverse: bool = True) -> tuple[PresetRate, ...]:
    rates = [PresetRate(f"VAT {standard}%", standard)]
    rates += [PresetRate(f"VAT {rate}%", rate) for rate in reduced]
    rates += [PresetRate("Zero-rated", kind=Z), PresetRate("Exempt", kind=E)]
    if reverse:
        rates.append(PresetRate(f"Reverse charge {standard}%", standard, RC))
    return tuple(rates)


_GST_ZERO = (PresetRate("Zero-rated", kind=Z), PresetRate("Exempt", kind=E))

PRESETS: dict[str, Preset] = {
    preset.country: preset
    for preset in (
        Preset(
            "AE",
            "United Arab Emirates",
            "VAT",
            "TRN",
            (*_vat("5"), PresetRate("Out of scope", kind=O)),
        ),
        Preset("SA", "Saudi Arabia", "VAT", "VAT number", _vat("15")),
        Preset("GB", "United Kingdom", "VAT", "VAT number", _vat("20", "5")),
        Preset("IE", "Ireland", "VAT", "VAT number", _vat("23", "13.5", "9")),
        Preset("DE", "Germany", "VAT", "VAT ID (USt-IdNr.)", _vat("19", "7")),
        Preset("FR", "France", "VAT", "VAT number (TVA)", _vat("20", "10", "5.5")),
        Preset("NL", "Netherlands", "VAT", "VAT number (btw)", _vat("21", "9")),
        Preset("ES", "Spain", "VAT", "VAT number (NIF)", _vat("21", "10", "4")),
        Preset("IT", "Italy", "VAT", "VAT number (Partita IVA)", _vat("22", "10", "5", "4")),
        Preset("ZA", "South Africa", "VAT", "VAT number", _vat("15", reverse=False)),
        Preset(
            "AU",
            "Australia",
            "GST",
            "ABN",
            (
                PresetRate("GST 10%", "10"),
                PresetRate("GST-free", kind=Z),
                PresetRate("Input-taxed", kind=E),
            ),
        ),
        Preset("NZ", "New Zealand", "GST", "GST number", (PresetRate("GST 15%", "15"), *_GST_ZERO)),
        Preset(
            "SG",
            "Singapore",
            "GST",
            "GST registration number",
            (PresetRate("GST 9%", "9"), *_GST_ZERO),
        ),
        Preset(
            "IN",
            "India",
            "GST",
            "GSTIN",
            (
                PresetRate("CGST 9%", "9"),
                PresetRate("SGST 9%", "9"),
                PresetRate("GST 18% (CGST + SGST)", components=("CGST 9%", "SGST 9%")),
                PresetRate("IGST 18%", "18"),
                PresetRate("CGST 2.5%", "2.5"),
                PresetRate("SGST 2.5%", "2.5"),
                PresetRate("GST 5% (CGST + SGST)", components=("CGST 2.5%", "SGST 2.5%")),
                PresetRate("IGST 5%", "5"),
                PresetRate("Nil-rated", kind=Z),
                PresetRate("Exempt", kind=E),
            ),
            "Sales inside a state carry CGST and SGST together; sales to another state carry IGST.",
        ),
        Preset(
            "CA",
            "Canada",
            "GST/HST",
            "GST/HST number",
            (
                PresetRate("GST 5%", "5"),
                PresetRate("HST 13%", "13"),
                PresetRate("HST 15%", "15"),
                PresetRate("QST 9.975%", "9.975"),
                PresetRate("GST + QST", components=("GST 5%", "QST 9.975%")),
                PresetRate("PST 7%", "7", recoverable="0"),
                PresetRate("GST + PST 7%", components=("GST 5%", "PST 7%")),
                *_GST_ZERO,
            ),
            "Provincial sales tax (PST) paid on purchases is a cost and is not claimed back.",
        ),
        Preset(
            "PK",
            "Pakistan",
            "Sales tax",
            "STRN",
            (
                PresetRate("Sales tax 18%", "18"),
                PresetRate("Zero-rated", kind=Z),
                PresetRate("Exempt", kind=E),
            ),
        ),
        Preset(
            "US",
            "United States",
            "Sales tax",
            "EIN",
            (PresetRate("Exempt", kind=E),),
            "Sales tax is set by each state and locality, so add the rates for the places you "
            "sell in. Build a combined rate as a group of its state, county and city parts. "
            "Sales tax paid on purchases is a cost: set the recoverable share of those rates to 0.",
        ),
    )
}
