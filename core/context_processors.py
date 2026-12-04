from django.db.models import F

from .models import Inventario, Producto


def alertas_stock(request):
    """Comparte el contador de alertas de stock bajo con las plantillas autenticadas."""
    if not hasattr(request, 'user') or not request.user.is_authenticated:
        return {'alertas_stock': 0}

    try:
        total = Inventario.objects.filter(
            producto__estado=Producto.ESTADO_ACTIVO,
            stock_minimo__gt=0,
            cantidad_stock__lte=F('stock_minimo'),
        ).count()
    except Exception:
        total = 0

    return {'alertas_stock': total}
