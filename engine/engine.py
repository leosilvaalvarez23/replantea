"""Motor de cálculo — Replantea.
Fechas como 'YYYY-MM-DD'. Montos en COP.
Traducción fiel de engine.js.
"""
from __future__ import annotations

import calendar
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Iterable, Sequence


# ---------------------------------------------------------------------------
# Tipos
# ---------------------------------------------------------------------------

@dataclass
class Pago:
    fecha: str
    valor: float
    concepto: str = ""


@dataclass
class FilaTimeline:
    fecha: str
    D: float = 0.0  # demanda (plan pactado)
    F: float = 0.0  # flujo (pagos reales)
    H: float = 0.0  # interés generado en el período
    I: float = 0.0  # saldo de interés acumulado
    J: float = 0.0  # saldo de capital
    H_calc: float = 0.0     # interés calculado antes de aplicar exclusiones
    excluido: bool = False  # el asesor descartó el interés de este período


@dataclass
class ResultadoLiquidacion:
    ajuste: float
    filas: list[FilaTimeline]


@dataclass
class ConfigProyecto:
    metodo: str = "liquidacion"
    tasa_cia: float = 0.006           # tasa mensual adelantos (saldo < 0)
    tasa_cliente: float = 0.024       # tasa mensual atrasos  (saldo >= 0)
    tope_pct: float = 0.03            # tope descuento como fracción del valor de venta
    umbral_pct: float = 0.015         # umbral aprobación gerencia
    cuota_min: float = 1_000_000
    concepto: str = "Descuento financiero plan de pagos"
    concepto_abono: str = "Recursos Propios"
    dias_gracia: int = 0              # gap de IngeMAX: días antes/después del vencimiento sin descuento ni interés


@dataclass
class ResultadoEvaluar:
    ajuste_calculado: int
    ajuste: int
    topado: bool
    tope: int
    requiere_aprobacion: bool
    anticipos: int = 0   # porción del ajuste generada por pagos históricos adelantados (≤ 0)


# ---------------------------------------------------------------------------
# Fecha helpers
# ---------------------------------------------------------------------------

def _parse(s: str) -> tuple[int, int, int]:
    y, m, d = s.split("-")
    return int(y), int(m), int(d)


def _is_last_feb(y: int, m: int, d: int) -> bool:
    return m == 2 and d == calendar.monthrange(y, 2)[1]


def days360(a: str, b: str) -> int:
    """DAYS360 método US (NASD) — equivalente a DAYS360(a,b) de Excel."""
    ay, am, ad = _parse(a)
    by_, bm, bd = _parse(b)
    d1, d2 = ad, bd
    if _is_last_feb(ay, am, ad) and _is_last_feb(by_, bm, bd):
        d2 = 30
    if _is_last_feb(ay, am, ad):
        d1 = 30
    if d2 == 31 and d1 >= 30:
        d2 = 30
    if d1 == 31:
        d1 = 30
    return (by_ - ay) * 360 + (bm - am) * 30 + (d2 - d1)


# ---------------------------------------------------------------------------
# Timeline
# ---------------------------------------------------------------------------

def timeline(
    pactado: Sequence[Pago | dict],
    pagos: Sequence[Pago | dict],
) -> list[FilaTimeline]:
    """Combina plan pactado y pagos en una línea de tiempo ordenada."""
    def _val(p: Pago | dict, k: str):
        return getattr(p, k) if isinstance(p, Pago) else p[k]

    rows: dict[str, FilaTimeline] = {}
    for p in pactado:
        f = _val(p, "fecha")
        r = rows.setdefault(f, FilaTimeline(fecha=f))
        r.D += _val(p, "valor")
    for p in pagos:
        f = _val(p, "fecha")
        r = rows.setdefault(f, FilaTimeline(fecha=f))
        r.F += _val(p, "valor")
    return sorted(rows.values(), key=lambda r: r.fecha)


# ---------------------------------------------------------------------------
# Método: Liquidación de saldo (réplica Excel)
# ---------------------------------------------------------------------------

def _mas_dias(fecha: str, dias: int) -> str:
    return (date.fromisoformat(fecha) + timedelta(days=dias)).isoformat()


def _proximas_cuotas(rows) -> list:
    """Para cada fila k: (fecha, valor) de la primera cuota con fecha >= la de k, o None."""
    sig, out = None, [None] * len(rows)
    for k in range(len(rows) - 1, -1, -1):
        if rows[k].D > 0:
            sig = (rows[k].fecha, rows[k].D)
        out[k] = sig
    return out


