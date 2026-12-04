"""Filtros de plantilla para mostrar valores de forma consistente en toda la app."""
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from django import template

register = template.Library()


@register.filter
def moneda(valor, decimales=2):
    """Formatea un número como pesos colombianos: 1072016.86 -> $1.072.016,86.

    Se hace a mano (en vez de depender del locale del servidor) para que el
    formato sea el mismo en Windows, Linux y en el JavaScript del navegador.
    """
    try:
        numero = Decimal(str(valor if valor not in (None, '') else 0))
    except (InvalidOperation, ValueError, TypeError):
        return valor
    decimales = int(decimales)
    numero = numero.quantize(Decimal(1).scaleb(-decimales), rounding=ROUND_HALF_UP)
    signo = '-' if numero < 0 else ''
    entero, _, fraccion = f'{abs(numero):.{decimales}f}'.partition('.')
    entero = f'{int(entero):,}'.replace(',', '.')
    return f'{signo}${entero},{fraccion}' if decimales else f'{signo}${entero}'
