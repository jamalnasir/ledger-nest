"""Applying a country's preset to a company."""

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ledger.common import Actor, audit
from app.ledger.models import Account, AccountType
from app.sales import settings
from app.sales.models import TaxRate
from app.sales.schemas import TaxRateIn
from app.tax.presets import PRESETS, Preset
from app.tax.schemas import PresetAppliedOut, PresetOut, PresetRateOut
from app.tenancy.companies import active_company


def to_preset_out(preset: Preset) -> PresetOut:
    return PresetOut(
        country=preset.country,
        country_name=preset.country_name,
        tax_name=preset.tax_name,
        number_label=preset.number_label,
        note=preset.note,
        rates=[
            PresetRateOut(
                name=rate.name,
                rate=rate.percent,
                kind=rate.kind,
                recoverable_percent=rate.recoverable,
                components=list(rate.components),
            )
            for rate in preset.rates
        ],
    )


def list_presets() -> list[PresetOut]:
    return [
        to_preset_out(preset)
        for preset in sorted(PRESETS.values(), key=lambda preset: preset.country_name)
    ]


def _tax_account(session: Session) -> Account:
    """The liability account tax is posted to: the one rates already use, the starter
    chart's, or a new one.
    """
    used = session.scalar(
        select(Account).join(TaxRate, TaxRate.account_id == Account.id).order_by(TaxRate.id)
    )
    if used is not None:
        return used
    starter = session.scalar(
        select(Account).where(Account.code == "2100", Account.type == AccountType.LIABILITY)
    )
    if starter is not None:
        return starter
    taken = set(session.scalars(select(Account.code)))
    code = next(str(number) for number in range(2100, 2200) if str(number) not in taken)
    account = Account(code=code, name="Tax payable", type=AccountType.LIABILITY)
    session.add(account)
    session.flush()
    return account


def apply_preset(session: Session, actor: Actor, country: str) -> PresetAppliedOut:
    """Adds the preset's rates that the company does not have yet, and takes over the
    names the country uses where the company has none of its own.
    """
    preset = PRESETS.get(country.upper())
    if preset is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "There is no preset for this country")
    account = _tax_account(session)
    existing = {rate.name: rate for rate in settings.list_tax_rates(session)}
    added, skipped = [], []
    # Single rates first, so that groups find their components.
    for rate in sorted(preset.rates, key=lambda rate: bool(rate.components)):
        if rate.name in existing:
            skipped.append(rate.name)
            continue
        created = settings.create_tax_rate(
            session,
            actor,
            TaxRateIn(
                name=rate.name,
                rate=rate.percent,
                kind=rate.kind,
                account_id=account.id,
                recoverable_percent=rate.recoverable,
                component_ids=[existing[name].id for name in rate.components],
            ),
        )
        existing[rate.name] = created
        added.append(rate.name)

    company = active_company(session)
    company.tax_name = company.tax_name or preset.tax_name
    company.tax_number_label = company.tax_number_label or preset.number_label
    company.country = company.country or preset.country
    session.flush()
    audit(
        session,
        actor,
        "tax_preset.applied",
        "company",
        company.id,
        {"country": preset.country, "added": added},
    )
    return PresetAppliedOut(added=added, skipped=skipped)
