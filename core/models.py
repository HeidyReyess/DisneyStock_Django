import datetime
import bcrypt
from django.contrib.auth.base_user import AbstractBaseUser
from django.core.cache import cache
from django.db import models

from .managers import UsuarioManager


class Rol(models.Model):
    """Perfiles de acceso para los usuarios del sistema."""

    nombre = models.CharField(max_length=50, unique=True)
    descripcion = models.CharField(max_length=200, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, null=True)
    updated_at = models.DateTimeField(auto_now=True, null=True)

    class Meta:
        managed = False
        db_table = 'roles'

    def __str__(self):
        return self.nombre


class Usuario(AbstractBaseUser):
    """Modelo de usuario mapeado a la tabla existente users de Laravel."""

    ESTADO_ACTIVO = 'activo'
    ESTADO_INACTIVO = 'inactivo'
    ESTADO_CHOICES = [
        (ESTADO_ACTIVO, 'Activo'),
        (ESTADO_INACTIVO, 'Inactivo'),
    ]

    # La tabla users de Laravel no tiene columna last_login
    last_login = None

    rol = models.ForeignKey(
        Rol,
        on_delete=models.CASCADE,
        db_column='rol_id',
        related_name='usuarios',
    )
    nombre = models.CharField(max_length=150)
    usuario = models.CharField(max_length=80, unique=True)
    email = models.EmailField(max_length=255, unique=True, null=True, blank=True)
    password = models.CharField(max_length=255)
    estado = models.CharField(
        max_length=8,
        choices=ESTADO_CHOICES,
        default=ESTADO_ACTIVO,
    )
    remember_token = models.CharField(max_length=100, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, null=True)
    updated_at = models.DateTimeField(auto_now=True, null=True)

    objects = UsuarioManager()

    USERNAME_FIELD = 'usuario'
    REQUIRED_FIELDS = ['nombre']

    class Meta:
        managed = False
        db_table = 'users'

    def __str__(self):
        return f'{self.nombre} ({self.usuario})'

    @property
    def is_active(self) -> bool:
        return self.estado == self.ESTADO_ACTIVO

    def es_admin(self) -> bool:
        try:
            return self.rol.nombre == 'administrador'
        except Rol.DoesNotExist:
            return False

    def es_empleado(self) -> bool:
        try:
            return self.rol.nombre == 'empleado'
        except Rol.DoesNotExist:
            return False

    def check_password(self, raw_password: str) -> bool:
        """Verifica contraseñas bcrypt de Laravel ($2y$) convirtiendo el prefijo a $2b$ al comparar."""
        if not raw_password or not self.password:
            return False
        hash_str = self.password
        if hash_str.startswith('$2y$'):
            hash_str = '$2b$' + hash_str[4:]
        try:
            return bcrypt.checkpw(
                raw_password.encode('utf-8'),
                hash_str.encode('utf-8'),
            )
        except ValueError:
            return False

    def set_password(self, raw_password: str) -> None:
        """Genera un hash bcrypt con prefijo $2y$ compatible con Laravel."""
        if raw_password is None:
            self.password = ''
            return
        salt = bcrypt.gensalt(rounds=12)
        hashed = bcrypt.hashpw(raw_password.encode('utf-8'), salt).decode('utf-8')
        if hashed.startswith('$2b$'):
            hashed = '$2y$' + hashed[4:]
        self.password = hashed


class Categoria(models.Model):
    """Categorías para clasificar los productos de la tienda."""

    nombre_categoria = models.CharField(max_length=100, unique=True)
    descripcion = models.TextField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, null=True)
    updated_at = models.DateTimeField(auto_now=True, null=True)

    class Meta:
        managed = False
        db_table = 'categorias'

    def __str__(self):
        return self.nombre_categoria

    def tiene_productos(self) -> bool:
        """Verifica si existen productos asociados para impedir la eliminación."""
        return self.productos.exists()


