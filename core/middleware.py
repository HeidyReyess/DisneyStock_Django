from django.contrib import messages
from django.contrib.auth import logout
from django.shortcuts import redirect


class UsuarioActivoMiddleware:
    """Equivalente a CheckUsuarioActivo: cierra sesión si el usuario fue desactivado."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.user.is_authenticated and not request.user.is_active:
            logout(request)
            messages.error(
                request,
                'Tu usuario está desactivado. Comunícate con la administradora del sistema.',
            )
            return redirect('login')

        return self.get_response(request)


class NoCacheMiddleware:
    """Equivalente a NoCache: agrega encabezados no-cache a las páginas autenticadas."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)

        if hasattr(request, 'user') and request.user.is_authenticated:
            response['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0'
            response['Pragma'] = 'no-cache'
            response['Expires'] = '0'

        return response
