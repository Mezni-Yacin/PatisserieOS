"""RBAC multi-tenant : permissions atomiques, rôles, assignations, overrides."""

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q
from django.utils.translation import gettext_lazy as _

from apps.core.models import BaseModel


# ---------------------------------------------------------------------------
# Énumérations
# ---------------------------------------------------------------------------
class RoleCode(models.TextChoices):
    SUPER_ADMIN = "SUPER_ADMIN", _("Super Admin")
    BUSINESS_OWNER = "BUSINESS_OWNER", _("Business Owner")
    STORE_MANAGER = "STORE_MANAGER", _("Store Manager")
    ADMIN = "ADMIN", _("Admin")
    CASHIER = "CASHIER", _("Cashier")
    PASTRY_CHEF = "PASTRY_CHEF", _("Pastry Chef")
    INVENTORY_MANAGER = "INVENTORY_MANAGER", _("Inventory Manager")
    DELIVERY_PERSONNEL = "DELIVERY_PERSONNEL", _("Delivery Personnel")
    CUSTOMER = "CUSTOMER", _("Customer")


class RoleScope(models.TextChoices):
    PLATFORM = "platform", _("Plateforme globale")
    TENANT = "tenant", _("Pâtisserie (Tenant)")
    BRANCH = "branch", _("Succursale (Branch)")


# ---------------------------------------------------------------------------
# Permission
# ---------------------------------------------------------------------------
class Permission(BaseModel):
    """Permission atomique au format `<module>.<action>` (ex: orders.create, pos.sell)."""

    code = models.CharField(max_length=100, unique=True)
    module = models.CharField(max_length=50, db_index=True)
    name = models.JSONField(
        default=dict,
        help_text='{"fr": "...", "ar": "...", "en": "..."}',
    )
    description = models.JSONField(default=dict, blank=True)

    class Meta(BaseModel.Meta):
        db_table = "permissions_permission"
        verbose_name = _("Permission")
        verbose_name_plural = _("Permissions")
        ordering = ["module", "code"]

    def __str__(self) -> str:
        return self.code

    def clean(self):
        super().clean()
        # FIX: valide le format `<module>.<action>` et la cohérence module.
        if self.code and "." not in self.code:
            raise ValidationError(
                {"code": _("Le code doit suivre le format `<module>.<action>`.")}
            )
        if self.code and self.module:
            prefix = self.code.split(".", 1)[0]
            if prefix != self.module:
                raise ValidationError(
                    {"module": _("Le module doit correspondre au préfixe du code.")}
                )


