import math
import time

from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from .decorators import rol_requerido


def _obtener_ip_cliente(request) -> str:
    """Obtiene la IP del cliente considerando encabezados proxy si existen."""
    x_forwarded_for = request.META.get('HTTP_X_FORWARDED_FOR')
    if x_forwarded_for:
        return x_forwarded_for.split(',')[0].strip()
    return request.META.get('REMOTE_ADDR', '127.0.0.1')


def home_view(request):
    """Redirige al dashboard si está autenticado o al login en caso contrario."""
    if request.user.is_authenticated:
        return redirect('dashboard')
    return redirect('login')


def login_view(request):
    """Renderiza el formulario de acceso y autentica con limitador de intentos."""
    if request.user.is_authenticated:
        return redirect('dashboard')

    errors = {}
    old_usuario = ''
    next_url = request.GET.get('next', '') or request.POST.get('next', '')

    if request.method == 'POST':
        old_usuario = request.POST.get('usuario', '').strip()
        password = request.POST.get('password', '')
        remember = request.POST.get('remember') == 'on'

        if not old_usuario:
            errors['usuario'] = 'El campo usuario es obligatorio.'
        if not password:
            errors['password'] = 'El campo contraseña es obligatorio.'

        if not errors:
            ip = _obtener_ip_cliente(request)
            throttle_key = f'login_throttle:{old_usuario.lower()}|{ip}'
            throttle_data = cache.get(throttle_key)
            ahora = time.time()

            # Límite igual que Laravel: máximo 5 intentos fallidos por usuario+IP en 60 segundos
            if (
                throttle_data
                and throttle_data['count'] >= 5
                and throttle_data['expires_at'] > ahora
            ):
                segundos = max(1, math.ceil(throttle_data['expires_at'] - ahora))
                palabra = 'segundo' if segundos == 1 else 'segundos'
                errors['usuario'] = (
                    f'Demasiados intentos fallidos. Intenta de nuevo en {segundos} {palabra}.'
                )
            else:
                user = authenticate(request, usuario=old_usuario, password=password)
                if user is not None:
                    if not user.is_active:
                        errors['usuario'] = (
                            'Tu usuario está desactivado. '
                            'Comunícate con la administradora del sistema.'
                        )
                    else:
                        cache.delete(throttle_key)
                        login(request, user)

                        # Si marca Recordarme dura 30 días; si no, usa SESSION_COOKIE_AGE (120 min)
                        if remember:
                            request.session.set_expiry(60 * 60 * 24 * 30)
                        else:
                            request.session.set_expiry(None)

                        if next_url and url_has_allowed_host_and_scheme(
                            next_url, allowed_hosts={request.get_host()}
                        ):
                            return redirect(next_url)
                        return redirect('dashboard')
                else:
                    if throttle_data and throttle_data['expires_at'] > ahora:
                        nuevo_conteo = throttle_data['count'] + 1
                        expira_en = throttle_data['expires_at']
                    else:
                        nuevo_conteo = 1
                        expira_en = ahora + 60

                    ttl = max(1, math.ceil(expira_en - ahora))
                    cache.set(
                        throttle_key,
                        {'count': nuevo_conteo, 'expires_at': expira_en},
                        timeout=ttl,
                    )
                    errors['usuario'] = 'Usuario o contraseña incorrectos.'

    return render(
        request,
        'auth/login.html',
        {
            'errors': errors,
            'old_usuario': old_usuario,
            'next': next_url,
        },
    )


@require_POST
def logout_view(request):
    """Cierra la sesión del usuario de forma segura mediante POST."""
    logout(request)
    return redirect('login')


@login_required
def dashboard_view(request):
    """Vista provisional del panel principal para la Fase 1."""
    return render(request, 'dashboard.html')


@rol_requerido('administrador')
def prueba_admin_view(request):
    """Ruta de verificación protegida exclusivamente para el rol administrador."""
    return HttpResponse('Acceso autorizado solo para administrador.', content_type='text/plain; charset=utf-8')
