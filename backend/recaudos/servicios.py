"""Cruce de los pagos de la fiducia con IngeMAX, alertas, intereses y archivo de carga.

Reglas (definidas con VyP):
- El pago se vincula con el negocio SOLO por el número de encargo.
- Todo caso dudoso queda "por decidir": el sistema nunca descarta ni incluye solo.
- El interés de cada pago es una sugerencia (tasa y días de gracia del proyecto);
  el gerente puede corregirlo antes de generar el Excel.
- Un pago con intereses sale en dos líneas con el mismo comprobante: capital
  (concepto de la fiducia) e "Intereses".
"""
from __future__ import annotations

import hashlib
import io
import re
import unicodedata
from collections import defaultdict
from decimal import ROUND_HALF_UP, Decimal

from django.core.cache import cache
from django.db import transaction
from django.utils import timezone

import imx_client as imx
from engine.engine import liquidacion
from proyectos.models import ProyectoConfig

from .lectores import Lectura, leer, normalizar_encargo
from .models import ArchivoFiducia, ConceptoFiducia, PagoFiducia

CONCEPTO_INTERESES = "Intereses"
CLAVE_INDICE = "recaudos:indice_encargos"
INDICE_SEGUNDOS = 60 * 60
COLUMNAS = ["Número Encargo", "Cliente", "Nombre Cliente", "Valor", "Transacción", "Estado",
            "Nombre Estado", "Fecha", "Comprobante", "Concepto"]

TEXTOS = {
    "sin_negocio": "El encargo no existe en ningún negocio de IngeMAX. Corrígelo en IngeMAX y vuelve a validar, u omite el pago.",
    "varios_negocios": "El encargo aparece en varios negocios de IngeMAX: elige a cuál corresponde.",
    "ya_en_ingemax": "IngeMAX ya tiene un pago de este negocio el mismo día y por el mismo valor. ¿Es el mismo pago o un segundo pago real?",
    "ya_cargado": "Este pago ya venía en otro archivo subido antes ({archivo}).",
    "repetido_archivo": "El archivo trae otro pago igual (mismo encargo, fecha y valor).",
    "sin_concepto": "El código de transacción {codigo} ({transaccion}) no tiene concepto: escribe con qué concepto sale.",
    "sin_tasas": "El proyecto no tiene tasas configuradas en Replantea: no hay interés sugerido.",
}
# Alertas que exigen una decisión del usuario antes de generar el Excel
BLOQUEAN = {"sin_negocio", "varios_negocios", "ya_en_ingemax", "ya_cargado", "sin_concepto",
            "estado", "transaccion", "valor"}
# Con estas el pago no puede incluirse hasta resolverlas
IMPIDEN_INCLUIR = {"sin_negocio", "varios_negocios", "sin_concepto", "valor"}


class ErrorRecaudo(Exception):
    def __init__(self, mensaje: str, status: int = 400, **extra):
        super().__init__(mensaje)
        self.mensaje, self.status, self.extra = mensaje, status, extra


def huella(contenido: bytes) -> str:
    return hashlib.sha256(contenido).hexdigest()


def _pesos(v) -> Decimal:
    return Decimal(str(v)).quantize(Decimal("1"), rounding=ROUND_HALF_UP)


# ---------------------------------------------------------------------------
# IngeMAX: índice encargo -> negocio(s)
# ---------------------------------------------------------------------------

def _indice(forzar: bool = False) -> dict:
    """{encargo normalizado: [[proyecto_id, id_venta], ...]} de todos los proyectos (en caché 1 h)."""
    idx = None if forzar else cache.get(CLAVE_INDICE)
    if idx is None:
        idx = {}
        for p in imx.fetch_proyectos():
            pid = p.get("id")
            for n in imx.fetch_negocios(pid):
                e = normalizar_encargo(n.get("encargo_fiduciario"))
                if e:
                    idx.setdefault(e, []).append([pid, n.get("id_venta")])
        cache.set(CLAVE_INDICE, idx, INDICE_SEGUNDOS)
    return idx


class _Negocios:
    """Negocios de IngeMAX necesarios para un archivo (un llamado por proyecto)."""

    def __init__(self):
        self._por_proyecto: dict = {}
        self.nombres = {}

    def proyecto(self, pid):
        if pid not in self._por_proyecto:
            self._por_proyecto[pid] = {n.get("id_venta"): n for n in imx.fetch_negocios(pid)}
        return self._por_proyecto[pid]

    def negocio(self, pid, id_venta):
        return self.proyecto(pid).get(id_venta)


