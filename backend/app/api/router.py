from fastapi import APIRouter, Depends

from app.api import (
    ai,
    approvals,
    attachments,
    auth,
    chat,
    communications,
    dashboard,
    deliveries,
    files,
    intelligence,
    internal,
    notifications,
    organizations,
    purchase_orders,
    quotes,
    recommendations,
    requisitions,
    rfqs,
    search,
    supplier_portal,
    suppliers,
)
from app.api.deps import get_org_context

api_router = APIRouter()

# Signing in, creating a company and joining one happen before the caller
# has a company, so these routers resolve it themselves where needed.
api_router.include_router(auth.router)
api_router.include_router(organizations.router)
# A supplier's quote page: the link's token names the company.
api_router.include_router(supplier_portal.router)
# Scheduled jobs (reminders), protected by CRON_SECRET.
api_router.include_router(internal.router)
# Locally stored files (development); the signed token is the credential.
api_router.include_router(files.router)

# Everything else acts on one company's data. Resolving the company here,
# at include time, makes it the first dependency on every route below, so
# the database session is scoped to that company before any query runs.
COMPANY_SCOPED = [Depends(get_org_context)]

for business_router in (
    dashboard.router,
    requisitions.router,
    communications.router,
    recommendations.router,
    approvals.router,
    suppliers.router,
    rfqs.router,
    quotes.router,
    attachments.router,
    purchase_orders.router,
    deliveries.router,
    intelligence.router,
    notifications.router,
    ai.router,
    search.router,
    chat.router,
):
    api_router.include_router(business_router, dependencies=COMPANY_SCOPED)
