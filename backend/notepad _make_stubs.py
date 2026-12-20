"""Script temporaire — crée les stubs urls.py pour toutes les apps."""
from pathlib import Path

APPS = [
    "categories", "products", "product_variants", "customizations",
    "customers", "employees",
    "carts", "orders", "pos", "cash_register",
    "branches", "deliveries", "inventory", "production",
    "promotions", "coupons", "loyalty", "qr_codes",
    "payments", "refunds", "invoices",
    "support", "reviews", "notifications",
    "tenants", "subscriptions",
]

CONTENT = 'urlpatterns = []\n'

for app in APPS:
    path = Path(f"apps/{app}/urls.py")
    if path.exists():
        print(f"SKIP  {path}")
    else:
        path.write_text(CONTENT, encoding="utf-8")
        print(f"OK    {path}")

print("\nDone.")