def _buscar(encargos: set, forzar: bool = False) -> dict:
    idx = _indice(forzar)
    if not forzar and any(e not in idx for e in encargos):
        idx = _indice(forzar=True)        # quizá es un negocio nuevo: se refresca una vez
    return {e: idx.get(e, []) for e in encargos}


# ---------------------------------------------------------------------------
# Interés sugerido
# ---------------------------------------------------------------------------

def interes_sugerido(negocio: dict, cfg: ProyectoConfig, fecha: str, valores_mismo_dia: list,
                     pagos_previos: list) -> list:
    """Interés de mora que cubre cada pago del mismo negocio y el mismo día.

    Usa el motor (interés simple sobre el capital vencido, tasa de atraso y días de
    gracia del proyecto) con lo que IngeMAX tiene registrado ANTES de ese día más los
    pagos anteriores del archivo. Los pagos del día se aplican en orden: primero a
    intereses y el resto a capital. Devuelve un interés por cada valor.
    """
    pact = [{"fecha": c["fecha_pp"], "valor": float(c["valor"])} for c in negocio.get("plan_pagos") or []]
    rec = [{"fecha": r["fecha"], "valor": float(r["valor"])}
           for r in negocio.get("recaudo") or [] if str(r.get("fecha")) < fecha]
    rec += pagos_previos
    total_dia = sum(valores_mismo_dia)
    filas = liquidacion(pact, rec + [{"fecha": fecha, "valor": total_dia}], 0.0, cfg.tasa_cliente,
                        cfg.dias_gracia).filas
    k = max(i for i, f in enumerate(filas) if f.fecha == fecha)
    deuda = max(filas[k - 1].I + filas[k].H, 0.0) if k > 0 else 0.0
    out = []
    for v in valores_mismo_dia:
        i = min(v, deuda)
        out.append(i)
        deuda -= i
    return out


# ---------------------------------------------------------------------------
# Subida y validación
# ---------------------------------------------------------------------------

def _repetido(contenido: bytes, lect: Lectura):
    h = huella(contenido)
    previo = (ArchivoFiducia.objects.filter(sha256=h).first()
              or ArchivoFiducia.objects.filter(nombre=lect.nombre_archivo).first())
    return h, previo


@transaction.atomic
def subir(contenido: bytes, nombre: str, usuario, confirmar: bool = False) -> ArchivoFiducia:
    lect = leer(contenido, nombre)
    if not lect.movimientos:
        raise ErrorRecaudo("El archivo no trae pagos de clientes.", 422)
    h, previo = _repetido(contenido, lect)
    if previo and not confirmar:
        quien = previo.subido_por.get_full_name() or previo.subido_por.username
        raise ErrorRecaudo(
            f"Este archivo ya se subió el {timezone.localtime(previo.subido_en):%d/%m/%Y %H:%M} por {quien}. "
            "¿Quieres subirlo de nuevo?", 409, archivo_id=previo.id)
    a = ArchivoFiducia.objects.create(
        fiducia=lect.fiducia, nombre=lect.nombre_archivo, sha256=h, proyecto_fiducia=lect.proyecto,
        fecha_archivo=lect.fecha_archivo, total_leido=lect.total_leido, total_archivo=lect.total_archivo,
        avisos=lect.avisos, subido_por=usuario,
    )
    PagoFiducia.objects.bulk_create([
        PagoFiducia(archivo=a, fila=m.fila, encargo=m.encargo, documento=m.documento, nombre=m.nombre,
                    fecha=m.fecha, valor=m.valor, codigo=m.codigo, transaccion=m.transaccion,
                    estado=m.estado, nombre_estado=m.nombre_estado, comprobante=m.comprobante,
                    alertas=[{"codigo": c, "texto": t, "bloquea": c in BLOQUEAN} for c, t in m.alertas])
        for m in lect.movimientos
    ])
    validar(a)
    return a


