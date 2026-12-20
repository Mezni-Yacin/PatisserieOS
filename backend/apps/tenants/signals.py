"""Signaux du tenant — invalidation du cache middleware."""

from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver

from apps.core.middleware import invalidate_tenant_cache

from .models import Tenant


@receiver(post_save, sender=Tenant)
def tenant_post_save(sender, instance, **kwargs):
    invalidate_tenant_cache(
        tenant_slug=instance.slug,
        custom_domain=instance.custom_domain or None,
    )


@receiver(post_delete, sender=Tenant)
def tenant_post_delete(sender, instance, **kwargs):
    invalidate_tenant_cache(
        tenant_slug=instance.slug,
        custom_domain=instance.custom_domain or None,
    )