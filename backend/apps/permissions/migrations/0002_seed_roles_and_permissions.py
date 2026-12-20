"""
Seed initial des rôles système et des permissions atomiques.

Idempotent : si les rôles système existent déjà, la migration ne fait rien.

⚠️ Les rôles système ont `tenant=None` et `is_system=True`. Ils sont partagés
par tous les tenants et ne doivent jamais être modifiés/supprimés par un
tenant. Les tenants peuvent créer leurs propres rôles personnalisés
(`tenant=X`, `is_system=False`).
"""

from django.db import migrations


# ---------------------------------------------------------------------------
# Catalogue exhaustif des permissions atomiques par module
# Format : (action, libellé_fr, libellé_en)
# ---------------------------------------------------------------------------
PERMISSIONS_BY_MODULE = {
    "accounts": [
        ("view", "Voir les utilisateurs", "View users"),
        ("create", "Créer un utilisateur", "Create user"),
        ("update", "Modifier un utilisateur", "Update user"),
        ("delete", "Supprimer un utilisateur", "Delete user"),
        ("change_password", "Changer le mot de passe", "Change password"),
    ],
    "tenants": [
        ("view", "Voir les tenants", "View tenants"),
        ("create", "Créer un tenant", "Create tenant"),
        ("update", "Modifier un tenant", "Update tenant"),
        ("suspend", "Suspendre un tenant", "Suspend tenant"),
        ("reactivate", "Réactiver un tenant", "Reactivate tenant"),
    ],
    "branches": [
        ("view", "Voir les succursales", "View branches"),
        ("create", "Créer une succursale", "Create branch"),
        ("update", "Modifier une succursale", "Update branch"),
        ("delete", "Supprimer une succursale", "Delete branch"),
    ],
    "stores": [
        ("view", "Voir la boutique", "View store"),
        ("update", "Modifier la boutique", "Update store"),
        ("publish", "Publier la boutique", "Publish store"),
    ],
    "categories": [
        ("view", "Voir les catégories", "View categories"),
        ("create", "Créer une catégorie", "Create category"),
        ("update", "Modifier une catégorie", "Update category"),
        ("delete", "Supprimer une catégorie", "Delete category"),
    ],
    "products": [
        ("view", "Voir les produits", "View products"),
        ("create", "Créer un produit", "Create product"),
        ("update", "Modifier un produit", "Update product"),
        ("delete", "Supprimer un produit", "Delete product"),
        ("publish", "Publier un produit", "Publish product"),
    ],
    "variants": [
        ("view", "Voir les variantes", "View variants"),
        ("create", "Créer une variante", "Create variant"),
        ("update", "Modifier une variante", "Update variant"),
        ("delete", "Supprimer une variante", "Delete variant"),
    ],
    "ingredients": [
        ("view", "Voir les ingrédients", "View ingredients"),
        ("create", "Créer un ingrédient", "Create ingredient"),
        ("update", "Modifier un ingrédient", "Update ingredient"),
        ("delete", "Supprimer un ingrédient", "Delete ingredient"),
    ],
    "customizations": [
        ("view", "Voir les personnalisations", "View customizations"),
        ("create", "Créer une personnalisation", "Create customization"),
        ("update", "Modifier une personnalisation", "Update customization"),
        ("delete", "Supprimer une personnalisation", "Delete customization"),
    ],
    "inventory": [
        ("view", "Voir le stock", "View inventory"),
        ("adjust", "Ajuster le stock", "Adjust inventory"),
        ("transfer", "Transférer du stock", "Transfer stock"),
        ("waste", "Déclarer une perte", "Declare waste"),
        ("recipe_view", "Voir les recettes", "View recipes"),
        ("recipe_update", "Modifier les recettes", "Update recipes"),
    ],
    "suppliers": [
        ("view", "Voir les fournisseurs", "View suppliers"),
        ("create", "Créer un fournisseur", "Create supplier"),
        ("update", "Modifier un fournisseur", "Update supplier"),
        ("delete", "Supprimer un fournisseur", "Delete supplier"),
    ],
    "purchases": [
        ("view", "Voir les achats", "View purchases"),
        ("create", "Créer un bon d'achat", "Create purchase order"),
        ("receive", "Réceptionner un achat", "Receive purchase"),
        ("cancel", "Annuler un achat", "Cancel purchase"),
    ],
    "customers": [
        ("view", "Voir les clients", "View customers"),
        ("create", "Créer un client", "Create customer"),
        ("update", "Modifier un client", "Update customer"),
        ("delete", "Supprimer un client", "Delete customer"),
    ],
    "employees": [
        ("view", "Voir les employés", "View employees"),
        ("create", "Créer un employé", "Create employee"),
        ("update", "Modifier un employé", "Update employee"),
        ("delete", "Supprimer un employé", "Delete employee"),
    ],
    "carts": [
        ("view", "Voir les paniers", "View carts"),
        ("update", "Modifier un panier", "Update cart"),
        ("delete", "Supprimer un panier", "Delete cart"),
    ],
    "orders": [
        ("view", "Voir les commandes", "View orders"),
        ("create", "Créer une commande", "Create order"),
        ("update", "Modifier une commande", "Update order"),
        ("confirm", "Confirmer une commande", "Confirm order"),
        ("cancel", "Annuler une commande", "Cancel order"),
        ("refund", "Rembourser une commande", "Refund order"),
    ],
    "pos": [
        ("sell", "Encaisser une vente", "Process POS sale"),
        ("void", "Annuler une vente POS", "Void POS sale"),
        ("refund", "Rembourser une vente POS", "Refund POS sale"),
        ("view", "Voir les ventes POS", "View POS sales"),
    ],
    "cash": [
        ("open", "Ouvrir une session de caisse", "Open cash session"),
        ("close", "Clôturer une session de caisse", "Close cash session"),
        ("view", "Voir les sessions de caisse", "View cash sessions"),
    ],
    "payments": [
        ("view", "Voir les paiements", "View payments"),
        ("create", "Enregistrer un paiement", "Create payment"),
        ("refund", "Rembourser un paiement", "Refund payment"),
    ],
    "refunds": [
        ("view", "Voir les remboursements", "View refunds"),
        ("approve", "Approuver un remboursement", "Approve refund"),
        ("process", "Traiter un remboursement", "Process refund"),
    ],
    "deliveries": [
        ("view", "Voir les livraisons", "View deliveries"),
        ("assign", "Assigner une livraison", "Assign delivery"),
        ("update_status", "Mettre à jour le statut de livraison", "Update delivery status"),
    ],
    "promotions": [
        ("view", "Voir les promotions", "View promotions"),
        ("create", "Créer une promotion", "Create promotion"),
        ("update", "Modifier une promotion", "Update promotion"),
        ("delete", "Supprimer une promotion", "Delete promotion"),
    ],
    "coupons": [
        ("view", "Voir les coupons", "View coupons"),
        ("create", "Créer un coupon", "Create coupon"),
        ("update", "Modifier un coupon", "Update coupon"),
        ("delete", "Supprimer un coupon", "Delete coupon"),
    ],
    "loyalty": [
        ("view", "Voir le programme de fidélité", "View loyalty program"),
        ("update", "Modifier le programme de fidélité", "Update loyalty program"),
        ("adjust", "Ajuster les points d'un client", "Adjust customer points"),
    ],
    "reviews": [
        ("view", "Voir les avis", "View reviews"),
        ("moderate", "Modérer les avis", "Moderate reviews"),
        ("reply", "Répondre aux avis", "Reply to reviews"),
    ],
    "notifications": [
        ("view", "Voir les notifications", "View notifications"),
        ("send", "Envoyer des notifications", "Send notifications"),
    ],
    "production": [
        ("view", "Voir les tâches de production", "View production tasks"),
        ("create", "Créer une tâche de production", "Create production task"),
        ("assign", "Assigner une tâche", "Assign production task"),
        ("update_status", "Mettre à jour une tâche", "Update production status"),
        ("manage_statuses", "Gérer les statuts de production", "Manage production statuses"),
    ],
    "analytics": [
        ("view", "Voir les analyses", "View analytics"),
        ("export", "Exporter les analyses", "Export analytics"),
    ],
    "reports": [
        ("view", "Voir les rapports", "View reports"),
        ("export", "Exporter un rapport", "Export report"),
    ],
    "invoices": [
        ("view", "Voir les factures", "View invoices"),
        ("issue", "Émettre une facture", "Issue invoice"),
        ("cancel", "Annuler une facture", "Cancel invoice"),
    ],
    "subscriptions": [
        ("view", "Voir les abonnements", "View subscriptions"),
        ("manage", "Gérer les abonnements", "Manage subscriptions"),
    ],
    "support": [
        ("view", "Voir les tickets", "View support tickets"),
        ("create", "Créer un ticket", "Create support ticket"),
        ("assign", "Assigner un ticket", "Assign support ticket"),
        ("reply", "Répondre à un ticket", "Reply to ticket"),
        ("close", "Fermer un ticket", "Close ticket"),
    ],
    "audit": [
        ("view", "Voir le journal d'audit", "View audit log"),
    ],
    "qr": [
        ("view", "Voir les QR codes", "View QR codes"),
        ("create", "Créer un QR code", "Create QR code"),
        ("update", "Modifier un QR code", "Update QR code"),
        ("delete", "Supprimer un QR code", "Delete QR code"),
    ],
}


