from functools import wraps

from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied


def rol_requerido(*roles):
    """Decorador equivalente al middleware CheckRol('administrador', ...) de Laravel."""

    def decorator(view_func):
        @wraps(view_func)
        def _wrapped_view(request, *args, **kwargs):
            if not request.user.is_authenticated:
                return redirect_to_login(request.get_full_path())

            nombre_rol = ''
            try:
                if request.user.rol_id:
                    nombre_rol = request.user.rol.nombre
            except Exception:
                nombre_rol = ''

            if nombre_rol not in roles:
                raise PermissionDenied('No tienes permiso para acceder a esta sección.')

            return view_func(request, *args, **kwargs)

        return _wrapped_view

    return decorator


class RolRequeridoMixin(LoginRequiredMixin, UserPassesTestMixin):
    """Mixin para vistas basadas en clases que exige uno o más roles permitidos."""

    roles_permitidos = ()
    permission_denied_message = 'No tienes permiso para acceder a esta sección.'

    def test_func(self):
        try:
            nombre_rol = self.request.user.rol.nombre if self.request.user.rol_id else ''
        except Exception:
            nombre_rol = ''
        return nombre_rol in self.roles_permitidos