def validar(a: ArchivoFiducia, forzar_indice: bool = False) -> None:
    """Cruza cada pago con IngeMAX y recalcula alertas e interés sugerido.

    Conserva lo que el usuario ya decidió (negocio elegido, interés corregido y la
    decisión, si el pago sigue teniendo las mismas alertas que bloquean).
    """
    pagos = list(a.pagos.all())
    conceptos = {c.codigo: c.concepto for c in ConceptoFiducia.objects.filter(fiducia=a.fiducia)}
    encontrados = _buscar({normalizar_encargo(p.encargo) for p in pagos}, forzar_indice)
    negs = _Negocios()
    cfgs = {c.id_imx: c for c in ProyectoConfig.objects.exclude(id_imx=None)}

    # pagos iguales dentro del archivo
    claves = defaultdict(int)
    for p in pagos:
        claves[(normalizar_encargo(p.encargo), p.fecha, p.valor)] += 1

    for p in pagos:
        propias = [x for x in p.alertas if x["codigo"] in ("estado", "transaccion", "valor")]
        alertas = list(propias)
        e = normalizar_encargo(p.encargo)
        hits = encontrados.get(e, [])
        p.opciones = []
        if p.id_venta and [p.proyecto_imx, p.id_venta] not in hits:
            p.proyecto_imx = p.id_venta = None            # el negocio elegido ya no tiene ese encargo
        if not hits:
            p.proyecto_imx = p.id_venta = None
            p.proyecto_nombre = p.inmueble = ""
            alertas.append("sin_negocio")
        elif len(hits) == 1:
            p.proyecto_imx, p.id_venta = hits[0]
        else:
            p.opciones = []
            for pid, vid in hits:
                n = negs.negocio(pid, vid) or {}
                p.opciones.append({"proyecto_imx": pid, "id_venta": vid, "inmueble": n.get("inmueble", ""),
                                   "proyecto": n.get("proyecto_negocio", ""), "estado": n.get("estado_negocio", "")})
            if not p.id_venta:
                alertas.append("varios_negocios")

        if p.id_venta:
            n = negs.negocio(p.proyecto_imx, p.id_venta) or {}
            p.inmueble = str(n.get("inmueble") or "")
            p.proyecto_nombre = str(n.get("proyecto_negocio") or "")
            f = p.fecha.isoformat()
            del_dia = [float(r.get("valor") or 0) for r in n.get("recaudo") or [] if str(r.get("fecha")) == f]
            if del_dia and (any(abs(v - float(p.valor)) < 1 for v in del_dia) or abs(sum(del_dia) - float(p.valor)) < 1):
                alertas.append("ya_en_ingemax")
        if claves[(e, p.fecha, p.valor)] > 1:
            alertas.append("repetido_archivo")
        otro = _cargado_antes(a, p)
        if otro:
            alertas.append(("ya_cargado", otro))
        p.concepto = conceptos.get(p.codigo, "")
        if not p.concepto:
            alertas.append("sin_concepto")
        p.alertas = [_alerta(x, p) for x in alertas]

    _intereses(pagos, negs, cfgs)

    for p in pagos:
        b = bloqueantes(p)
        if not b:
            if p.decision == PagoFiducia.PENDIENTE:
                p.decision = PagoFiducia.INCLUIR
        elif p.decision == PagoFiducia.INCLUIR and (b & IMPIDEN_INCLUIR or not b <= set(p.confirmadas)):
            p.decision = PagoFiducia.PENDIENTE     # hay una alerta que el usuario no ha visto
        p.save()


def _alerta(x, p) -> dict:
    if isinstance(x, dict):
        return x
    if isinstance(x, tuple):
        codigo, otro = x
        return {"codigo": codigo, "texto": TEXTOS[codigo].format(archivo=otro), "bloquea": True}
    return {"codigo": x, "texto": TEXTOS[x].format(codigo=p.codigo, transaccion=p.transaccion),
            "bloquea": x in BLOQUEAN}


def _cargado_antes(a: ArchivoFiducia, p: PagoFiducia) -> str | None:
    """Nombre del archivo anterior que ya traía este pago (y no se omitió)."""
    qs = PagoFiducia.objects.exclude(archivo=a).exclude(decision=PagoFiducia.OMITIR).filter(
        archivo__subido_en__lt=a.subido_en if a.subido_en else timezone.now())
    if a.fiducia == "alianza" and p.comprobante:
        qs = qs.filter(archivo__fiducia="alianza", comprobante=p.comprobante)
    else:
        qs = qs.filter(encargo=p.encargo, fecha=p.fecha, valor=p.valor)
    otro = qs.select_related("archivo").first()
    return otro.archivo.nombre if otro else None


