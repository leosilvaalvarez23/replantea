"""API de recaudos de fiducia (/api/recaudos). Por ahora solo gerencia y administración."""
from typing import Optional

import httpx
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from ninja import File, Form, Router, Schema
from ninja.files import UploadedFile

from replantea.auth import solo_gerente

from . import servicios as sv
from .lectores import ArchivoInvalido
from .models import ArchivoFiducia, PagoFiducia

router = Router(tags=["recaudos"], auth=solo_gerente)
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


def _detalle(a: ArchivoFiducia) -> dict:
    return {**_resumen(a), "pagos": [_pago(p) for p in a.pagos.all()]}


@router.get("/archivos")
def listar(request):
    return [_resumen(a) for a in ArchivoFiducia.objects.select_related("subido_por", "generado_por")[:100]]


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
    a = get_object_or_404(ArchivoFiducia, id=archivo_id)
    _imx(sv.validar, a, forzar_indice=True)
    return _detalle(a)


@router.delete("/archivos/{archivo_id}")
def eliminar(request, archivo_id: int):
    a = get_object_or_404(ArchivoFiducia, id=archivo_id)
    if a.generado_en:
        raise sv.ErrorRecaudo("Ya se generó el Excel de carga de este archivo: no se puede eliminar.", 409)
    a.delete()
    return {"ok": True}


@router.get("/archivos/{archivo_id}/excel")
def excel(request, archivo_id: int, proyecto: int):
    """Excel de carga de UN proyecto de IngeMAX (cada proyecto se importa por separado)."""
    a = get_object_or_404(ArchivoFiducia, id=archivo_id)
    nombre, datos = sv.generar_excel(a, request.auth, proyecto)
    r = HttpResponse(datos, content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    r["Content-Disposition"] = f'attachment; filename="{nombre}"'
    r["Cache-Control"] = "no-store"
    return r


class PagoIn(Schema):
    decision: Optional[str] = None
    interes: Optional[float] = None
    concepto: Optional[str] = None
    proyecto_imx: Optional[int] = None
    id_venta: Optional[int] = None


@router.patch("/pagos/{pago_id}")
def cambiar_pago(request, pago_id: int, datos: PagoIn):
    p = get_object_or_404(PagoFiducia.objects.select_related("archivo"), id=pago_id)
    if datos.id_venta is not None:
        _imx(sv.elegir_negocio, p, datos.proyecto_imx, datos.id_venta)
    if datos.concepto is not None:
        _imx(sv.definir_concepto, p, datos.concepto)
    p.refresh_from_db()
    if datos.interes is not None:
        sv.corregir_interes(p, datos.interes)
    if datos.decision is not None:
        sv.decidir(p, datos.decision)
    return _detalle(p.archivo)