# ---------------------------------------------------------------------------
# Définition des 9 rôles système
# `"*"` = toutes les permissions
# ---------------------------------------------------------------------------
SYSTEM_ROLES = [
    # 1. Super Admin SaaS — accès TOTAL à la plateforme
    {
        "code": "SUPER_ADMIN",
        "scope": "platform",
        "name": {
            "fr": "Super Admin",
            "en": "Super Admin",
            "ar": "مدير النظام",
        },
        "description": {
            "fr": "Administrateur global de la plateforme PatisserieOS.",
            "en": "Global administrator of the PatisserieOS platform.",
        },
        "permissions": ["*"],
    },

    # 2. Business Owner — propriétaire de la pâtisserie
    # Accès total à SON tenant (sauf gestion SaaS)
    {
        "code": "BUSINESS_OWNER",
        "scope": "tenant",
        "name": {
            "fr": "Propriétaire",
            "en": "Business Owner",
            "ar": "صاحب النشاط",
        },
        "description": {
            "fr": "Propriétaire de la pâtisserie. Accès complet à son tenant.",
            "en": "Pâtisserie owner. Full access to their tenant.",
        },
        "permissions": [
            # Tout dans son tenant
            "accounts.view", "accounts.create", "accounts.update", "accounts.delete",
            "branches.view", "branches.create", "branches.update", "branches.delete",
            "stores.view", "stores.update", "stores.publish",
            "categories.view", "categories.create", "categories.update", "categories.delete",
            "products.view", "products.create", "products.update", "products.delete", "products.publish",
            "variants.view", "variants.create", "variants.update", "variants.delete",
            "ingredients.view", "ingredients.create", "ingredients.update", "ingredients.delete",
            "customizations.view", "customizations.create", "customizations.update", "customizations.delete",
            "inventory.view", "inventory.adjust", "inventory.transfer", "inventory.waste",
            "inventory.recipe_view", "inventory.recipe_update",
            "suppliers.view", "suppliers.create", "suppliers.update", "suppliers.delete",
            "purchases.view", "purchases.create", "purchases.receive", "purchases.cancel",
            "customers.view", "customers.create", "customers.update", "customers.delete",
            "employees.view", "employees.create", "employees.update", "employees.delete",
            "carts.view", "carts.update", "carts.delete",
            "orders.view", "orders.create", "orders.update", "orders.confirm", "orders.cancel", "orders.refund",
            "pos.view", "pos.sell", "pos.void", "pos.refund",
            "cash.open", "cash.close", "cash.view",
            "payments.view", "payments.create", "payments.refund",
            "refunds.view", "refunds.approve", "refunds.process",
            "deliveries.view", "deliveries.assign", "deliveries.update_status",
            "promotions.view", "promotions.create", "promotions.update", "promotions.delete",
            "coupons.view", "coupons.create", "coupons.update", "coupons.delete",
            "loyalty.view", "loyalty.update", "loyalty.adjust",
            "reviews.view", "reviews.moderate", "reviews.reply",
            "notifications.view", "notifications.send",
            "production.view", "production.create", "production.assign", "production.update_status", "production.manage_statuses",
            "analytics.view", "analytics.export",
            "reports.view", "reports.export",
            "invoices.view", "invoices.issue", "invoices.cancel",
            "subscriptions.view",
            "subscriptions.manage", 
            "support.view", "support.create",
            "audit.view",
            "qr.view", "qr.create", "qr.update", "qr.delete",
        ],
    },

    # 3. Admin — administrateur délégué du tenant
    # Presque tout, sauf suppression critique
    {
        "code": "ADMIN",
        "scope": "tenant",
        "name": {
            "fr": "Administrateur",
            "en": "Admin",
            "ar": "مدير",
        },
        "description": {
            "fr": "Administrateur du tenant. Gère les opérations quotidiennes.",
            "en": "Tenant administrator. Manages daily operations.",
        },
        "permissions": [
            "accounts.view", "accounts.create", "accounts.update",
            "branches.view", "branches.create", "branches.update",
            "stores.view", "stores.update", "stores.publish",
            "categories.view", "categories.create", "categories.update",
            "products.view", "products.create", "products.update", "products.publish",
            "variants.view", "variants.create", "variants.update",
            "ingredients.view", "ingredients.create", "ingredients.update",
            "customizations.view", "customizations.create", "customizations.update",
            "inventory.view", "inventory.adjust", "inventory.transfer", "inventory.waste",
            "inventory.recipe_view", "inventory.recipe_update",
            "suppliers.view", "suppliers.create", "suppliers.update",
            "purchases.view", "purchases.create", "purchases.receive",
            "customers.view", "customers.create", "customers.update",
            "employees.view", "employees.create", "employees.update",
            "orders.view", "orders.create", "orders.update", "orders.confirm", "orders.cancel",
            "pos.view", "pos.sell", "pos.void",
            "cash.open", "cash.close", "cash.view",
            "payments.view", "payments.create",
            "refunds.view", "refunds.approve", "refunds.process",
            "deliveries.view", "deliveries.assign", "deliveries.update_status",
            "promotions.view", "promotions.create", "promotions.update",
            "coupons.view", "coupons.create", "coupons.update",
            "loyalty.view", "loyalty.update",
            "reviews.view", "reviews.moderate", "reviews.reply",
            "notifications.view", "notifications.send",
            "production.view", "production.create", "production.assign", "production.update_status",
            "analytics.view", "analytics.export",
            "reports.view", "reports.export",
            "invoices.view", "invoices.issue",
            "subscriptions.view",
            "subscriptions.manage", 
            "support.view", "support.create",
            "audit.view",
            "qr.view", "qr.create", "qr.update", "qr.delete",
        ],
    },

    # 4. Store Manager — gérant d'une succursale
    {
        "code": "STORE_MANAGER",
        "scope": "branch",
        "name": {
            "fr": "Gérant de succursale",
            "en": "Store Manager",
            "ar": "مدير الفرع",
        },
        "description": {
            "fr": "Gère les opérations d'une succursale spécifique.",
            "en": "Manages a specific branch's operations.",
        },
        "permissions": [
            "branches.view", "branches.update",
            "products.view", "products.update",
            "variants.view",
            "inventory.view", "inventory.adjust", "inventory.waste",
            "customers.view", "customers.create", "customers.update",
            "employees.view", "employees.create", "employees.update",
            "carts.view", "carts.update",
            "orders.view", "orders.create", "orders.update", "orders.confirm", "orders.cancel",
            "pos.view", "pos.sell", "pos.void",
            "cash.open", "cash.close", "cash.view",
            "payments.view", "payments.create",
            "refunds.view",
            "deliveries.view", "deliveries.assign", "deliveries.update_status",
            "reviews.view", "reviews.reply",
            "notifications.view",
            "production.view", "production.create", "production.assign", "production.update_status",
            "analytics.view",
            "reports.view", "reports.export",
            "invoices.view", "invoices.issue",
            "qr.view", "qr.create", "qr.update",
        ],
    },

    # 5. Cashier — caissier POS
    {
        "code": "CASHIER",
        "scope": "branch",
        "name": {
            "fr": "Caissier",
            "en": "Cashier",
            "ar": "أمين الصندوق",
        },
        "description": {
            "fr": "Encaisse les ventes au comptoir et gère sa session de caisse.",
            "en": "Handles counter sales and cash session.",
        },
        "permissions": [
            "products.view",
            "variants.view",
            "customers.view", "customers.create", "customers.update",
            "orders.view", "orders.create", "orders.confirm",
            "pos.view", "pos.sell",
            "cash.open", "cash.close", "cash.view",
            "payments.view", "payments.create",
            "invoices.view", "invoices.issue",
            "coupons.view",
            "loyalty.view",
            "qr.view",
        ],
    },

    # 6. Pastry Chef — chef pâtissier (KDS)
    {
        "code": "PASTRY_CHEF",
        "scope": "branch",
        "name": {
            "fr": "Chef pâtissier",
            "en": "Pastry Chef",
            "ar": "رئيس الطهاة",
        },
        "description": {
            "fr": "Gère la production en laboratoire et les tâches KDS.",
            "en": "Manages kitchen production and KDS tasks.",
        },
        "permissions": [
            "products.view",
            "variants.view",
            "ingredients.view",
            "inventory.view", "inventory.recipe_view",
            "orders.view",
            "production.view", "production.create", "production.update_status",
        ],
    },

    # 7. Inventory Manager — gestionnaire de stock
    {
        "code": "INVENTORY_MANAGER",
        "scope": "tenant",
        "name": {
            "fr": "Gestionnaire de stock",
            "en": "Inventory Manager",
            "ar": "مسؤول المخزون",
        },
        "description": {
            "fr": "Gère les stocks, recettes, fournisseurs et achats.",
            "en": "Manages inventory, recipes, suppliers and purchases.",
        },
        "permissions": [
            "products.view",
            "variants.view",
            "ingredients.view", "ingredients.create", "ingredients.update",
            "inventory.view", "inventory.adjust", "inventory.transfer", "inventory.waste",
            "inventory.recipe_view", "inventory.recipe_update",
            "suppliers.view", "suppliers.create", "suppliers.update",
            "purchases.view", "purchases.create", "purchases.receive", "purchases.cancel",
            "production.view",
            "analytics.view",
            "reports.view", "reports.export",
        ],
    },

    # 8. Delivery Personnel — livreur
    {
        "code": "DELIVERY_PERSONNEL",
        "scope": "branch",
        "name": {
            "fr": "Livreur",
            "en": "Delivery Personnel",
            "ar": "عامل التوصيل",
        },
        "description": {
            "fr": "Effectue les livraisons assignées et encaisse le COD.",
            "en": "Performs assigned deliveries and collects COD.",
        },
        "permissions": [
            "orders.view",
            "deliveries.view", "deliveries.update_status",
            "payments.view", "payments.create",
        ],
    },

    # 9. Customer — client final (B2C)
    {
        "code": "CUSTOMER",
        "scope": "tenant",
        "name": {
            "fr": "Client",
            "en": "Customer",
            "ar": "عميل",
        },
        "description": {
            "fr": "Client final. Peut commander, suivre ses commandes, laisser des avis.",
            "en": "End customer. Can order, track orders, leave reviews.",
        },
        "permissions": [
            "products.view",
            "variants.view",
            "carts.view", "carts.update", "carts.delete",
            "orders.view", "orders.create", "orders.cancel",
            "payments.create",
            "reviews.view", "reviews.reply",
            "loyalty.view",
            "qr.view",
            "support.view", "support.create",
        ],
    },
]


