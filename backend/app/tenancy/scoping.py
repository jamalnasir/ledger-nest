"""Tenant isolation for the ORM.

MySQL has no row-level security, so isolation is enforced here:

* every SELECT, UPDATE and DELETE that touches a `TenantScoped` model is filtered to the
  active tenant, and fails if there is no active tenant or if the query has a shape the
  filter cannot reach;
* every flush checks that new, changed and deleted rows belong to the active tenant.

At the database level, tenant-scoped tables also carry UNIQUE (tenant_id, id) so that other
tables can reference them with a composite foreign key, which makes a cross-tenant reference
impossible. Use `tenant_table_args()` to get that constraint.
"""

from typing import Any

from sqlalchemy import CompoundSelect, ForeignKey, FromClause, UniqueConstraint, event
from sqlalchemy.orm import (
    Mapped,
    Mapper,
    ORMExecuteState,
    Session,
    mapped_column,
    with_loader_criteria,
)
from sqlalchemy.schema import SchemaItem
from sqlalchemy.sql import visitors

from app.core.db import BigId
from app.tenancy.context import TenantContextError, require_current_tenant_id

# Execution option for the rare platform-level query that must cross tenants
# (for example a maintenance job). Every use should be reviewed.
SKIP_TENANT_FILTER = "skip_tenant_filter"


class TenantScoped:
    """Mixin for every table that holds one tenant's business data."""

    # No separate index: UNIQUE (tenant_id, id) from tenant_table_args() already leads with it.
    tenant_id: Mapped[int] = mapped_column(BigId, ForeignKey("tenants.id", ondelete="RESTRICT"))


def tenant_table_args(*extra: SchemaItem, **options: Any) -> tuple[Any, ...]:
    """`__table_args__` for a tenant-scoped table: adds UNIQUE (tenant_id, id)."""
    args: tuple[Any, ...] = (UniqueConstraint("tenant_id", "id"), *extra)
    return (*args, options) if options else args


# Tables of all TenantScoped models, filled in as each model is mapped.
_scoped_tables: set[FromClause] = set()


@event.listens_for(TenantScoped, "instrument_class", propagate=True)
def _register_scoped_table(mapper: Mapper[Any], _cls: type) -> None:
    _scoped_tables.add(mapper.local_table)


def _references_scoped_table(statement: Any) -> bool:
    return any(element in _scoped_tables for element in visitors.iterate(statement))


@event.listens_for(Session, "do_orm_execute")
def _filter_by_tenant(state: ORMExecuteState) -> None:
    if not (state.is_select or state.is_update or state.is_delete):
        return
    if state.execution_options.get(SKIP_TENANT_FILTER, False):
        return
    if not _references_scoped_table(state.statement):
        return

    tenant_id = require_current_tenant_id()

    # The filter below only reaches statements that SQLAlchemy compiles as ORM queries on a
    # tenant-scoped entity. Shapes it cannot reach are refused instead of running unfiltered:
    # a UNION, or a SELECT whose column list names no tenant-scoped entity, such as
    # `select(func.count()).select_from(Account)`. Write `func.count(Account.id)` instead.
    reachable = not isinstance(state.statement, CompoundSelect) and any(
        issubclass(mapper.class_, TenantScoped) for mapper in state.all_mappers
    )
    if not reachable:
        raise TenantContextError(
            "This query reads tenant-scoped tables in a shape the tenant filter cannot reach. "
            "Select a column of the tenant-scoped entity (for example func.count(Model.id)), "
            "or filter by tenant_id yourself and pass the skip_tenant_filter execution option."
        )

    state.statement = state.statement.options(
        with_loader_criteria(
            TenantScoped,
            lambda cls: cls.tenant_id == tenant_id,
            include_aliases=True,
        )
    )


@event.listens_for(Session, "before_flush")
def _check_tenant_on_flush(session: Session, _flush_context: Any, _instances: Any) -> None:
    scoped = [
        obj
        for obj in (*session.new, *session.dirty, *session.deleted)
        if isinstance(obj, TenantScoped)
    ]
    if not scoped:
        return

    tenant_id = require_current_tenant_id()
    for obj in scoped:
        if obj.tenant_id is None:
            obj.tenant_id = tenant_id
        elif obj.tenant_id != tenant_id:
            raise TenantContextError(
                f"{type(obj).__name__} belongs to tenant {obj.tenant_id}, "
                f"but the active tenant is {tenant_id}."
            )