def _intereses(pagos, negs: _Negocios, cfgs: dict) -> None:
    """Interés sugerido de cada pago con negocio. Respeta el interés corregido a mano."""
    grupos = defaultdict(list)
    for p in pagos:
        if p.id_venta:
            grupos[(p.proyecto_imx, p.id_venta)].append(p)
    for (pid, vid), lista in grupos.items():
        cfg = cfgs.get(pid)
        n = negs.negocio(pid, vid) or {}
        lista.sort(key=lambda x: (x.fecha, x.fila))
        if not cfg or not n:
            for p in lista:
                p.interes_sugerido = None
                if not p.interes_editado:
                    p.interes = Decimal(0)
                if not cfg:
                    p.alertas.append(_alerta("sin_tasas", p))
            continue
        previos = []
        por_dia = defaultdict(list)
        for p in lista:
            por_dia[p.fecha].append(p)
        for fecha in sorted(por_dia):
            del_dia = por_dia[fecha]
            sug = interes_sugerido(n, cfg, fecha.isoformat(), [float(p.valor) for p in del_dia], list(previos))
            for p, s in zip(del_dia, sug):
                p.interes_sugerido = _pesos(s)
                if not p.interes_editado:
                    p.interes = p.interes_sugerido
            previos += [{"fecha": fecha.isoformat(), "valor": float(p.valor)} for p in del_dia]
    for p in pagos:
        if not p.id_venta:
            p.interes_sugerido = None
            if not p.interes_editado:
                p.interes = Decimal(0)
        p.interes = min(max(p.interes, Decimal(0)), p.valor)


# ---------------------------------------------------------------------------
# Cambios del usuario
# ---------------------------------------------------------------------------

def bloqueantes(p: PagoFiducia) -> set:
    return {x["codigo"] for x in p.alertas if x.get("bloquea")}


def decidir(p: PagoFiducia, decision: str) -> None:
    if decision not in (PagoFiducia.INCLUIR, PagoFiducia.OMITIR):
        raise ErrorRecaudo("La decisión debe ser incluir u omitir.", 422)
    impide = bloqueantes(p) & IMPIDEN_INCLUIR
    if decision == PagoFiducia.INCLUIR and impide:
        textos = {"sin_negocio": "el encargo no tiene negocio en IngeMAX",
                  "varios_negocios": "primero elige el negocio",
                  "sin_concepto": "primero define el concepto",
                  "valor": "el valor no es válido"}
        raise ErrorRecaudo("No se puede incluir: " + "; ".join(textos[c] for c in sorted(impide)) + ".", 409)
    p.decision = decision
    p.confirmadas = sorted(bloqueantes(p)) if decision == PagoFiducia.INCLUIR else []
    p.save(update_fields=["decision", "confirmadas"])


def corregir_interes(p: PagoFiducia, interes) -> None:
    v = Decimal(str(interes)).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    if v < 0 or v > p.valor:
        raise ErrorRecaudo("El interés debe estar entre 0 y el valor del pago.", 422)
    p.interes = v
    p.interes_editado = p.interes_sugerido is None or v != p.interes_sugerido
    p.save(update_fields=["interes", "interes_editado"])


def elegir_negocio(p: PagoFiducia, proyecto_imx: int, id_venta: int) -> None:
    if not any(o["proyecto_imx"] == proyecto_imx and o["id_venta"] == id_venta for o in p.opciones):
        raise ErrorRecaudo("Ese negocio no tiene este encargo.", 422)
    p.proyecto_imx, p.id_venta = proyecto_imx, id_venta
    p.save(update_fields=["proyecto_imx", "id_venta"])
    validar(p.archivo)


def definir_concepto(p: PagoFiducia, concepto: str) -> None:
    """Guarda el concepto del código de transacción (para este y los próximos archivos)."""
    concepto = " ".join((concepto or "").split())
    if not concepto or len(concepto) > 100:
        raise ErrorRecaudo("Escribe el concepto (máximo 100 caracteres).", 422)
    ConceptoFiducia.objects.update_or_create(fiducia=p.archivo.fiducia, codigo=p.codigo,
                                             defaults={"concepto": concepto})
    validar(p.archivo)


