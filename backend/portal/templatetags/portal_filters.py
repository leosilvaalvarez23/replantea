from django import template

register = template.Library()


@register.filter
def get_item(dictionary, key):
    """Accede a un dict por clave variable: {{ dict|get_item:variable }}"""
    return dictionary.get(key)


@register.filter
def cop(value):
    """Formato peso colombiano: $ 1.234.567"""
    try:
        v = int(round(float(str(value).replace(",", ""))))
        return f"${v:,}".replace(",", ".")
    except (TypeError, ValueError):
        return value


@register.filter
def estado_clase(estado):
    """Clase CSS Tailwind según el estado de una cuota."""
    return {
        "pagada": "text-gray-400",
        "parcial": "text-blue-600 font-medium",
        "vencida": "text-red-600 font-medium",
        "pendiente": "text-gray-700",
    }.get(estado, "text-gray-700")


@register.filter
def estado_label(estado):
    return {
        "pagada": "Pagada",
        "parcial": "Parcial",
        "vencida": "Vencida",
        "pendiente": "Pendiente",
    }.get(estado, estado)
