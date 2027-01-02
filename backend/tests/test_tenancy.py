"""Tenant isolation: one tenant must never see or change another tenant's rows."""

import pytest
from sqlalchemy import Executable, Table, UniqueConstraint, delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, aliased

from app.ledger.models import Account, AccountType
from app.models import Base
from app.tenancy.context import TenantContextError, bind_tenant, tenant_context
from app.tenancy.models import Company, Tenant
from app.tenancy.scoping import SKIP_TENANT_FILTER, TenantScoped


@pytest.fixture
def tenants(session: Session) -> tuple[Tenant, Tenant]:
    first = Tenant(name="First Co", slug="first")
    second = Tenant(name="Second Co", slug="second")
    session.add_all([first, second])
    session.commit()

    for tenant in (first, second):
        with tenant_context(tenant.id):
            session.add(Company(name=tenant.name))
            session.commit()

    for tenant, code in ((first, "1000"), (second, "1000"), (second, "2000")):
        with tenant_context(tenant.id):
            session.add(Account(code=code, name=f"Account {code}", type=AccountType.ASSET))
            session.commit()
    return first, second


def test_select_returns_only_the_active_tenants_rows(
    session: Session, tenants: tuple[Tenant, Tenant]
) -> None:
    first, second = tenants
    with tenant_context(first.id):
        assert [a.tenant_id for a in session.scalars(select(Account))] == [first.id]
    with tenant_context(second.id):
        assert session.scalar(select(func.count(Account.id))) == 2


def test_a_tenant_bound_to_the_session_filters_its_queries(
    session: Session, tenants: tuple[Tenant, Tenant]
) -> None:
    """This is how requests work: the tenant is bound after the membership check."""
    _, second = tenants
    bind_tenant(session, second.id)
    assert {a.tenant_id for a in session.scalars(select(Account))} == {second.id}
    account = Account(code="4000", name="Sales", type=AccountType.INCOME)
    session.add(account)
    session.flush()
    assert account.tenant_id == second.id


def test_new_rows_get_the_active_tenant(session: Session, tenants: tuple[Tenant, Tenant]) -> None:
    first, _ = tenants
    with tenant_context(first.id):
        account = Account(code="3000", name="Equity", type=AccountType.EQUITY)
        session.add(account)
        session.commit()
    assert account.tenant_id == first.id


def test_select_without_a_tenant_fails(session: Session, tenants: tuple[Tenant, Tenant]) -> None:
    with pytest.raises(TenantContextError):
        session.scalars(select(Account)).all()


def test_subqueries_and_joins_are_filtered(
    session: Session, tenants: tuple[Tenant, Tenant]
) -> None:
    first, second = tenants
    other = aliased(Account)
    subquery = select(Account.id).subquery()
    statements = [
        select(Account.id).where(Account.id.in_(select(other.id))),
        select(Account.id).join(subquery, subquery.c.id == Account.id),
        select(Account.id).join(other, other.code == Account.code),
    ]
    with tenant_context(first.id):
        for statement in statements:
            assert len(session.scalars(statement).all()) == 1, str(statement)


def test_query_shapes_the_filter_cannot_reach_are_refused(
    session: Session, tenants: tuple[Tenant, Tenant]
) -> None:
    first, _ = tenants
    subquery = select(Account.id).subquery()
    statements: list[Executable] = [
        select(func.count()).select_from(Account),
        select(subquery.c.id),
        select(Account.id).union(select(Account.id)),
        select(Tenant.id).where(select(Account.id).exists()),
    ]
    with tenant_context(first.id):
        for statement in statements:
            with pytest.raises(TenantContextError):
                session.execute(statement)


def test_get_by_id_cannot_reach_another_tenant(
    session: Session, tenants: tuple[Tenant, Tenant]
) -> None:
    first, second = tenants
    with tenant_context(second.id):
        other_id = session.scalars(select(Account.id)).first()
    session.expunge_all()
    with tenant_context(first.id):
        assert session.get(Account, other_id) is None


def test_bulk_update_and_delete_stay_inside_the_tenant(
    session: Session, tenants: tuple[Tenant, Tenant]
) -> None:
    first, second = tenants
    with tenant_context(first.id):
        session.execute(update(Account).values(name="Renamed"))
        session.execute(delete(Account).where(Account.code == "1000"))
        session.commit()
    session.expunge_all()

    with tenant_context(second.id):
        names = sorted(a.name for a in session.scalars(select(Account)))
    assert names == ["Account 1000", "Account 2000"]


def test_writing_a_row_for_another_tenant_fails(
    session: Session, tenants: tuple[Tenant, Tenant]
) -> None:
    first, second = tenants
    with tenant_context(first.id), pytest.raises(TenantContextError):
        session.add(Account(tenant_id=second.id, code="9000", name="X", type=AccountType.ASSET))
        session.flush()
    session.rollback()


def test_database_rejects_a_cross_tenant_parent(
    session: Session, tenants: tuple[Tenant, Tenant]
) -> None:
    first, second = tenants
    with tenant_context(second.id):
        other_id = session.scalars(select(Account.id)).first()
    with tenant_context(first.id), pytest.raises(IntegrityError):
        session.add(Account(code="1100", name="Child", type=AccountType.ASSET, parent_id=other_id))
        session.flush()
    session.rollback()


def test_skip_option_allows_a_reviewed_cross_tenant_query(
    session: Session, tenants: tuple[Tenant, Tenant]
) -> None:
    total = session.scalar(
        select(func.count(Account.id)),
        execution_options={SKIP_TENANT_FILTER: True},
    )
    assert total == 3


def test_every_tenant_scoped_table_has_unique_tenant_id_and_id() -> None:
    """Guard: composite foreign keys need UNIQUE (tenant_id, id) on the target table."""
    for mapper in Base.registry.mappers:
        if not issubclass(mapper.class_, TenantScoped):
            continue
        table = mapper.local_table
        assert isinstance(table, Table)
        unique_sets = [
            {column.name for column in constraint.columns}
            for constraint in table.constraints
            if isinstance(constraint, UniqueConstraint)
        ]
        assert {"tenant_id", "id"} in unique_sets, f"{table.name}: use tenant_table_args()"
