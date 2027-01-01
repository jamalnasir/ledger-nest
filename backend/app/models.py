"""Imports every model module so that `Base.metadata` is complete.

Alembic and the tests import this module. Add new model modules here.
"""

from app.auth import models as auth_models
from app.core.db import Base
from app.ledger import models as ledger_models
from app.tenancy import models as tenancy_models

__all__ = ["Base", "auth_models", "ledger_models", "tenancy_models"]
