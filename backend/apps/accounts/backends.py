"""Backend d'authentification par email."""

from django.contrib.auth import get_user_model
from django.contrib.auth.backends import ModelBackend


class EmailBackend(ModelBackend):
    """
    Authentifie un user par email (USERNAME_FIELD).

    Django utilise `USERNAME_FIELD` automatiquement dans `ModelBackend`,
    mais ce backend explicite gère le lower/strip pour éviter les
    surprises avec les emails saisis en majuscules.
    """

    def authenticate(self, request, username=None, password=None, email=None, **kwargs):
        User = get_user_model()
        login = email or username
        if login is None or password is None:
            return None

        try:
            user = User.objects.get(email=login.lower().strip())
        except User.DoesNotExist:
            # Timing attack : simule un check_password
            User().set_password(password)
            return None

        if user.check_password(password) and self.user_can_authenticate(user):
            return user
        return None