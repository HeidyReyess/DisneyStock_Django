from decimal import Decimal, InvalidOperation
from django import template

register = template.Library()


@register.filter(name='moneda_cop')
def moneda_cop(value):
    """Formatea un valor numérico sin decimales con separador de miles por punto."""
    if value is None or value == '':
        return '0'
    try:
        numero = int(round(Decimal(value)))
    except (InvalidOperation, TypeError, ValueError):
        return str(value)
    return f'{numero:,}'.replace(',', '.')
