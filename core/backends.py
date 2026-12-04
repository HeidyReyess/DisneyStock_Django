from django.contrib.auth.backends import BaseBackend

from .models import Usuario


class UsuarioBackend(BaseBackend):
    """Backend de autenticación propio que busca por el campo 'usuario'."""

    def authenticate(self, request, username=None, password=None, usuario=None, **kwargs):
        identificador = usuario or username
        if not identificador or not password:
            return None

        try:
            user = Usuario.objects.select_related('rol').get(usuario=identificador)
        except Usuario.DoesNotExist:
            return None

        if user.check_password(password):
            return user
        return None

    def get_user(self, user_id):
        try:
            return Usuario.objects.select_related('rol').get(pk=user_id)
        except Usuario.DoesNotExist:
            return None
