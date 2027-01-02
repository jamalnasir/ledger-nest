from fastapi import APIRouter, FastAPI

from app.ai.router import router as ai_router
from app.approvals.router import router as approvals_router
from app.assets.router import router as assets_router
from app.auth.router import router as auth_router
from app.automation.router import router as automation_router
from app.banking.router import router as banking_router
from app.budgets.router import router as budgets_router
from app.core import health, observability
from app.core.config import get_settings
from app.currency.router import router as currency_router
from app.insights.router import router as insights_router
from app.inventory.router import router as inventory_router
from app.items.router import router as items_router
from app.ledger.router import router as ledger_router
from app.loans.router import router as loans_router
from app.payroll.router import router as payroll_router
from app.platform.router import router as platform_router
from app.portal.router import router as portal_router
from app.projects.router import router as projects_router
from app.purchases.expense_router import router as expenses_router
from app.purchases.order_router import router as purchase_orders_router
from app.purchases.router import router as purchases_router
from app.reports.router import router as reports_router
from app.sales.quotation_router import router as quotations_router
from app.sales.router import router as sales_router
from app.tax.router import router as tax_router
from app.tenancy import scoping as _tenant_scoping  # noqa: F401
from app.tenancy.router import router as organisations_router

# Importing `scoping` above registers the tenant-isolation session events.


def create_app() -> FastAPI:
    settings = get_settings()
    application = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        docs_url="/api/docs",
        openapi_url="/api/openapi.json",
    )

    # Health checks keep an unversioned address, which the container health check calls.
    application.include_router(health.router, prefix="/api")
    application.include_router(observability.router, prefix="/api")
    application.add_middleware(observability.ObservabilityMiddleware)

    api = APIRouter(prefix="/api/v1")
    api.include_router(health.router)
    api.include_router(auth_router)
    api.include_router(organisations_router)
    api.include_router(ledger_router)
    api.include_router(sales_router)
    api.include_router(purchases_router)
    api.include_router(purchase_orders_router)
    api.include_router(banking_router)
    api.include_router(reports_router)
    api.include_router(tax_router)
    api.include_router(ai_router)
    api.include_router(platform_router)
    api.include_router(items_router)
    api.include_router(inventory_router)
    api.include_router(assets_router)
    api.include_router(currency_router)
    api.include_router(budgets_router)
    api.include_router(loans_router)
    api.include_router(projects_router)
    api.include_router(payroll_router)
    api.include_router(approvals_router)
    api.include_router(automation_router)
    api.include_router(portal_router)
    api.include_router(insights_router)
    api.include_router(quotations_router)
    api.include_router(expenses_router)
    application.include_router(api)
    return application


app = create_app()
