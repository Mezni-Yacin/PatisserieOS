"""
URLs API v1 — agrégateur.

Chaque app expose ses propres URLs dans `<app>/urls.py` avec un router
local. Ce fichier ne fait que les inclure sous le préfixe approprié.
"""

from django.urls import include, path

from apps.api import authentication as auth_views


urlpatterns = [
    # Auth (transversal)
    path("auth/login/", auth_views.login_view, name="api-login"),
    path("auth/refresh/", auth_views.refresh_view, name="api-refresh"),
    path("auth/me/", auth_views.me_view, name="api-me"),

    # Catalogue
    path("catalog/", include("apps.categories.urls")),
    path("catalog/", include("apps.products.urls")),
    path("catalog/", include("apps.product_variants.urls")),
    path("catalog/", include("apps.customizations.urls")),
    path("catalog/", include("apps.ingredients.urls")),

    # CRM
    path("crm/", include("apps.accounts.urls")),
    path("crm/", include("apps.customers.urls")),
    path("crm/", include("apps.employees.urls")),

    # Ventes
    path("sales/", include("apps.carts.urls")),
    path("sales/", include("apps.orders.urls")),
    path("sales/", include("apps.order_items.urls")),
    path("sales/", include("apps.pos.urls")),
    path("sales/", include("apps.cash_register.urls")),

    # Reports (nouvelle section)
    path("reports/", include("apps.reports.urls")),

    # Audit (nouvelle section)
    path("audit/", include("apps.audit_logs.urls")),
    
    # Analytics 
    path("analytics/", include("apps.analytics.urls")),

    # Opérations
    path("ops/", include("apps.branches.urls")),
    path("ops/", include("apps.deliveries.urls")),
    path("ops/", include("apps.inventory.urls")),
    path("ops/", include("apps.production.urls")),
    path("ops/", include("apps.suppliers.urls")),
    path("ops/", include("apps.purchases.urls")),

    # Marketing
    path("marketing/", include("apps.promotions.urls")),
    path("marketing/", include("apps.coupons.urls")),
    path("marketing/", include("apps.loyalty.urls")),
    path("marketing/", include("apps.qr_codes.urls")),

    # Finance
    path("finance/", include("apps.payments.urls")),
    path("finance/", include("apps.refunds.urls")),
    path("finance/", include("apps.invoices.urls")),

    # Support
    path("support/", include("apps.support.urls")),
    path("support/", include("apps.reviews.urls")),
    path("support/", include("apps.notifications.urls")),

    # SaaS
    path("saas/", include("apps.tenants.urls")),
    path("saas/", include("apps.subscriptions.urls")),
    path("saas/", include("apps.permissions.urls")),  
    path("saas/", include("apps.stores.urls")),  
]