import math
import time

from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.db.models import Count
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_GET, require_POST

from .decorators import rol_requerido
from .models import Categoria, Producto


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

                        # Si marca Recordarme dura 30 días; si no, usa SESSION_COOKIE_AGE (30 min)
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


# ══════════════════════════════════════════════════════════════════════════════
#  MÓDULO DE CATEGORÍAS (Solo Administrador)
# ══════════════════════════════════════════════════════════════════════════════

def _validar_categoria(nombre: str, descripcion: str, exclude_pk=None) -> dict:
    """Valida nombre y descripción de categoría con las mismas reglas y mensajes que Laravel."""
    errores = {}
    if not nombre:
        errores['nombre_categoria'] = 'El nombre es obligatorio.'
    elif len(nombre) > 100:
        errores['nombre_categoria'] = 'El nombre no puede superar 100 caracteres.'
    else:
        qs = Categoria.objects.filter(nombre_categoria__iexact=nombre)
        if exclude_pk is not None:
            qs = qs.exclude(pk=exclude_pk)
        if qs.exists():
            errores['nombre_categoria'] = 'Ya existe una categoría con ese nombre.'

    if len(descripcion) > 200:
        errores['descripcion'] = 'La descripción no puede superar 200 caracteres.'

    return errores


def _render_categorias(request, **extra_context):
    categorias = Categoria.objects.annotate(productos_count=Count('productos')).order_by('nombre_categoria')
    context = {'categorias': categorias}
    context.update(extra_context)
    return render(request, 'admin/categorias/index.html', context)


@rol_requerido('administrador')
@require_GET
def categorias_index(request):
    """Muestra el listado de categorías con el conteo de productos asociados."""
    return _render_categorias(request)


@rol_requerido('administrador')
@require_POST
def categorias_store(request):
    """Crea una nueva categoría validando unicidad y longitud."""
    nombre = request.POST.get('nombre_categoria', '').strip()
    descripcion = request.POST.get('descripcion', '').strip()

    errores = _validar_categoria(nombre, descripcion)
    if errores:
        return _render_categorias(
            request,
            crear_errors=errores,
            crear_old={'nombre_categoria': nombre, 'descripcion': descripcion},
            abrir_modal_crear=True,
        )

    Categoria.objects.create(
        nombre_categoria=nombre,
        descripcion=descripcion or None,
    )
    messages.success(request, f'Categoría "{nombre}" creada correctamente.')
    return redirect('categorias_index')


@rol_requerido('administrador')
@require_POST
def categorias_update(request, pk):
    """Actualiza una categoría existente excluyéndola de la regla de unicidad."""
    categoria = get_object_or_404(Categoria, pk=pk)
    nombre = request.POST.get('nombre_categoria', '').strip()
    descripcion = request.POST.get('descripcion', '').strip()

    errores = _validar_categoria(nombre, descripcion, exclude_pk=categoria.pk)
    if errores:
        return _render_categorias(
            request,
            editar_errors=errores,
            editar_old={'id': categoria.pk, 'nombre_categoria': nombre, 'descripcion': descripcion},
            abrir_modal_editar=True,
        )

    categoria.nombre_categoria = nombre
    categoria.descripcion = descripcion or None
    categoria.save()

    messages.success(request, f'Categoría "{categoria.nombre_categoria}" actualizada correctamente.')
    return redirect('categorias_index')


@rol_requerido('administrador')
@require_POST
def categorias_destroy(request, pk):
    """Elimina la categoría si no tiene productos asociados."""
    categoria = get_object_or_404(Categoria, pk=pk)
    if categoria.tiene_productos():
        messages.error(request, 'No se puede eliminar una categoría que tiene productos asociados.')
        return redirect('categorias_index')

    nombre = categoria.nombre_categoria
    categoria.delete()
    messages.success(request, f'Categoría "{nombre}" eliminada correctamente.')
    return redirect('categorias_index')


# ══════════════════════════════════════════════════════════════════════════════
#  MÓDULO DE PRODUCTOS (Listado para admin y empleado)
# ══════════════════════════════════════════════════════════════════════════════

@login_required
@require_GET
def productos_index(request):
    """Muestra el listado de productos con filtros según el rol del usuario."""
    es_admin = request.user.es_admin()

    queryset = Producto.objects.select_related('categoria', 'inventario').order_by('nombre')
    if not es_admin:
        queryset = queryset.filter(estado=Producto.ESTADO_ACTIVO)

    q = request.GET.get('q', '').strip()
    categoria_filtro = request.GET.get('categoria', '').strip()
    estado_filtro = request.GET.get('estado', '').strip()

    if q:
        queryset = queryset.filter(nombre__icontains=q)
    if categoria_filtro.isdigit():
        queryset = queryset.filter(categoria_id=int(categoria_filtro))
    if es_admin and estado_filtro in (Producto.ESTADO_ACTIVO, Producto.ESTADO_INACTIVO):
        queryset = queryset.filter(estado=estado_filtro)

    categorias = Categoria.objects.order_by('nombre_categoria')
    tiene_filtros = bool(q or categoria_filtro or (es_admin and estado_filtro))

    return render(
        request,
        'admin/productos/index.html',
        {
            'productos': queryset,
            'categorias': categorias,
            'q': q,
            'categoria_filtro': categoria_filtro,
            'estado_filtro': estado_filtro,
            'tiene_filtros': tiene_filtros,
            'es_admin': es_admin,
        },
    )
