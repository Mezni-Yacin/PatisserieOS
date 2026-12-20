"""Admin : employés (profils RH)."""

from django.contrib import admin
from django.utils.translation import gettext_lazy as _

from .models import Employee


@admin.register(Employee)
class EmployeeAdmin(admin.ModelAdmin):
    list_display = (
        "employee_code",
        "user",
        "job_title",
        "branch",
        "status",
        "hire_date",
        "monthly_salary",
    )
    list_filter = ("status", "branch")
    search_fields = (
        "employee_code",
        "user__email",
        "user__first_name",
        "user__last_name",
        "job_title",
    )
    readonly_fields = ("id", "tenant", "pos_pin_hash", "created_at", "updated_at")
    autocomplete_fields = ("user", "branch")
    ordering = ("employee_code",)
    list_select_related = ("user", "branch")

    fieldsets = (
        (None, {"fields": ("id", "tenant", "user", "branch")}),
        (
            _("Poste"),
            {"fields": ("employee_code", "job_title", "hire_date")},
        ),
        (
            _("Rémunération"),
            {"fields": ("monthly_salary",)},
        ),
        (
            _("Sécurité POS"),
            {
                "fields": ("pos_pin_hash",),
                "description": _(
                    "Le PIN POS est hashé via `Employee.set_pos_pin()`. "
                    "Ne jamais saisir le PIN en clair ici."
                ),
            },
        ),
        (
            _("Statut"),
            {"fields": ("status", "notes")},
        ),
        (
            _("Audit"),
            {"classes": ("collapse",), "fields": ("created_at", "updated_at")},
        ),
    )