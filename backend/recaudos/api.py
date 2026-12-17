"""API de recaudos de fiducia (/api/recaudos). Por ahora solo gerencia y administración."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from typing import Optional

import httpx
from django.conf import settings
from django.db.models import Count, Q
from django.db.models.functions import TruncDate
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from ninja import File, Form, Router, Schema
from ninja.files import UploadedFile

from replantea.auth import solo_gerente

from . import servicios as sv
from .lectores import ArchivoInvalido
from .models import ArchivoFiducia, EventoRecaudo, GeneracionExcel, PagoFiducia

router = Router(tags=["recaudos"], auth=solo_gerente)
_fondo = ThreadPoolExecutor(max_workers=1, thread_name_prefix="recaudos")
MAX_SUBIDA = 10 * 1024 * 1024


def _imx(fn, *args, **kw):
    """Ejecuta algo que consulta IngeMAX y traduce sus fallas a un mensaje claro."""
    try:
        return fn(*args, **kw)
    except (httpx.HTTPError, ValueError) as e:
        if isinstance(e, ValueError) and "IMX_TOKEN" not in str(e):
            raise
        raise sv.ErrorRecaudo("No pudimos consultar IngeMAX. Inténtalo de nuevo en unos minutos.", 502) from e


def _quien(u) -> str:
    return (u.get_full_name() or u.username) if u else ""


def _cuentas(a: ArchivoFiducia) -> dict:
    pagos = list(a.pagos.all())
    inc = [p for p in pagos if p.decision == PagoFiducia.INCLUIR]
    return {
        "pagos": len(pagos),
        "por_decidir": sum(p.decision == PagoFiducia.PENDIENTE for p in pagos),
        "incluidos": len(inc),
        "omitidos": sum(p.decision == PagoFiducia.OMITIR for p in pagos),
        "con_alertas": sum(bool(p.alertas) for p in pagos),
        "valor_incluido": float(sum((p.valor for p in inc), 0)),
        "interes_incluido": float(sum((p.interes for p in inc), 0)),
    }


def _resumen(a: ArchivoFiducia) -> dict:
    return {
        "id": a.id, "fiducia": a.fiducia, "fiducia_nombre": a.get_fiducia_display(), "nombre": a.nombre,
        "proyecto_fiducia": a.proyecto_fiducia,
        "fecha_archivo": a.fecha_archivo.isoformat() if a.fecha_archivo else None,
        "total_leido": float(a.total_leido),
        "total_archivo": float(a.total_archivo) if a.total_archivo is not None else None,
        "cuadra": None if a.total_archivo is None else a.total_archivo == a.total_leido,
        "avisos": a.avisos,
        "subido_por": _quien(a.subido_por), "subido_en": a.subido_en.isoformat(),
        "generado_por": _quien(a.generado_por), "generado_en": a.generado_en.isoformat() if a.generado_en else None,
        "proyectos": sv.proyectos_carga(a),
        "eliminado_en": a.eliminado_en.isoformat() if a.eliminado_en else None,
        "eliminado_por": _quien(a.eliminado_por),
        **_cuentas(a),
    }


def _pago(p: PagoFiducia) -> dict:
    return {
        "id": p.id, "fila": p.fila, "encargo": p.encargo, "documento": p.documento, "nombre": p.nombre,
        "fecha": p.fecha.isoformat(), "valor": float(p.valor), "codigo": p.codigo, "transaccion": p.transaccion,
        "nombre_estado": p.nombre_estado, "comprobante": p.comprobante, "concepto": p.concepto,
        "proyecto_imx": p.proyecto_imx, "proyecto_nombre": p.proyecto_nombre, "id_venta": p.id_venta,
        "inmueble": p.inmueble, "opciones": p.opciones,
        "interes_sugerido": float(p.interes_sugerido) if p.interes_sugerido is not None else None,
        "interes": float(p.interes), "interes_editado": p.interes_editado, "capital": float(p.capital),
        "alertas": p.alertas, "decision": p.decision,
        "puede_incluir": not (sv.bloqueantes(p) & sv.IMPIDEN_INCLUIR),
    }


def _generacion(g: GeneracionExcel) -> dict:
    return {"id": g.id, "proyecto_imx": g.proyecto_imx, "proyecto": g.proyecto_nombre, "version": g.version,
            "nombre_archivo": g.nombre_archivo, "pagos": g.pagos, "total": float(g.total),
            "intereses": float(g.intereses), "usuario": _quien(g.usuario), "fecha": g.fecha.isoformat()}


def _detalle(a: ArchivoFiducia) -> dict:
    return {**_resumen(a), "pagos": [_pago(p) for p in a.pagos.all()],
            "generaciones": [_generacion(g) for g in a.generaciones.select_related("usuario")]}


def _vivo(archivo_id: int) -> ArchivoFiducia:
    a = get_object_or_404(ArchivoFiducia, id=archivo_id)
    sv.exigir_vivo(a)
    return a


@router.get("/archivos")
def listar(request, eliminados: bool = False, subido: Optional[date] = None, pagos_del: Optional[date] = None):
    """Archivos subidos. `subido`: día de cargue (hora de Colombia); `pagos_del`: archivos
    cuya fecha, o la de alguno de sus pagos, es ese día."""
    if settings.RECAUDOS_PRECALENTAR:
        _fondo.submit(sv.calentar_indice)           # el índice de IngeMAX queda listo antes de subir
    qs = ArchivoFiducia.objects.select_related("subido_por", "generado_por", "eliminado_por")
    qs = qs.exclude(eliminado_en=None) if eliminados else qs.filter(eliminado_en=None)
    if subido:
        qs = qs.filter(subido_en__date=subido)
    if pagos_del:
        qs = qs.filter(Q(fecha_archivo=pagos_del) | Q(pagos__fecha=pagos_del)).distinct()
    return [_resumen(a) for a in qs[:100]]


@router.get("/dias")
def dias(request):
    """Días en que se subieron archivos (los más recientes primero), con cuántos y cuántos
    pagos quedan por decidir: para moverse por día de cargue."""
    filas = (ArchivoFiducia.objects.filter(eliminado_en=None)
             .annotate(dia=TruncDate("subido_en")).values("dia")
             .annotate(archivos=Count("id", distinct=True),
                       por_decidir=Count("pagos", filter=Q(pagos__decision=PagoFiducia.PENDIENTE)))
             .order_by("-dia")[:400])
    return [{"dia": f["dia"].isoformat(), "archivos": f["archivos"], "por_decidir": f["por_decidir"]} for f in filas]


@router.post("/archivos")
def subir(request, archivo: UploadedFile = File(...), confirmar: bool = Form(False)):
    if archivo.size > MAX_SUBIDA:
        raise sv.ErrorRecaudo("El archivo pesa más de 10 MB.", 413)
    try:
        a = _imx(sv.subir, archivo.read(), archivo.name, request.auth, confirmar)
    except ArchivoInvalido as e:
        raise sv.ErrorRecaudo(str(e), 422) from e
    return _detalle(a)


@router.get("/archivos/{archivo_id}")
def detalle(request, archivo_id: int):
    return _detalle(get_object_or_404(ArchivoFiducia, id=archivo_id))


@router.post("/archivos/{archivo_id}/validar")
def revalidar(request, archivo_id: int):
    a = _vivo(archivo_id)
    _imx(sv.validar, a, forzar_indice=True, usuario=request.auth)
    return _detalle(a)


@router.delete("/archivos/{archivo_id}")
def eliminar(request, archivo_id: int):
    """No borra: oculta el archivo y deja constancia en la bitácora."""
    sv.eliminar(get_object_or_404(ArchivoFiducia, id=archivo_id), request.auth)
    return {"ok": True}


def _xlsx(nombre: str, datos: bytes) -> HttpResponse:
    r = HttpResponse(datos, content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    r["Content-Disposition"] = f'attachment; filename="{nombre}"'
    r["Cache-Control"] = "no-store"
    return r


@router.get("/archivos/{archivo_id}/excel")
def excel(request, archivo_id: int, proyecto: int):
    """Genera una versión nueva del Excel de carga de UN proyecto de IngeMAX y la guarda."""
    a = get_object_or_404(ArchivoFiducia, id=archivo_id)
    return _xlsx(*sv.generar_excel(a, request.auth, proyecto))


@router.get("/generaciones/{generacion_id}/excel")
def excel_generado(request, generacion_id: int):
    """Descarga exactamente una versión ya generada."""
    g = get_object_or_404(GeneracionExcel.objects.select_related("archivo"), id=generacion_id)
    return _xlsx(*sv.descargar_generacion(g, request.auth))


@router.get("/archivos/{archivo_id}/bitacora")
def bitacora(request, archivo_id: int):
    a = get_object_or_404(ArchivoFiducia, id=archivo_id)
    eventos = EventoRecaudo.objects.filter(archivo=a).select_related("usuario", "pago")
    return [{"id": e.id, "fecha": e.fecha.isoformat(), "usuario": _quien(e.usuario), "accion": e.accion,
             "accion_texto": e.get_accion_display(), "antes": e.antes, "despues": e.despues, "detalle": e.detalle,
             "pago": {"id": e.pago.id, "encargo": e.pago.encargo, "nombre": e.pago.nombre, "valor": float(e.pago.valor),
                      "fecha": e.pago.fecha.isoformat()} if e.pago else None}
            for e in eventos]


class PagoIn(Schema):
    decision: Optional[str] = None
    interes: Optional[float] = None
    concepto: Optional[str] = None
    proyecto_imx: Optional[int] = None
    id_venta: Optional[int] = None


@router.patch("/pagos/{pago_id}")
def cambiar_pago(request, pago_id: int, datos: PagoIn):
    p = get_object_or_404(PagoFiducia.objects.select_related("archivo"), id=pago_id)
    sv.exigir_vivo(p.archivo)
    u = request.auth
    if datos.id_venta is not None:
        _imx(sv.elegir_negocio, p, datos.proyecto_imx, datos.id_venta, u)
    if datos.concepto is not None:
        _imx(sv.definir_concepto, p, datos.concepto, u)
    p.refresh_from_db()
    if datos.interes is not None:
        sv.corregir_interes(p, datos.interes, u)
    if datos.decision is not None:
        sv.decidir(p, datos.decision, u)
    return _detalle(p.archivo)
