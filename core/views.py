import datetime
import math
import os
import time
import uuid

from PIL import Image, UnidentifiedImageError
from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.db import transaction
from django.db.models import Count, Exists, OuterRef
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_GET, require_POST

from .decorators import rol_requerido
from .models import (
    Categoria,
    Configuracion,
    DetalleVenta,
    Inventario,
    MovimientoInventario,
    Producto,
)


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
#  MÓDULO DE PRODUCTOS (Consulta para admin/empleado; CRUD solo administrador)
# ══════════════════════════════════════════════════════════════════════════════

EXTENSIONES_IMAGEN_PERMITIDAS = {'.jpg', '.jpeg', '.png', '.webp'}
MAX_IMAGEN_BYTES = 2 * 1024 * 1024  # 2 MB (equivalente a max:2048 KB en Laravel)


def _validar_entero(raw_val, requerido_msg, entero_msg, minimo, min_msg):
    """Valida un entero obligatorio con valor mínimo."""
    if raw_val is None or raw_val == '':
        return None, requerido_msg
    try:
        valor = int(raw_val)
    except (TypeError, ValueError):
        return None, entero_msg
    if valor < minimo:
        return None, min_msg
    return valor, None


def _validar_imagen_producto(archivo):
    """Valida extensión, integridad con Pillow y tamaño máximo (2 MB)."""
    if not archivo:
        return None
    if archivo.size > MAX_IMAGEN_BYTES:
        return 'La imagen no puede superar 2 MB.'

    _, ext = os.path.splitext(archivo.name or '')
    ext = ext.lower()
    if ext not in EXTENSIONES_IMAGEN_PERMITIDAS:
        return 'La imagen debe ser de formato jpg, jpeg, png o webp.'

    try:
        img = Image.open(archivo)
        img.verify()
        archivo.seek(0)
    except (UnidentifiedImageError, Exception):
        return 'El archivo debe ser una imagen.'

    # Renombrar con UUID para evitar colisiones manteniendo la extensión validada
    archivo.name = f'{uuid.uuid4().hex}{ext}'
    return None


