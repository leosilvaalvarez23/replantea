import hashlib
import logging
import secrets
from datetime import timedelta

from django.conf import settings
from django.contrib import messages
from django.core.mail import send_mail
from django.http import Http404, HttpResponse
from django.shortcuts import redirect, render
from django.utils.timezone import now
from django.views.decorators.http import require_POST

from .models import CodigoAcceso

log = logging.getLogger("portal")


# ── Utilidades ────────────────────────────────────────────────────────────────

def _ip(request) -> str | None:
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "")
    return forwarded.split(",")[0].strip() or request.META.get("REMOTE_ADDR") or None


def _generar_codigo() -> str:
    return str(secrets.randbelow(1_000_000)).zfill(6)


def _hash(codigo: str) -> str:
    return hashlib.sha256(codigo.encode()).hexdigest()


def _enmascarar_correo(correo: str) -> str:
    if "@" not in correo:
        return correo
    local, dominio = correo.rsplit("@", 1)
    mascara = local[0] + "*" * min(5, max(1, len(local) - 1))
    return f"{mascara}@{dominio}"


def _envios_en_ultima_hora(empresa, documento: str) -> int:
    hace_una_hora = now() - timedelta(hours=1)
    return CodigoAcceso.objects.filter(
        empresa=empresa, documento=documento, creado__gte=hace_una_hora
    ).count()


def _enviar_codigo(correo: str, nombre: str, codigo: str, empresa):
    asunto = f"Tu código de ingreso — {empresa.nombre}"
    cuerpo = (
        f"Hola{' ' + nombre if nombre else ''},\n\n"
        f"Tu código de ingreso al portal es:\n\n    {codigo}\n\n"
        f"Válido por {settings.CODIGO_MINUTOS_VIGENCIA} minutos. "
        f"No lo compartas con nadie.\n\n{empresa.nombre}"
    )
    from correo.envio import en_segundo_plano

    def enviar():
        try:
            send_mail(asunto, cuerpo, settings.DEFAULT_FROM_EMAIL, [correo], fail_silently=True)
        except Exception as e:
            log.error("Error al enviar código [%s]: %s", empresa.dominio, e)

    en_segundo_plano(enviar)       # el cliente no espera al servidor de correo


# ── Vistas ────────────────────────────────────────────────────────────────────

def ingreso(request):
    """Paso 1: el comprador ingresa su número de documento."""
    if not request.empresa:
        raise Http404

    if request.method == "POST":
        documento = request.POST.get("documento", "").strip()

        if _envios_en_ultima_hora(request.empresa, documento) >= settings.CODIGO_MAX_ENVIOS_HORA:
            messages.warning(request, "Demasiados intentos. Espera una hora e inténtalo de nuevo.")
            return render(request, "cuentas/ingreso.html", {"documento": documento})

        from ingemax.cliente import ClienteIngemax, IngemaxError
        try:
            cliente_data = ClienteIngemax(request.empresa).cliente(documento)
        except IngemaxError:
            messages.error(request, "No fue posible consultar el sistema. Intenta más tarde.")
            return render(request, "cuentas/ingreso.html", {"documento": documento})

        correo_mascara = ""
        if cliente_data and cliente_data.get("correo"):
            correo = cliente_data["correo"]
            nombre = cliente_data.get("nombre", "")
            codigo = _generar_codigo()
            expira = now() + timedelta(minutes=settings.CODIGO_MINUTOS_VIGENCIA)

            CodigoAcceso.objects.create(
                empresa=request.empresa,
                documento=documento,
                codigo_hash=_hash(codigo),
                correo=correo,
                expira=expira,
                ip=_ip(request),
            )
            _enviar_codigo(correo, nombre, codigo, request.empresa)
            correo_mascara = _enmascarar_correo(correo)

            if settings.OTP_MOSTRAR:
                messages.info(request, f"[DEV] Código: {codigo}")

        # Mensaje genérico para no revelar si el documento existe
        if not correo_mascara:
            messages.info(
                request,
                "Si tu documento está registrado, te enviamos un código a tu correo.",
            )

        request.session["portal_documento"] = documento
        request.session["portal_correo_mascara"] = correo_mascara
        return redirect("cuentas:codigo")

    return render(request, "cuentas/ingreso.html")