# ---------------------------------------------------------------------------
# Role
# ---------------------------------------------------------------------------
class Role(BaseModel):
    """
    Rôle RBAC regroupant un ensemble de permissions.
    `tenant=None` correspond aux 9 rôles système standards ; un tenant peut aussi
    créer ses propres rôles personnalisés.
    """

    tenant = models.ForeignKey(
        "tenants.Tenant",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="custom_roles",
    )
    code = models.CharField(max_length=50)
    name = models.JSONField(default=dict)
    description = models.JSONField(default=dict, blank=True)
    scope = models.CharField(
        max_length=20,
        choices=RoleScope.choices,
        default=RoleScope.TENANT,
    )
    is_system = models.BooleanField(default=False)
    permissions = models.ManyToManyField(
        Permission,
        through="RolePermission",
        related_name="roles",
    )

    class Meta(BaseModel.Meta):
        db_table = "permissions_role"
        verbose_name = _("Rôle")
        verbose_name_plural = _("Rôles")
        constraints = [
            # Rôles par tenant : contrainte classique (tenant non NULL).
            models.UniqueConstraint(
                fields=["tenant", "code"],
                condition=Q(tenant__isnull=False),
                name="unique_role_code_per_tenant",
            ),
            # FIX: rôles système (tenant=None) — PostgreSQL traite NULL comme
            # distinct, donc la contrainte (tenant, code) ne bloque PAS les
            # doublons système. On ajoute une contrainte partielle explicite
            # sur `code` seul quand `tenant IS NULL`.
            models.UniqueConstraint(
                fields=["code"],
                condition=Q(tenant__isnull=True),
                name="unique_system_role_code",
            ),
            # FIX: cohérence is_system ↔ tenant.
            models.CheckConstraint(
                check=(
                    Q(tenant__isnull=True, is_system=True)
                    | Q(tenant__isnull=False, is_system=False)
                ),
                name="role_system_consistency",
            ),
        ]

    def __str__(self) -> str:
        scope_label = self.tenant.slug if self.tenant_id else "SYSTEM"
        return f"{self.code} ({scope_label})"

    def clean(self):
        super().clean()

        # FIX: cohérence is_system ↔ tenant.
        if self.tenant_id is None and not self.is_system:
            raise ValidationError(
                {"is_system": _("Un rôle système (tenant=None) doit avoir is_system=True.")}
            )
        if self.tenant_id is not None and self.is_system:
            raise ValidationError(
                {"is_system": _("Un rôle personnalisé ne peut pas être marqué système.")}
            )

        # FIX: le scope PLATFORM est réservé aux rôles système.
        if self.scope == RoleScope.PLATFORM and not self.is_system:
            raise ValidationError(
                {"scope": _("Le scope PLATFORM est réservé aux rôles système.")}
            )

        # FIX: check explicite pour les rôles système (au cas où le
        # `clean()` est appelé seul, sans full_clean/save).
        if self.tenant_id is None:
            qs = (
                Role.objects.filter(tenant__isnull=True, code=self.code)
                .exclude(pk=self.pk)
            )
            if qs.exists():
                raise ValidationError(
                    _("Un rôle système avec ce code existe déjà.")
                )

    def save(self, *args, **kwargs):
        # FIX: aligné sur UserRole / UserPermissionOverride — sinon clean()
        # n'est jamais exécutée par l'ORM et les invariants ne sont pas
        # garantis.
        self.full_clean()
        super().save(*args, **kwargs)


# ---------------------------------------------------------------------------
# RolePermission
# ---------------------------------------------------------------------------
class RolePermission(BaseModel):
    """Table d'association Rôle <-> Permission."""

    role = models.ForeignKey(
        Role,
        on_delete=models.CASCADE,
        related_name="role_permissions",
    )
    permission = models.ForeignKey(
        Permission,
        on_delete=models.CASCADE,
        related_name="permission_roles",
    )

    class Meta(BaseModel.Meta):
        db_table = "permissions_role_permission"
        verbose_name = _("Permission de rôle")
        verbose_name_plural = _("Permissions de rôle")
        constraints = [
            models.UniqueConstraint(
                fields=["role", "permission"],
                name="unique_permission_per_role",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.role.code} -> {self.permission.code}"


# ---------------------------------------------------------------------------
# UserRole
# ---------------------------------------------------------------------------
class UserRole(BaseModel):
    """
    Attribution d'un rôle à un utilisateur dans un périmètre donné
    (plateforme, tenant entier, ou succursale spécifique).
    """

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="user_roles",
    )
    role = models.ForeignKey(
        Role,
        on_delete=models.PROTECT,
        related_name="user_assignments",
    )
    tenant = models.ForeignKey(
        "tenants.Tenant",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="user_roles",
    )
    branch = models.ForeignKey(
        "branches.Branch",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="user_roles",
    )
    is_active = models.BooleanField(default=True, db_index=True)
    assigned_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="assigned_user_roles",
    )

    class Meta(BaseModel.Meta):
        db_table = "permissions_user_role"
        verbose_name = _("Attribution de rôle")
        verbose_name_plural = _("Attributions de rôles")
        constraints = [
            # FIX: découpage en 3 contraintes partielles pour couvrir les cas
            # où tenant/branch sont NULL (NULL distinct de NULL en SQL).
            # 1) Rôle plateforme : (user, role) unique quand tenant et branch NULL.
            models.UniqueConstraint(
                fields=["user", "role"],
                condition=Q(tenant__isnull=True, branch__isnull=True),
                name="unique_platform_role_per_user",
            ),
            # 2) Rôle tenant : (user, role, tenant) unique quand branch NULL.
            models.UniqueConstraint(
                fields=["user", "role", "tenant"],
                condition=Q(tenant__isnull=False, branch__isnull=True),
                name="unique_tenant_role_per_user",
            ),
            # 3) Rôle branche : (user, role, tenant, branch) unique quand branch non NULL.
            models.UniqueConstraint(
                fields=["user", "role", "tenant", "branch"],
                condition=Q(branch__isnull=False),
                name="unique_branch_role_per_user",
            ),
        ]
        indexes = [
            models.Index(fields=["user", "tenant", "is_active"]),
            models.Index(fields=["tenant", "branch", "is_active"]),
        ]

    def __str__(self) -> str:
        return f"{self.user.email} -> {self.role.code} (tenant={self.tenant_id})"

    def clean(self):
        super().clean()

        # FIX: pré-charger role/branch pour éviter les requêtes DB répétées.
        # (self.role / self.branch peuvent déclencher des SELECT.)
        role_scope = self.role.scope
        role_tenant_id = self.role.tenant_id

        # --- Cohérence scope / tenant / branch ---
        if role_scope == RoleScope.PLATFORM:
            if self.tenant_id is not None or self.branch_id is not None:
                raise ValidationError(
                    _(
                        "Un rôle plateforme (SUPER_ADMIN) ne doit être lié à "
                        "aucun tenant ni succursale."
                    )
                )

        elif role_scope == RoleScope.TENANT:
            if self.tenant_id is None:
                raise ValidationError(
                    _("Un rôle de niveau tenant nécessite un tenant.")
                )
            # NOTE: un rôle tenant attaché à une branche est toléré
            # (permet des assignations ciblées branche par branche).

        elif role_scope == RoleScope.BRANCH:
            if self.tenant_id is None:
                raise ValidationError(
                    _("Un rôle de niveau succursale nécessite un tenant.")
                )
            # FIX: un rôle de succursale DOIT cibler une succursale précise.
            if self.branch_id is None:
                raise ValidationError(
                    _("Un rôle de niveau succursale nécessite une succursale.")
                )

        # --- Cohérence branche ↔ tenant ---
        if self.branch_id and self.tenant_id:
            if self.branch.tenant_id != self.tenant_id:
                raise ValidationError(
                    _("La succursale n'appartient pas au tenant indiqué.")
                )

        # --- Cohérence rôle personnalisé ↔ tenant ---
        if role_tenant_id is not None and role_tenant_id != self.tenant_id:
            raise ValidationError(
                _("Ce rôle personnalisé appartient à un autre tenant.")
            )

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)


