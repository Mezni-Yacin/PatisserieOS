"""Validateurs métier transverses (Tunisie : téléphone, MF, RIB, etc.)."""

import re

from django.core.exceptions import ValidationError
from django.utils.translation import gettext_lazy as _


# --------------------------------------------------------------------------- #
#  Téléphone tunisien                                                         #
# --------------------------------------------------------------------------- #
# Format tunisien : 8 chiffres, commençant par 2, 4, 5, 7 ou 9.
# Accepte les variantes : +216XXXXXXXX, 00216XXXXXXXX, XXXXXXXX,
# avec espaces / tirets / points comme séparateurs.
_TN_PHONE_RAW_RE = re.compile(r"^[24579]\d{7}$")

_TN_PHONE_PREFIXES = ("+216", "00216", "216")


def normalize_tunisian_phone(value: str) -> str:
    """
    Normalise un numéro de téléphone tunisien vers le format local 8 chiffres.

    Exemples acceptés :
        "+216 12 345 678"  -> "12345678"  (mais 1 n'est pas un préfixe valide,
                                             l'exemple est purement illustratif)
        "00216 98 765 432" -> "98765432"
        "98-765-432"       -> "98765432"
        "98765432"         -> "98765432"

    Lève ValidationError si le numéro est invalide.
    """
    if value is None:
        raise ValidationError(_("Le numéro de téléphone est obligatoire."))

    if not isinstance(value, str):
        value = str(value)

    # 1. Nettoyage : on ne garde que les chiffres et le "+" initial éventuel.
    cleaned = re.sub(r"[\s\.\-\(\)]", "", value.strip())

    # 2. Suppression du préfixe international.
    if cleaned.startswith("+"):
        digits = cleaned[1:]
    else:
        digits = cleaned

    for prefix in _TN_PHONE_PREFIXES:
        prefix_digits = prefix.lstrip("+")
        if digits.startswith(prefix_digits):
            digits = digits[len(prefix_digits):]
            break

    # 3. Validation finale.
    if not _TN_PHONE_RAW_RE.match(digits):
        raise ValidationError(
            _(
                "Numéro de téléphone tunisien invalide : 8 chiffres attendus, "
                "commençant par 2, 4, 5, 7 ou 9 (reçu : %(value)s)."
            ),
            params={"value": value},
        )

    return digits


def validate_tunisian_phone(value: str) -> None:
    """
    Validateur Django : vérifie qu'un numéro est un téléphone tunisien valide.

    À utiliser dans `validators=[validate_tunisian_phone]` sur un CharField.
    """
    normalize_tunisian_phone(value)  # lève ValidationError si invalide


# --------------------------------------------------------------------------- #
#  Matricule Fiscal (MF) tunisien                                             #
# --------------------------------------------------------------------------- #
# Format légal : 7 chiffres + 1 lettre (clé) + 3 caractères (code TVA + code
# catégorie + code établissement). En pratique, on valide la structure
# générale : 7 chiffres, 1 lettre, 3 caractères alphanumériques.
_TN_MF_RE = re.compile(r"^\d{7}[A-Z][A-Z0-9]{3}$", re.IGNORECASE)


def validate_tunisian_tax_id(value: str) -> None:
    """
    Valide un Matricule Fiscal tunisien (format 7 chiffres + lettre + 3 car.).

    Exemple : "1234567A000"
    """
    if not value:
        return  # champ optionnel : on laisse `blank=True` gérer le vide.
    if not _TN_MF_RE.match(value.strip()):
        raise ValidationError(
            _(
                "Matricule Fiscal invalide. Format attendu : 7 chiffres, "
                "1 lettre, 3 caractères alphanumériques (ex. 1234567A000)."
            )
        )


# --------------------------------------------------------------------------- #
#  RIB / IBAN tunisien (bonus, utile pour `payments`, `suppliers`, etc.)      #
# --------------------------------------------------------------------------- #
# IBAN tunisien : "TN" + 2 chiffres de contrôle + 20 chiffres = 24 caractères.
_TN_IBAN_RE = re.compile(r"^TN\d{2}\d{20}$")


def validate_tunisian_iban(value: str) -> None:
    """Valide un IBAN tunisien (TN + 22 chiffres)."""
    if not value:
        return
    compact = re.sub(r"\s+", "", value).upper()
    if not _TN_IBAN_RE.match(compact):
        raise ValidationError(
            _("IBAN tunisien invalide. Format attendu : TN + 22 chiffres.")
        )