def codigo(request):
    """Paso 2: el comprador ingresa el código de 6 dígitos."""
    if not request.empresa:
        raise Http404

    documento = request.session.get("portal_documento")
    if not documento:
        return redirect("cuentas:ingreso")

    correo_mascara = request.session.get("portal_correo_mascara", "")

    if request.method == "POST":
        codigo_ingresado = request.POST.get("codigo", "").strip()
        ahora = now()

        registro = (
            CodigoAcceso.objects.filter(
                empresa=request.empresa,
                documento=documento,
                usado=False,
                expira__gt=ahora,
            )
            .order_by("-creado")
            .first()
        )

        if not registro:
            messages.error(request, "El código expiró o ya fue usado. Solicita uno nuevo.")
            return redirect("cuentas:ingreso")

        if registro.intentos >= settings.CODIGO_MAX_INTENTOS:
            registro.usado = True
            registro.save(update_fields=["usado"])
            messages.error(request, "Demasiados intentos. Solicita un nuevo código.")
            return redirect("cuentas:ingreso")

        if registro.codigo_hash != _hash(codigo_ingresado):
            registro.intentos += 1
            registro.save(update_fields=["intentos"])
            restantes = settings.CODIGO_MAX_INTENTOS - registro.intentos
            messages.error(request, f"Código incorrecto. {restantes} intento(s) restante(s).")
            return render(request, "cuentas/codigo.html", {"correo_mascara": correo_mascara})

        # ✓ Código válido
        registro.usado = True
        registro.save(update_fields=["usado"])

        from ingemax.cliente import ClienteIngemax, IngemaxError
        try:
            cliente_data = ClienteIngemax(request.empresa).cliente(documento)
            nombre = (cliente_data or {}).get("nombre", "")
        except IngemaxError:
            nombre = ""

        request.session["portal_empresa_id"] = request.empresa.pk
        request.session["portal_documento"] = documento
        request.session["portal_nombre"] = nombre
        request.session.pop("portal_correo_mascara", None)

        return redirect("portal:tablero")

    return render(request, "cuentas/codigo.html", {"correo_mascara": correo_mascara})


@require_POST
def reenviar(request):
    """HTMX: reenvía el código sin recargar la página."""
    if not request.empresa:
        return HttpResponse('<span class="text-red-600">Portal no encontrado.</span>')

    documento = request.session.get("portal_documento")
    if not documento:
        return HttpResponse('<a href="/ingresar/" class="underline">Volver al inicio</a>')

    if _envios_en_ultima_hora(request.empresa, documento) >= settings.CODIGO_MAX_ENVIOS_HORA:
        return HttpResponse('<span class="text-orange-600">Espera unos minutos para solicitar otro código.</span>')

    from ingemax.cliente import ClienteIngemax, IngemaxError
    try:
        cliente_data = ClienteIngemax(request.empresa).cliente(documento)
    except IngemaxError:
        return HttpResponse('<span class="text-red-600">Error al consultar. Intenta más tarde.</span>')

    if cliente_data and cliente_data.get("correo"):
        correo = cliente_data["correo"]
        nombre = cliente_data.get("nombre", "")
        codigo = _generar_codigo()
        expira = now() + timedelta(minutes=settings.CODIGO_MINUTOS_VIGENCIA)
        CodigoAcceso.objects.create(
            empresa=request.empresa,
            documento=documento,
            codigo_hash=_hash(codigo),
            correo=correo,
            expira=expira,
            ip=_ip(request),
        )
        _enviar_codigo(correo, nombre, codigo, request.empresa)

        if settings.OTP_MOSTRAR:
            return HttpResponse(f'<span class="text-green-600">Código reenviado. [DEV] {codigo}</span>')

    return HttpResponse('<span class="text-green-600">Código reenviado (si el documento está registrado).</span>')


@require_POST
def salir(request):
    if not request.empresa:
        raise Http404
    request.session.flush()
    return redirect("cuentas:ingreso")
