from django import template

register = template.Library()


@register.filter
def get_item(dictionary, key):
    """Accede a un dict por clave variable: {{ dict|get_item:variable }}"""
    return dictionary.get(key)


@register.filter
def fecha_corta(value):
    """31 dic. 2026 — formato colombiano compacto."""
    if not value:
        return ""
    meses = ["ene.","feb.","mar.","abr.","may.","jun.",
             "jul.","ago.","sep.","oct.","nov.","dic."]
    try:
        return f"{value.day} {meses[value.month - 1]} {value.year}"
    except (AttributeError, IndexError):
        return str(value)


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
        "parcial": "text-amber-700 font-medium",
        "vencida": "text-red-600 font-medium",
        "pendiente": "text-gray-700",
    }.get(estado, "text-gray-700")


@register.filter
def fila_bg(cuota, estado):
    """Fondo de fila según estado y si se pagó con mora."""
    if estado == "pagada":
        return "bg-emerald-50" if not cuota.int_mora else "bg-amber-50"
    if estado in ("parcial", ):
        return "bg-amber-50"
    if estado == "vencida":
        return "bg-red-50"
    return ""


@register.filter
def estado_label(estado):
    return {
        "pagada": "Pagada",
        "parcial": "Parcial",
        "vencida": "Vencida",
        "pendiente": "Pendiente",
    }.get(estado, estado)


@register.filter
def fecha_larga(value):
    """31 de agosto de 2027 — formato largo en español."""
    if not value:
        return "Por definir"
    meses = ["enero","febrero","marzo","abril","mayo","junio",
             "julio","agosto","septiembre","octubre","noviembre","diciembre"]
    try:
        return f"{value.day} de {meses[value.month - 1]} de {value.year}"
    except (AttributeError, IndexError):
        return str(value)