# ---------------------------------------------------------------------------
# Fonctions de seed / unseed
# ---------------------------------------------------------------------------
def seed_roles_and_permissions(apps, schema_editor):
    Permission = apps.get_model("permissions", "Permission")
    Role = apps.get_model("permissions", "Role")
    RolePermission = apps.get_model("permissions", "RolePermission")

    # Idempotence : si les rôles système existent déjà, on ne refait rien.
    if Role.objects.filter(tenant__isnull=True, is_system=True).exists():
        return

    # --- 1. Créer toutes les permissions ----------------------------------
    permission_by_code = {}
    for module, entries in PERMISSIONS_BY_MODULE.items():
        for action, label_fr, label_en in entries:
            code = f"{module}.{action}"
            perm, _ = Permission.objects.get_or_create(
                code=code,
                defaults={
                    "module": module,
                    "name": {"fr": label_fr, "en": label_en},
                    "description": {},
                },
            )
            permission_by_code[code] = perm

    # --- 2. Créer les 9 rôles système + lier les permissions --------------
    for role_def in SYSTEM_ROLES:
        role, _ = Role.objects.get_or_create(
            tenant=None,
            code=role_def["code"],
            defaults={
                "scope": role_def["scope"],
                "name": role_def["name"],
                "description": role_def["description"],
                "is_system": True,
            },
        )

        wanted = role_def["permissions"]
        if wanted == ["*"]:
            perms_to_link = list(permission_by_code.values())
        else:
            perms_to_link = [
                permission_by_code[c]
                for c in wanted
                if c in permission_by_code
            ]

        # Lier via RolePermission (through explicite)
        for perm in perms_to_link:
            RolePermission.objects.get_or_create(
                role=role,
                permission=perm,
            )


def unseed_roles_and_permissions(apps, schema_editor):
    Permission = apps.get_model("permissions", "Permission")
    Role = apps.get_model("permissions", "Role")
    RolePermission = apps.get_model("permissions", "RolePermission")

    # Supprimer les liaisons des rôles système
    RolePermission.objects.filter(
        role__tenant__isnull=True,
        role__is_system=True,
    ).delete()

    # Supprimer les rôles système
    Role.objects.filter(tenant__isnull=True, is_system=True).delete()

    # Supprimer les permissions seedées (celles présentes dans notre catalogue)
    seeded_codes = [
        f"{module}.{action}"
        for module, entries in PERMISSIONS_BY_MODULE.items()
        for action, _, _ in entries
    ]
    Permission.objects.filter(code__in=seeded_codes).delete()


# ---------------------------------------------------------------------------
# Migration
# ---------------------------------------------------------------------------
class Migration(migrations.Migration):

    dependencies = [
        ("permissions", "0001_initial"),
    ]

    operations = [
        migrations.RunPython(
            seed_roles_and_permissions,
            reverse_code=unseed_roles_and_permissions,
        ),
    ]