def liquidacion(
    pactado: Sequence,
    pagos: Sequence,
    tasa_cia: float,
    tasa_cliente: float,
    dias_gracia: int = 0,
    excluir: Iterable[str] = (),
) -> ResultadoLiquidacion:
    """Réplica exacta de la plantilla Excel (columnas H, I, J).

    tasa_cia:     interés mensual reconocido cuando saldo < 0 (comprador adelantado)
    tasa_cliente: interés mensual cobrado cuando saldo >= 0  (comprador atrasado)
    dias_gracia:  como el "gap" de IngeMAX, en los dos sentidos:
                  - atraso: la cuota que vence no genera interés esos días después del
                    vencimiento (solo la parte del saldo que es esa cuota; una deuda
                    más vieja sigue causando interés);
                  - adelanto: lo pagado para la próxima cuota no genera descuento esos
                    días antes de su vencimiento (solo cuenta lo que exceda la gracia).
    excluir:      fechas de filas cuyo interés se descarta (el asesor no puede saber
                  si ese interés ya se pagó). La fila conserva H_calc para mostrarlo.
    Con dias_gracia=0 y sin exclusiones el resultado es idéntico al Excel.
    """
    rows = timeline(pactado, pagos)
    excluir = set(excluir)
    I_acc = 0.0  # saldo interés
    J_acc = 0.0  # saldo capital
    total_H = 0.0
    ult_venc, ult_D = None, 0.0  # última cuota vencida y su valor (para los días de gracia)
    proximas = _proximas_cuotas(rows) if dias_gracia > 0 else None

    for k, r in enumerate(rows):
        H = 0.0
        if k == 0:
            I_acc = 0.0 if r.F > 0 else -r.F
            if I_acc < 0:
                I_acc = 0.0
            J_acc = r.D - r.F
        else:
            prev = rows[k - 1]
            rate = tasa_cliente if J_acc >= 0 else tasa_cia
            dias = days360(prev.fecha, r.fecha)
            H = rate * (12 * dias / 360) * J_acc
            if dias_gracia > 0 and J_acc > 0 and ult_venc:
                fin_gracia = _mas_dias(ult_venc, dias_gracia)
                if prev.fecha < fin_gracia:
                    # la parte del saldo que es la cuota recién vencida no causa
                    # interés hasta que termina la gracia
                    nueva = min(J_acc, ult_D)
                    dias_sin = days360(prev.fecha, min(fin_gracia, r.fecha))
                    H -= rate * (12 * dias_sin / 360) * nueva
            elif dias_gracia > 0 and J_acc < 0 and proximas[k]:
                # adelanto: lo que paga la próxima cuota no genera descuento en los
                # días de gracia previos a su vencimiento
                f_cuota, d_cuota = proximas[k]
                ini_gracia = _mas_dias(f_cuota, -dias_gracia)
                if r.fecha > ini_gracia:
                    nueva = min(-J_acc, d_cuota)
                    dias_sin = days360(max(prev.fecha, ini_gracia), r.fecha)
                    H += rate * (12 * dias_sin / 360) * nueva
            r.H_calc = H
            if r.fecha in excluir and H != 0:
                r.excluido = True
                H = 0.0
            IH = I_acc + H
            if IH < 0:
                if IH + r.D >= 0:
                    nI = 0.0
                    nJ = J_acc + (IH + r.D) - r.F
                else:
                    nI = IH + r.D
                    nJ = J_acc - r.F
            else:
                if IH < r.F:
                    nI = 0.0
                    nJ = J_acc + r.D - (r.F - IH)
                else:
                    nI = IH - r.F
                    nJ = J_acc + r.D
            I_acc, J_acc = nI, nJ
        if k == 0:
            r.H_calc = 0.0
        if r.D > 0:
            ult_venc, ult_D = r.fecha, r.D
        total_H += H
        r.H, r.I, r.J = H, I_acc, J_acc

    return ResultadoLiquidacion(ajuste=total_H, filas=rows)


# ---------------------------------------------------------------------------
# Anticipos históricos
# ---------------------------------------------------------------------------

def anticipos_historicos(
    pactado: Sequence,
    recaudo: Sequence,
    tasa_cia: float,
) -> float:
    """Descuento acumulado por cuotas pagadas antes de su vencimiento.

    Recorre el mismo timeline que liquidacion() pero solo registra el interés
    de los períodos en que el saldo de capital es negativo (el cliente pagó más
    de lo pactado acumulado). Los períodos con mora los carga IngeMAX por
    separado; no se tocan aquí para evitar doble conteo.

    Returns: valor ≤ 0 (descuento) o 0 si nunca hubo pagos anticipados.
    """
    rows = timeline(pactado, recaudo)
    total = 0.0
    J = 0.0
    for k, r in enumerate(rows):
        if k > 0 and J < 0:
            prev = rows[k - 1]
            meses = 12 * days360(prev.fecha, r.fecha) / 360
            total += tasa_cia * meses * J   # J < 0 → H < 0 → descuento
        J = (r.D - r.F) if k == 0 else (J + r.D - r.F)
    return total  # ≤ 0


# ---------------------------------------------------------------------------
# Evaluar — con tope y umbral de aprobación
# ---------------------------------------------------------------------------

def evaluar(
    pactado: Sequence,
    recaudo: Sequence,
    propuesta: Sequence,
    cfg: ConfigProyecto,
    valor_venta: float,
    anticipos: float = 0.0,
    excluir: Iterable[str] = (),
) -> ResultadoEvaluar:
    pagos = list(recaudo) + list(propuesta)
    ajuste_raw = liquidacion(pactado, pagos, cfg.tasa_cia, cfg.tasa_cliente,
                             cfg.dias_gracia, excluir).ajuste
    ajuste_calc = round(ajuste_raw + anticipos)
    anticipos_int = round(anticipos)
    tope = round(valor_venta * cfg.tope_pct)
    topado = ajuste_calc < 0 and -ajuste_calc > tope
    aplicado = -tope if topado else ajuste_calc
    requiere = aplicado < 0 and -aplicado > valor_venta * cfg.umbral_pct
    return ResultadoEvaluar(
        ajuste_calculado=ajuste_calc,
        ajuste=aplicado,
        topado=topado,
        tope=tope,
        requiere_aprobacion=requiere,
        anticipos=anticipos_int,
    )