# ---------------------------------------------------------------------------
# UserPermissionOverride
# ---------------------------------------------------------------------------
class UserPermissionOverride(BaseModel):
    """
    Surcharge granulaire de permission pour un utilisateur donné
    (permet d'accorder ou retirer une permission spécifique au-delà de ses rôles).
    """

    class Effect(models.TextChoices):
        ALLOW = "allow", _("Autoriser")
        DENY = "deny", _("Refuser")

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="permission_overrides",
    )
    permission = models.ForeignKey(
        Permission,
        on_delete=models.CASCADE,
        related_name="user_overrides",
    )
    tenant = models.ForeignKey(
        "tenants.Tenant",
        on_delete=models.CASCADE,
        related_name="user_permission_overrides",
    )
    branch = models.ForeignKey(
        "branches.Branch",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="user_permission_overrides",
    )
    effect = models.CharField(
        max_length=10,
        choices=Effect.choices,
        default=Effect.ALLOW,
    )

    class Meta(BaseModel.Meta):
        db_table = "permissions_user_override"
        verbose_name = _("Surcharge de permission")
        verbose_name_plural = _("Surcharges de permission")
        constraints = [
            # FIX: même problème NULL distinct → 2 contraintes partielles.
            # 1) Override au niveau tenant (branch NULL).
            models.UniqueConstraint(
                fields=["user", "permission", "tenant"],
                condition=Q(branch__isnull=True),
                name="unique_user_override_tenant",
            ),
            # 2) Override au niveau branche (branch non NULL).
            models.UniqueConstraint(
                fields=["user", "permission", "tenant", "branch"],
                condition=Q(branch__isnull=False),
                name="unique_user_override_branch",
            ),
        ]

    def clean(self):
        super().clean()
        if self.branch_id and self.branch.tenant_id != self.tenant_id:
            raise ValidationError(
                _("La succursale n'appartient pas au tenant indiqué.")
            )

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)