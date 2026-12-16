"""Correos de la plataforma: HTML con la marca de la empresa + texto plano de respaldo.

Las plantillas están en templates/correo/. Cada correo sale como
multipart/alternative: los clientes que no muestran HTML usan el texto.
"""
from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string


def marca(empresa) -> dict:
    """Datos visuales de la empresa para las plantillas (sin empresa: valores neutros)."""
    if empresa is None:
        return {"nombre": settings.EMAIL_FROM_NAME, "color": "#243F4E", "logo_url": "", "url": "", "dominio": "",
                "correo_contacto": "", "telefono_contacto": ""}
    logo_url = f"{empresa.url}{empresa.logo.url}" if empresa.logo else ""
    return {
        "nombre": empresa.nombre,
        "color": empresa.color_primario or "#243F4E",
        "logo_url": logo_url,
        "url": empresa.url,
        "dominio": empresa.dominio,
        "correo_contacto": empresa.correo_contacto,
        "telefono_contacto": empresa.telefono_contacto,
    }


def empresa_de_replantea():
    """Empresa cuya marca llevan los correos de Replantea (aún no hay empresa por proyecto)."""
    from empresas.models import Empresa
    activas = Empresa.objects.filter(activa=True)
    if settings.EMPRESA_POR_DEFECTO:
        e = activas.filter(dominio=settings.EMPRESA_POR_DEFECTO).first()
        if e:
            return e
    return activas.order_by("-replantea_activo", "pk").first()


def _mensaje(asunto, plantilla, texto, contexto, para, empresa):
    ctx = {**contexto, "asunto": asunto, "marca": marca(empresa)}
    html = render_to_string(f"correo/{plantilla}.html", ctx)
    nombre = ctx["marca"]["nombre"] if empresa else settings.EMAIL_FROM_NAME
    remitente = f"{nombre} <{settings.EMAIL_FROM}>"
    m = EmailMultiAlternatives(asunto, texto, remitente, [para])
    m.attach_alternative(html, "text/html")
    return m


def codigo_portal(para, nombre, codigo, empresa, minutos):
    asunto = f"{codigo} es tu código de ingreso — {empresa.nombre}"
    texto = (
        f"Hola{' ' + nombre if nombre else ''},\n\n"
        f"Tu código de ingreso al portal de clientes es: {codigo}\n\n"
        f"Vence en {minutos} minutos. No lo compartas con nadie: {empresa.nombre} nunca te lo pedirá.\n"
        f"Si no fuiste tú, ignora este mensaje.\n\n{empresa.nombre}"
    )
    ctx = {"nombre": nombre, "codigo": codigo, "minutos": minutos,
           "preheader": f"Vence en {minutos} minutos. No lo compartas con nadie."}
    return _mensaje(asunto, "codigo_portal", texto, ctx, para, empresa)


def codigo_firma(para, nombre, codigo, minutos, proyecto="", inmueble="", empresa=None):
    asunto = f"{codigo} es tu código para firmar la propuesta de plan de pagos"
    firma = empresa.nombre if empresa else settings.EMAIL_FROM_NAME
    detalle = "".join(f"{k}: {v}\n" for k, v in (("Proyecto", proyecto), ("Inmueble", inmueble)) if v)
    texto = (
        f"Hola{' ' + nombre if nombre else ''},\n\n"
        f"Tu código para firmar electrónicamente la propuesta de nuevo plan de pagos es: {codigo}\n\n"
        f"{detalle + chr(10) if detalle else ''}"
        f"Vence en {minutos} minutos. No lo compartas con nadie.\n"
        f"Si no lo pediste, ignora este mensaje.\n\n{firma}"
    )
    ctx = {"nombre": nombre, "codigo": codigo, "minutos": minutos, "proyecto": proyecto, "inmueble": inmueble,
           "preheader": f"Firma electrónica de tu nuevo plan de pagos. Vence en {minutos} minutos."}
    return _mensaje(asunto, "codigo_firma", texto, ctx, para, empresa)
