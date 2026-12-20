"""Exceptions métier partagées par tous les services."""


class BusinessError(Exception):
    """Erreur métier générique — message clair pour l'utilisateur."""
    pass


class CartEmptyError(BusinessError):
    """Panier vide."""
    pass


class ProductUnavailableError(BusinessError):
    """Produit indisponible (inactif, non vendable sur ce canal)."""
    pass


class OutOfStockError(BusinessError):
    """Stock insuffisant pour valider l'opération."""
    pass


class PriceChangedError(BusinessError):
    """Le prix a changé entre l'ajout au panier et le checkout."""
    pass


class CouponInvalidError(BusinessError):
    """Coupon invalide (expiré, épuisé, non applicable)."""
    pass


class InvalidTransitionError(BusinessError):
    """Transition de statut non autorisée."""
    pass


class PaymentError(BusinessError):
    """Erreur de paiement (montant, source, statut)."""
    pass


class RefundError(BusinessError):
    """Erreur de remboursement."""
    pass