def _validar_producto(request, *, es_creacion=True, exclude_pk=None):
    """Valida todos los campos del formulario de producto igual que ProductoController."""
    errores = {}
    nombre = request.POST.get('nombre', '').strip()
    precio_venta_raw = request.POST.get('precio_venta', '').strip()
    precio_compra_raw = request.POST.get('precio_compra', '').strip()
    stock_inicial_raw = request.POST.get('stock_inicial', '').strip()
    stock_minimo_raw = request.POST.get('stock_minimo', '').strip()
    fecha_raw = request.POST.get('fecha_ingreso', '').strip()
    proveedor = request.POST.get('proveedor', '').strip()
    categoria_id_raw = request.POST.get('categoria_id', '').strip()
    imagen_archivo = request.FILES.get('imagen')

    if not nombre:
        errores['nombre'] = 'El nombre del producto es obligatorio.'
    elif len(nombre) > 255:
        errores['nombre'] = 'El nombre no puede superar 255 caracteres.'
    else:
        qs = Producto.objects.filter(nombre__iexact=nombre)
        if exclude_pk is not None:
            qs = qs.exclude(pk=exclude_pk)
        if qs.exists():
            errores['nombre'] = 'Ya existe un producto con ese nombre.'

    precio_venta, err = _validar_entero(
        precio_venta_raw,
        'El precio de venta es obligatorio.',
        'El precio de venta debe ser un número entero.',
        1,
        'El precio de venta debe ser al menos 1.',
    )
    if err:
        errores['precio_venta'] = err

    precio_compra, err = _validar_entero(
        precio_compra_raw,
        'El precio de compra es obligatorio.',
        'El precio de compra debe ser un número entero.',
        1,
        'El precio de compra debe ser al menos 1.',
    )
    if err:
        errores['precio_compra'] = err

    if precio_venta is not None and precio_compra is not None and precio_venta <= precio_compra:
        errores['precio_venta'] = 'El precio de venta debe ser mayor que el precio de compra.'

    stock_inicial = None
    if es_creacion:
        stock_inicial, err = _validar_entero(
            stock_inicial_raw,
            'El stock inicial es obligatorio.',
            'El stock inicial debe ser un número entero.',
            0,
            'El stock inicial no puede ser negativo.',
        )
        if err:
            errores['stock_inicial'] = err

    stock_minimo, err = _validar_entero(
        stock_minimo_raw,
        'El stock mínimo es obligatorio.',
        'El stock mínimo debe ser un número entero.',
        1,
        'El stock mínimo debe ser al menos 1.',
    )
    if err:
        errores['stock_minimo'] = err

    fecha_ingreso = None
    if not fecha_raw:
        errores['fecha_ingreso'] = 'La fecha de ingreso es obligatoria.'
    else:
        try:
            fecha_ingreso = datetime.date.fromisoformat(fecha_raw)
        except ValueError:
            errores['fecha_ingreso'] = 'La fecha de ingreso no es válida.'

    if len(proveedor) > 200:
        errores['proveedor'] = 'El proveedor no puede superar 200 caracteres.'

    categoria = None
    if not categoria_id_raw:
        errores['categoria_id'] = 'La categoría es obligatoria.'
    elif not categoria_id_raw.isdigit():
        errores['categoria_id'] = 'La categoría seleccionada no existe.'
    else:
        categoria = Categoria.objects.filter(pk=int(categoria_id_raw)).first()
        if categoria is None:
            errores['categoria_id'] = 'La categoría seleccionada no existe.'

    if imagen_archivo:
        err_img = _validar_imagen_producto(imagen_archivo)
        if err_img:
            errores['imagen'] = err_img

    datos_limpios = {
        'nombre': nombre,
        'precio_venta': precio_venta,
        'precio_compra': precio_compra,
        'stock_inicial': stock_inicial,
        'stock_minimo': stock_minimo,
        'fecha_ingreso': fecha_ingreso,
        'proveedor': proveedor or None,
        'categoria': categoria,
        'imagen': imagen_archivo,
    }
    old_values = {
        'nombre': nombre,
        'precio_venta': precio_venta_raw,
        'precio_compra': precio_compra_raw,
        'stock_inicial': stock_inicial_raw,
        'stock_minimo': stock_minimo_raw,
        'fecha_ingreso': fecha_raw,
        'proveedor': proveedor,
        'categoria_id': categoria_id_raw,
    }
    return errores, datos_limpios, old_values


def _render_productos(request, **extra_context):
    es_admin = request.user.es_admin()

    queryset = (
        Producto.objects.select_related('categoria', 'inventario')
        .annotate(
            tiene_dep_venta=Exists(DetalleVenta.objects.filter(producto_id=OuterRef('pk'))),
            tiene_dep_mov=Exists(MovimientoInventario.objects.filter(producto_id=OuterRef('pk'))),
        )
        .order_by('nombre')
    )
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

    stock_minimo_defecto = Configuracion.valor('stock_minimo_defecto', 1)
    context = {
        'productos': queryset,
        'categorias': categorias,
        'q': q,
        'categoria_filtro': categoria_filtro,
        'estado_filtro': estado_filtro,
        'tiene_filtros': tiene_filtros,
        'es_admin': es_admin,
        'hoy': datetime.date.today().isoformat(),
        'stock_minimo_defecto': stock_minimo_defecto,
    }
    context.update(extra_context)
    return render(request, 'admin/productos/index.html', context)


@login_required
@require_GET
def productos_index(request):
    """Muestra el listado de productos con filtros según el rol del usuario."""
    return _render_productos(request)