class Producto(models.Model):
    """Catálogo de productos disponibles en la tienda."""

    ESTADO_ACTIVO = 'activo'
    ESTADO_INACTIVO = 'inactivo'
    ESTADO_CHOICES = [
        (ESTADO_ACTIVO, 'Activo'),
        (ESTADO_INACTIVO, 'Inactivo'),
    ]

    nombre = models.CharField(max_length=255)
    precio_venta = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    precio_compra = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    fecha_ingreso = models.DateField(default=datetime.date.today)
    estado = models.CharField(
        max_length=8,
        choices=ESTADO_CHOICES,
        default=ESTADO_ACTIVO,
    )
    proveedor = models.CharField(max_length=200, null=True, blank=True)
    imagen = models.ImageField(upload_to='productos/', max_length=255, null=True, blank=True)
    categoria = models.ForeignKey(
        Categoria,
        on_delete=models.RESTRICT,
        db_column='categoria_id',
        related_name='productos',
    )
    created_at = models.DateTimeField(auto_now_add=True, null=True)
    updated_at = models.DateTimeField(auto_now=True, null=True)

    class Meta:
        managed = False
        db_table = 'productos'

    def __str__(self):
        return self.nombre

    def esta_activo(self) -> bool:
        return self.estado == self.ESTADO_ACTIVO

    def stock_actual(self) -> int:
        try:
            return self.inventario.cantidad_stock
        except Inventario.DoesNotExist:
            return 0

    def stock_minimo(self) -> int:
        try:
            return self.inventario.stock_minimo
        except Inventario.DoesNotExist:
            return 0

    def stock_bajo(self) -> bool:
        try:
            inv = self.inventario
        except Inventario.DoesNotExist:
            return False
        if inv.stock_minimo <= 0:
            return False
        return inv.cantidad_stock <= inv.stock_minimo

    def tiene_dependencias(self) -> bool:
        """Bloquea eliminación si el producto tiene ventas o movimientos asociados."""
        return self.detalle_ventas.exists() or self.movimientos.exists()


class Inventario(models.Model):
    """Control de existencias actuales y stock mínimo por producto."""

    cantidad_stock = models.IntegerField(default=0)
    stock_minimo = models.IntegerField(default=0)
    fecha_actualizacion = models.DateField(null=True, blank=True)
    producto = models.OneToOneField(
        Producto,
        on_delete=models.CASCADE,
        db_column='producto_id',
        related_name='inventario',
    )
    created_at = models.DateTimeField(auto_now_add=True, null=True)
    updated_at = models.DateTimeField(auto_now=True, null=True)

    class Meta:
        managed = False
        db_table = 'inventarios'

    def __str__(self):
        return f'Inventario de {self.producto_id}: {self.cantidad_stock}'


class Alerta(models.Model):
    """Alertas generadas cuando un producto cae en stock bajo."""

    ESTADO_ACTIVA = 'activa'
    ESTADO_RESUELTA = 'resuelta'
    ESTADO_CHOICES = [
        (ESTADO_ACTIVA, 'Activa'),
        (ESTADO_RESUELTA, 'Resuelta'),
    ]

    tipo_alerta = models.CharField(max_length=80, default='stock_bajo')
    mensaje = models.TextField()
    fecha_alerta = models.DateField()
    fecha_resolucion = models.DateField(null=True, blank=True)
    estado = models.CharField(
        max_length=8,
        choices=ESTADO_CHOICES,
        default=ESTADO_ACTIVA,
    )
    producto = models.ForeignKey(
        Producto,
        on_delete=models.CASCADE,
        db_column='producto_id',
        related_name='alertas',
    )
    created_at = models.DateTimeField(auto_now_add=True, null=True)
    updated_at = models.DateTimeField(auto_now=True, null=True)

    class Meta:
        managed = False
        db_table = 'alertas'

    def __str__(self):
        return f'Alerta {self.tipo_alerta} ({self.estado})'


class Venta(models.Model):
    """Encabezado de ventas registradas en el punto de venta."""

    ESTADO_COMPLETADA = 'completada'
    ESTADO_PENDIENTE = 'pendiente'
    ESTADO_ANULADA = 'anulada'
    ESTADO_CHOICES = [
        (ESTADO_COMPLETADA, 'Completada'),
        (ESTADO_PENDIENTE, 'Pendiente'),
        (ESTADO_ANULADA, 'Anulada'),
    ]

    fecha_venta = models.DateField()
    subtotal = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    impuesto = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    descuento = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    total = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    estado = models.CharField(
        max_length=10,
        choices=ESTADO_CHOICES,
        default=ESTADO_COMPLETADA,
    )
    user = models.ForeignKey(
        Usuario,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        db_column='user_id',
        related_name='ventas',
    )
    created_at = models.DateTimeField(auto_now_add=True, null=True)
    updated_at = models.DateTimeField(auto_now=True, null=True)

    class Meta:
        managed = False
        db_table = 'ventas'

    def __str__(self):
        return f'Venta #{self.id} - {self.total}'

    def esta_anulada(self) -> bool:
        return self.estado == self.ESTADO_ANULADA