# ---------------------------------------------------------------------------
# Excel de carga para IngeMAX
# ---------------------------------------------------------------------------

def proyectos_carga(a: ArchivoFiducia) -> list:
    """Proyectos de IngeMAX con pagos incluidos: cada uno se carga con su propio Excel."""
    grupos: dict = {}
    for p in a.pagos.filter(decision=PagoFiducia.INCLUIR).order_by("fila"):
        g = grupos.setdefault(p.proyecto_imx, {"proyecto_imx": p.proyecto_imx, "nombre": p.proyecto_nombre,
                                               "pagos": 0, "valor": Decimal(0), "interes": Decimal(0)})
        g["pagos"] += 1
        g["valor"] += p.valor
        g["interes"] += p.interes
        g["nombre"] = g["nombre"] or p.proyecto_nombre
    out = []
    for g in grupos.values():
        gen = (a.generados or {}).get(str(g["proyecto_imx"]))
        out.append({**g, "valor": float(g["valor"]), "interes": float(g["interes"]),
                    "generado_en": gen and gen["en"], "generado_por": gen and gen["por"]})
    return sorted(out, key=lambda g: g["nombre"])


def lineas_carga(a: ArchivoFiducia, proyecto_imx: int) -> list:
    """Filas del Excel de un proyecto: por cada pago incluido, capital y (si hay) intereses."""
    out = []
    for p in a.pagos.filter(decision=PagoFiducia.INCLUIR, proyecto_imx=proyecto_imx).order_by("fila"):
        comunes = dict(encargo=p.encargo, documento=p.documento, nombre=p.nombre, transaccion=p.codigo,
                       estado=p.estado, nombre_estado=p.nombre_estado, fecha=p.fecha, comprobante=p.comprobante)
        if p.capital > 0:
            out.append({**comunes, "valor": p.capital, "concepto": p.concepto})
        if p.interes > 0:
            out.append({**comunes, "valor": p.interes, "concepto": CONCEPTO_INTERESES})
    return out


def generar_excel(a: ArchivoFiducia, usuario, proyecto_imx: int) -> tuple[str, bytes]:
    import openpyxl
    from openpyxl.styles import Font

    pend = a.pagos.filter(decision=PagoFiducia.PENDIENTE).count()
    if pend:
        raise ErrorRecaudo(f"Faltan {pend} pago{'s' if pend != 1 else ''} por decidir.", 409)
    lineas = lineas_carga(a, proyecto_imx)
    if not lineas:
        raise ErrorRecaudo("No hay pagos incluidos de ese proyecto para cargar.", 409)
    nombre_proy = a.pagos.filter(proyecto_imx=proyecto_imx).values_list("proyecto_nombre", flat=True).first() or ""

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Pagos"
    ws.append(COLUMNAS)
    for c in ws[1]:
        c.font = Font(bold=True)
    for l in lineas:
        ws.append([l["encargo"], l["documento"], l["nombre"], float(l["valor"]), l["transaccion"],
                   l["estado"], l["nombre_estado"], l["fecha"], l["comprobante"], l["concepto"]])
    for fila in ws.iter_rows(min_row=2):
        for j in (0, 1, 4, 8):
            fila[j].number_format = "@"
        fila[3].number_format = "#,##0.00"
        fila[7].number_format = "dd/mm/yyyy"
    for letra, ancho in zip("ABCDEFGHIJ", (20, 14, 34, 16, 12, 8, 14, 12, 18, 20)):
        ws.column_dimensions[letra].width = ancho
    buf = io.BytesIO()
    wb.save(buf)

    a.generado_por, a.generado_en = usuario, timezone.now()
    a.generados = {**(a.generados or {}), str(proyecto_imx): {
        "por": usuario.get_full_name() or usuario.username, "en": a.generado_en.isoformat()}}
    a.save(update_fields=["generado_por", "generado_en", "generados"])
    base = a.nombre.rsplit(".", 1)[0]
    proy = re.sub(r"[^A-Za-z0-9]+", "_", unicodedata.normalize("NFKD", nombre_proy).encode("ascii", "ignore").decode()).strip("_")
    return f"{base}_{proy or proyecto_imx}_PAGOS.xlsx", buf.getvalue()