@rol_requerido('administrador')
@require_POST
def productos_store(request):
    """Registra un nuevo producto y su registro inicial en inventarios dentro de transaction.atomic."""
    errores, datos, old_values = _validar_producto(request, es_creacion=True)
    if errores:
        return _render_productos(
            request,
            crear_errors=errores,
            crear_old=old_values,
            abrir_modal_crear=True,
        )

    with transaction.atomic():
        producto = Producto.objects.create(
            nombre=datos['nombre'],
            precio_venta=datos['precio_venta'],
            precio_compra=datos['precio_compra'],
            fecha_ingreso=datos['fecha_ingreso'],
            proveedor=datos['proveedor'],
            imagen=datos['imagen'],
            categoria=datos['categoria'],
            estado=Producto.ESTADO_ACTIVO,
        )
        Inventario.objects.create(
            producto=producto,
            cantidad_stock=datos['stock_inicial'],
            stock_minimo=datos['stock_minimo'],
            fecha_actualizacion=datetime.date.today(),
        )

    messages.success(request, f'Producto "{producto.nombre}" creado correctamente.')
    return redirect('productos_index')


@rol_requerido('administrador')
@require_POST
def productos_update(request, pk):
    """Actualiza un producto, su stock_minimo y reemplaza su imagen borrando la anterior."""
    producto = get_object_or_404(Producto.objects.select_related('inventario'), pk=pk)
    errores, datos, old_values = _validar_producto(request, es_creacion=False, exclude_pk=producto.pk)
    if errores:
        old_values['id'] = producto.pk
        return _render_productos(
            request,
            editar_errors=errores,
            editar_old=old_values,
            producto_editando=producto,
            abrir_modal_editar=True,
        )

    imagen_anterior = producto.imagen.name if producto.imagen else None
    nueva_imagen = datos['imagen']

    with transaction.atomic():
        if nueva_imagen:
            if imagen_anterior:
                producto.imagen.delete(save=False)
            producto.imagen = nueva_imagen

        producto.nombre = datos['nombre']
        producto.precio_venta = datos['precio_venta']
        producto.precio_compra = datos['precio_compra']
        producto.fecha_ingreso = datos['fecha_ingreso']
        producto.proveedor = datos['proveedor']
        producto.categoria = datos['categoria']
        producto.save()

        try:
            inv = producto.inventario
        except Inventario.DoesNotExist:
            inv = None
        if inv is not None:
            inv.stock_minimo = datos['stock_minimo']
            inv.fecha_actualizacion = datetime.date.today()
            inv.save()

    messages.success(request, f'Producto "{producto.nombre}" actualizado correctamente.')
    return redirect('productos_index')


@rol_requerido('administrador')
@require_POST
def productos_toggle(request, pk):
    """Alterna el estado del producto entre activo e inactivo."""
    producto = get_object_or_404(Producto, pk=pk)
    producto.estado = (
        Producto.ESTADO_INACTIVO
        if producto.estado == Producto.ESTADO_ACTIVO
        else Producto.ESTADO_ACTIVO
    )
    producto.save(update_fields=['estado', 'updated_at'])

    estado_texto = 'activado' if producto.estado == Producto.ESTADO_ACTIVO else 'desactivado'
    messages.success(request, f'Producto "{producto.nombre}" {estado_texto}.')
    return redirect('productos_index')


@rol_requerido('administrador')
@require_POST
def productos_destroy(request, pk):
    """Elimina el producto si no tiene ventas ni movimientos registrados."""
    producto = get_object_or_404(Producto, pk=pk)
    if producto.tiene_dependencias():
        messages.error(
            request,
            f'No se puede eliminar "{producto.nombre}": tiene ventas o movimientos registrados. Desactívalo en su lugar.',
        )
        return redirect('productos_index')

    if producto.imagen:
        producto.imagen.delete(save=False)

    nombre = producto.nombre
    producto.delete()
    messages.success(request, f'Producto "{nombre}" eliminado correctamente.')
    return redirect('productos_index')