class DetalleVenta(models.Model):
    """Líneas individuales de productos vendidos en cada venta."""

    cantidad = models.IntegerField()
    precio_unitario = models.DecimalField(max_digits=12, decimal_places=2)
    subtotal = models.DecimalField(max_digits=12, decimal_places=2)
    venta = models.ForeignKey(
        Venta,
        on_delete=models.CASCADE,
        db_column='venta_id',
        related_name='detalles',
    )
    producto = models.ForeignKey(
        Producto,
        on_delete=models.RESTRICT,
        db_column='producto_id',
        related_name='detalle_ventas',
    )
    created_at = models.DateTimeField(auto_now_add=True, null=True)
    updated_at = models.DateTimeField(auto_now=True, null=True)

    class Meta:
        managed = False
        db_table = 'detalle_ventas'

    def __str__(self):
        return f'DetalleVenta #{self.id} (Venta {self.venta_id})'


class Factura(models.Model):
    """Comprobante o factura asociada a una venta."""

    numero = models.CharField(max_length=20, unique=True)
    fecha_emision = models.DateField()
    total = models.DecimalField(max_digits=12, decimal_places=2)
    formato = models.CharField(max_length=20, default='PDF')
    venta = models.OneToOneField(
        Venta,
        on_delete=models.CASCADE,
        db_column='venta_id',
        related_name='factura',
    )
    created_at = models.DateTimeField(auto_now_add=True, null=True)
    updated_at = models.DateTimeField(auto_now=True, null=True)

    class Meta:
        managed = False
        db_table = 'facturas'

    def __str__(self):
        return self.numero


class MovimientoInventario(models.Model):
    """Historial de entradas, salidas y ajustes de inventario."""

    TIPO_ENTRADA = 'entrada'
    TIPO_SALIDA = 'salida'
    TIPO_AJUSTE = 'ajuste'
    TIPO_CHOICES = [
        (TIPO_ENTRADA, 'Entrada'),
        (TIPO_SALIDA, 'Salida'),
        (TIPO_AJUSTE, 'Ajuste'),
    ]

    tipo_movimiento = models.CharField(max_length=7, choices=TIPO_CHOICES)
    cantidad = models.IntegerField()
    fecha = models.DateField()
    descripcion = models.TextField(null=True, blank=True)
    proveedor = models.CharField(max_length=100, null=True, blank=True)
    producto = models.ForeignKey(
        Producto,
        on_delete=models.CASCADE,
        db_column='producto_id',
        related_name='movimientos',
    )
    user = models.ForeignKey(
        Usuario,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        db_column='user_id',
        related_name='movimientos',
    )
    venta = models.ForeignKey(
        Venta,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        db_column='venta_id',
        related_name='movimientos',
    )
    created_at = models.DateTimeField(auto_now_add=True, null=True)
    updated_at = models.DateTimeField(auto_now=True, null=True)

    class Meta:
        managed = False
        db_table = 'movimiento_inventarios'

    def __str__(self):
        return f'{self.tipo_movimiento} ({self.cantidad}) - Producto {self.producto_id}'


class Configuracion(models.Model):
    """Parámetros clave-valor de configuración del negocio."""

    clave = models.CharField(max_length=80, unique=True)
    # Se usa db_column='valor' para evitar conflicto con el método de clase valor()
    valor_texto = models.TextField(db_column='valor', null=True, blank=True)
    descripcion = models.CharField(max_length=255, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, null=True)
    updated_at = models.DateTimeField(auto_now=True, null=True)

    class Meta:
        managed = False
        db_table = 'configuraciones'

    def __str__(self):
        return f'{self.clave}: {self.valor_texto}'

    @classmethod
    def valor(cls, clave: str, default=None):
        """Obtiene el valor de configuración usando caché de 60 minutos."""
        cache_key = f'config_{clave}'
        resultado = cache.get(cache_key)
        if resultado is None:
            resultado = (
                cls.objects.filter(clave=clave)
                .values_list('valor_texto', flat=True)
                .first()
            )
            if resultado is not None:
                cache.set(cache_key, resultado, 3600)
        return resultado if resultado is not None else default

    @classmethod
    def establecer(cls, clave: str, nuevo_valor) -> None:
        """Guarda o actualiza una clave y limpia su entrada en caché."""
        cls.objects.update_or_create(
            clave=clave,
            defaults={'valor_texto': nuevo_valor},
        )
        cache.delete(f'config_{clave}')
