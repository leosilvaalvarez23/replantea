import logging
from functools import wraps

from django.http import Http404
from django.shortcuts import redirect, render

log = logging.getLogger("portal")


def portal_login_required(view_func):
    """Decorador: exige empresa resuelta + sesión válida del comprador."""
    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        if not getattr(request, "empresa", None):
            raise Http404
        if not request.session.get("portal_empresa_id"):
            return redirect("cuentas:ingreso")
        # La sesión debe pertenecer a esta empresa (evita cross-empresa)
        if request.session["portal_empresa_id"] != request.empresa.pk:
            request.session.flush()
            return redirect("cuentas:ingreso")
        return view_func(request, *args, **kwargs)
    return wrapper


@portal_login_required
def tablero(request):
    documento = request.session["portal_documento"]
    nombre = request.session.get("portal_nombre", "")
    primer_nombre = nombre.split()[0].title() if nombre else ""

    from ingemax.cliente import ClienteIngemax, IngemaxError
    from ingemax.estado_cuenta import estados_del_cliente
    try:
        imx = ClienteIngemax(request.empresa)
        estados = estados_del_cliente(imx, documento)
    except IngemaxError as e:
        log.error("Error IngeMAX tablero [%s/%s]: %s", request.empresa.dominio, documento, e)
        return render(request, "portal/error.html", {"mensaje": "No fue posible cargar tu información. Intenta más tarde."})

    # Logos de proyectos — se piden en paralelo (cacheados 24 h)
    pids = list({ec.proyecto_id for ec in estados if ec.proyecto_id})
    logos_proyecto = {}
    if pids:
        from concurrent.futures import ThreadPoolExecutor
        def _logo(pid):
            try:
                b64 = imx.imagen_proyecto(pid)
                if b64:
                    return pid, b64 if b64.startswith("data:") else f"data:image/png;base64,{b64}"
            except IngemaxError:
                pass
            return pid, None
        with ThreadPoolExecutor(max_workers=len(pids)) as pool:
            for pid, src in pool.map(_logo, pids):
                if src:
                    logos_proyecto[pid] = src

    # KPI totales para la fila de resumen
    from decimal import Decimal
    D0 = Decimal("0")
    kpi_valor  = sum((ec.valor_venta        for ec in estados), D0)
    kpi_pagado = sum((ec.ci_pagada          for ec in estados), D0)
    kpi_mora   = sum((ec.total_a_pagar_hoy  for ec in estados), D0)

    return render(request, "portal/tablero.html", {
        "nombre": nombre,
        "primer_nombre": primer_nombre,
        "estados": estados,
        "logos_proyecto": logos_proyecto,
        "kpi_valor": kpi_valor,
        "kpi_pagado": kpi_pagado,
        "kpi_mora": kpi_mora,
    })


@portal_login_required
def actualizar(request):
    """Borra el caché de IngeMAX para el documento en sesión y redirige al tablero."""
    documento = request.session["portal_documento"]
    from ingemax.cliente import ClienteIngemax, IngemaxError
    try:
        ClienteIngemax(request.empresa).invalidar(documento)
    except IngemaxError:
        pass
    next_url = request.GET.get("next") or "portal:tablero"
    from django.urls import reverse, NoReverseMatch
    try:
        url = reverse(next_url)
    except NoReverseMatch:
        url = reverse("portal:tablero")
    return redirect(url)


@portal_login_required
def detalle(request, id_negocio: int):
    documento = request.session["portal_documento"]
    nombre = request.session.get("portal_nombre", "")
    primer_nombre = nombre.split()[0].title() if nombre else ""

    from ingemax.cliente import ClienteIngemax, IngemaxError
    from ingemax.estado_cuenta import estados_del_cliente
    try:
        imx = ClienteIngemax(request.empresa)
        estados = estados_del_cliente(imx, documento)
    except IngemaxError as e:
        log.error("Error IngeMAX detalle [%s/%s]: %s", request.empresa.dominio, documento, e)
        return render(request, "portal/error.html", {"mensaje": "No fue posible cargar tu información. Intenta más tarde."})

    # Verificar que el negocio pertenece al documento en sesión
    ec = next((e for e in estados if e.id_negocio == id_negocio), None)
    if not ec:
        raise Http404

    logo_proyecto = None
    if ec.proyecto_id:
        try:
            b64 = imx.imagen_proyecto(ec.proyecto_id)
            if b64:
                logo_proyecto = b64 if b64.startswith("data:") else f"data:image/png;base64,{b64}"
        except IngemaxError:
            pass

    # Solicitud de Replantea activa para este negocio (si existe)
    from django.utils import timezone as tz
    from solicitudes.models import Solicitud
    sol = Solicitud.objects.filter(
        id_venta=ec.id_negocio,
        estado="pendiente_firma",
        vence_en__gt=tz.now(),
    )
    if ec.proyecto_id:
        sol = sol.filter(proyecto__id_imx=ec.proyecto_id)
    token_replantea = sol.values_list("token_comprador", flat=True).first()

    return render(request, "portal/detalle.html", {
        "ec": ec,
        "nombre": nombre,
        "primer_nombre": primer_nombre,
        "logo_proyecto": logo_proyecto,
        "token_replantea": token_replantea,
    })
