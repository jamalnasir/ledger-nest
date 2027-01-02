"""Imports every model module so that `Base.metadata` is complete.

Alembic and the tests import this module. Add new model modules here.
"""

from app.ai import models as ai_models
from app.approvals import models as approvals_models
from app.assets import models as assets_models
from app.audit import models as audit_models
from app.auth import models as auth_models
from app.automation import models as automation_models
from app.banking import models as banking_models
from app.budgets import models as budgets_models
from app.core.db import Base
from app.currency import models as currency_models
from app.insights import models as insights_models
from app.inventory import models as inventory_models
from app.items import models as items_models
from app.ledger import models as ledger_models
from app.loans import models as loans_models
from app.payroll import models as payroll_models
from app.platform import models as platform_models
from app.portal import models as portal_models
from app.projects import models as projects_models
from app.purchases import models as purchases_models
from app.sales import models as sales_models
from app.tenancy import models as tenancy_models

__all__ = [
    "Base",
    "ai_models",
    "approvals_models",
    "assets_models",
    "audit_models",
    "automation_models",
    "auth_models",
    "banking_models",
    "budgets_models",
    "loans_models",
    "payroll_models",
    "projects_models",
    "currency_models",
    "insights_models",
    "inventory_models",
    "items_models",
    "ledger_models",
    "platform_models",
    "portal_models",
    "purchases_models",
    "sales_models",
    "tenancy_models",
]
