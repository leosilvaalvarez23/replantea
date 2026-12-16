"""Tests del motor de cálculo — valores esperados verificados contra engine.js con Node.js."""
import pytest
from engine.engine import (
    ConfigProyecto,
    Pago,
    days360,
    evaluar,
    liquidacion,
)


# ---------------------------------------------------------------------------
# days360 (US/NASD — equivalente a DAYS360 de Excel)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("a,b,expected", [
    ("2020-01-01", "2020-02-01", 30),
    ("2020-01-31", "2020-02-28", 28),   # Feb normal: d2 queda en 28
    ("2020-01-31", "2020-03-31", 60),
    ("2020-02-28", "2020-03-31", 33),   # Feb28 no es el último (2020 bisiesto)
    ("2020-02-29", "2020-03-31", 30),   # Feb29 es el último de Feb en año bisiesto
])
def test_days360(a, b, expected):
    assert days360(a, b) == expected


# ---------------------------------------------------------------------------
# liquidacion: ajuste = 0 cuando propuesta = pactado
# ---------------------------------------------------------------------------

def test_zero_adjustment_simple():
    """Si propuesta = plan pactado y no hay recaudo, el ajuste es exactamente 0."""
    pactado = [
        {"fecha": "2024-01-15", "valor": 5_000_000},
        {"fecha": "2024-02-15", "valor": 5_000_000},
        {"fecha": "2024-03-15", "valor": 5_000_000},
    ]
    result = liquidacion(pactado, pactado, tasa_cia=0.006, tasa_cliente=0.024)
    assert result.ajuste == 0.0


def test_zero_adjustment_negocio_1974():
    """Negocio 1974 (datos reales IngeMAX VyP): propuesta = base pendiente → ajuste 0."""
    plan_pagos = [
        {"fecha": "2025-11-28", "valor": 1_500_000},
        {"fecha": "2025-12-28", "valor": 7_238_000},
        {"fecha": "2026-01-31", "valor": 7_238_000},
        {"fecha": "2026-02-28", "valor": 7_238_000},
        {"fecha": "2026-03-31", "valor": 7_238_000},
        {"fecha": "2026-04-30", "valor": 7_238_000},
        {"fecha": "2026-05-31", "valor": 7_238_000},
        {"fecha": "2026-06-30", "valor": 7_238_000},
        {"fecha": "2026-07-31", "valor": 7_238_000},
        {"fecha": "2026-08-31", "valor": 7_238_000},
        {"fecha": "2026-09-30", "valor": 7_238_000},
        {"fecha": "2026-10-31", "valor": 7_238_000},
        {"fecha": "2026-11-30", "valor": 7_238_000},
        {"fecha": "2026-12-31", "valor": 7_238_000},
        {"fecha": "2027-01-31", "valor": 7_238_000},
        {"fecha": "2027-02-28", "valor": 7_238_000},
        {"fecha": "2027-03-31", "valor": 7_238_000},
        {"fecha": "2027-04-30", "valor": 7_238_000},
        {"fecha": "2027-05-31", "valor": 7_238_000},
        {"fecha": "2027-06-30", "valor": 7_238_000},
        {"fecha": "2027-07-31", "valor": 7_228_000},
    ]
    recaudo = [
        {"fecha": "2026-07-24", "valor": 40_000_000},
        {"fecha": "2026-08-19", "valor": 20_404_000},
    ]
    corte = "2026-10-20"
    disp = sum(r["valor"] for r in recaudo)
    pend = []
    for p in sorted(plan_pagos, key=lambda x: x["fecha"]):
        if disp >= p["valor"]:
            disp -= p["valor"]
            continue
        resto = p["valor"] - disp
        disp = 0
        pend.append({"fecha": corte if p["fecha"] <= corte else p["fecha"], "valor": resto})
    result = liquidacion(pend, pend, tasa_cia=0.006, tasa_cliente=0.024)
    assert result.ajuste == 0.0


# ---------------------------------------------------------------------------
# liquidacion: pago adelantado (descuento negativo)
# ---------------------------------------------------------------------------

def test_early_lump_sum():
    """Pagar 3 cuotas de 5 M juntas en la primera fecha → descuento = -90 360.
    Valor calculado con engine.js (Node.js).
    """
    pactado = [
        {"fecha": "2024-01-15", "valor": 5_000_000},
        {"fecha": "2024-02-15", "valor": 5_000_000},
        {"fecha": "2024-03-15", "valor": 5_000_000},
    ]
    propuesta = [{"fecha": "2024-01-15", "valor": 15_000_000}]
    result = liquidacion(pactado, propuesta, tasa_cia=0.006, tasa_cliente=0.024)
    assert abs(result.ajuste - (-90_360.00)) < 0.01


# ---------------------------------------------------------------------------
# liquidacion: pago retrasado (cargo positivo)
# ---------------------------------------------------------------------------

def test_late_single_payment():
    """Una cuota de 5 M pagada 2 meses tarde → cargo = +240 000.
    Valor calculado con engine.js.
    """
    pactado = [{"fecha": "2024-01-15", "valor": 5_000_000}]
    propuesta = [{"fecha": "2024-03-15", "valor": 5_000_000}]
    result = liquidacion(pactado, propuesta, tasa_cia=0.006, tasa_cliente=0.024)
    assert abs(result.ajuste - 240_000.00) < 0.01


# ---------------------------------------------------------------------------
# evaluar: topes y umbrales
# ---------------------------------------------------------------------------

CFG_BASE = ConfigProyecto(
    metodo="liquidacion",
    tasa_cia=0.006,
    tasa_cliente=0.024,
    tope_pct=0.03,
    umbral_pct=0.015,
)


def test_evaluar_sin_tope():
    """Descuento de 3.6 M no supera el tope del 3 % (4.5 M) pero sí el umbral."""
    pactado = [{"fecha": "2024-07-15", "valor": 100_000_000}]
    propuesta = [{"fecha": "2024-01-15", "valor": 100_000_000}]
    res = evaluar(pactado, [], propuesta, CFG_BASE, valor_venta=150_000_000)
    assert res.ajuste_calculado == -3_600_000
    assert res.ajuste == -3_600_000
    assert res.topado is False
    assert res.tope == 4_500_000
    assert res.requiere_aprobacion is True


def test_evaluar_con_tope():
    """Descuento de 14.4 M supera el tope → se aplica el tope = 4.5 M."""
    pactado = [{"fecha": "2026-01-15", "valor": 100_000_000}]
    propuesta = [{"fecha": "2024-01-15", "valor": 100_000_000}]
    res = evaluar(pactado, [], propuesta, CFG_BASE, valor_venta=150_000_000)
    assert res.ajuste_calculado == -14_400_000
    assert res.ajuste == -4_500_000
    assert res.topado is True
    assert res.requiere_aprobacion is True


def test_evaluar_cargo_sin_tope():
    """Cargo por atraso: positivo, no se topa (solo se topa el descuento)."""
    pactado = [{"fecha": "2024-01-15", "valor": 100_000_000}]
    propuesta = [{"fecha": "2024-07-15", "valor": 100_000_000}]
    res = evaluar(pactado, [], propuesta, CFG_BASE, valor_venta=150_000_000)
    assert res.ajuste_calculado == 14_400_000
    assert res.ajuste == 14_400_000
    assert res.topado is False
    assert res.requiere_aprobacion is False


# ---------------------------------------------------------------------------
# Caso Excel: -6.925.145,36
# ---------------------------------------------------------------------------
# Datos de Plantilla_Liquidacion_Interes_Clientes.xlsx — proyecto Vida Park.
# Comprador paga todo por adelantado: descuento total = -6.925.145,36 COP.
# Tasas: tasa_cia=0.6 % M.V., tasa_cliente=1 % M.V.
def test_caso_excel():
    pactado = [
        {"fecha": "2025-04-30", "valor": 5_050_000},
        {"fecha": "2025-05-31", "valor": 1_000_000},
        {"fecha": "2025-06-30", "valor": 1_000_000},
        {"fecha": "2025-07-31", "valor": 187_648_000},
        {"fecha": "2027-07-30", "valor": 482_500_000},
    ]
    pagos = [
        {"fecha": "2025-04-30", "valor": 5_050_000},
        {"fecha": "2025-05-07", "valor": 1_000_000},
        {"fecha": "2025-06-25", "valor": 1_000_000},
        {"fecha": "2025-07-31", "valor": 187_648_000},
        {"fecha": "2026-09-04", "valor": 106_111_000},
        {"fecha": "2027-07-30", "valor": 369_463_854.64391685},
    ]
    result = liquidacion(pactado, pagos, tasa_cia=0.006, tasa_cliente=0.01)
    assert result.ajuste == pytest.approx(-6_925_145.36, abs=0.01)


# ---------------------------------------------------------------------------
# Días de gracia (como el gap de IngeMAX) e intereses excluidos
# ---------------------------------------------------------------------------

def _liq(pagos, gracia=0, excluir=()):
    pactado = [{"fecha": "2026-01-05", "valor": 1_000_000}, {"fecha": "2026-02-05", "valor": 1_000_000}]
    return liquidacion(pactado, pagos, 0.006, 0.01, gracia, excluir)


def test_sin_gracia_un_atraso_de_dos_dias_genera_interes():
    r = _liq([{"fecha": "2026-01-07", "valor": 1_000_000}, {"fecha": "2026-02-05", "valor": 1_000_000}])
    # 667 por los 2 días; el pago va primero a intereses y deja $667 de capital que causa unos pesos más
    assert r.ajuste == pytest.approx(0.01 * 12 * 2 / 360 * 1_000_000, abs=10)


def test_con_gracia_un_atraso_dentro_del_plazo_no_genera_interes():
    r = _liq([{"fecha": "2026-01-07", "valor": 1_000_000}, {"fecha": "2026-02-05", "valor": 1_000_000}], gracia=5)
    assert round(r.ajuste) == 0


def test_con_gracia_solo_se_cobran_los_dias_despues_del_plazo():
    # paga 15 días tarde con 5 de gracia: se cobran 10 días (como IngeMAX)
    r = _liq([{"fecha": "2026-01-20", "valor": 1_000_000}, {"fecha": "2026-02-05", "valor": 1_000_000}], gracia=5)
    assert r.ajuste == pytest.approx(0.01 * 12 * 10 / 360 * 1_000_000, abs=30)


def test_la_gracia_no_perdona_una_deuda_vieja():
    # no paga enero; en febrero vence otra cuota: la deuda de enero sigue causando
    # interés durante la gracia de febrero, solo la cuota nueva queda en gracia
    pagos = [{"fecha": "2026-02-08", "valor": 2_000_000}]
    con = _liq(pagos, gracia=5).ajuste
    # enero: 33 días de atraso − 5 de gracia = 28; la cuota de febrero (3 días) queda en gracia
    deuda_enero = 0.01 * 12 * 28 / 360 * 1_000_000
    assert round(con) == round(deuda_enero)
    assert round(_liq(pagos).ajuste) > round(con)  # sin gracia se cobra más


def test_con_gracia_un_adelanto_de_pocos_dias_no_genera_descuento():
    pagos = [{"fecha": "2026-01-03", "valor": 1_000_000}, {"fecha": "2026-02-05", "valor": 1_000_000}]
    assert round(_liq(pagos).ajuste) < 0                # sin gracia: 2 días de descuento
    assert round(_liq(pagos, gracia=5).ajuste) == 0      # con gracia: nada


def test_con_gracia_solo_se_descuentan_los_dias_antes_del_plazo():
    # paga la cuota de febrero el 05/01 (30 días antes): con 5 de gracia, 25 días de descuento
    pagos = [{"fecha": "2026-01-05", "valor": 2_000_000}]
    assert _liq(pagos, gracia=5).ajuste == pytest.approx(-0.006 * 12 * 25 / 360 * 1_000_000, abs=1)


def test_excluir_un_interes_lo_descarta_y_conserva_el_valor_calculado():
    pagos = [{"fecha": "2026-01-20", "valor": 1_000_000}, {"fecha": "2026-02-05", "valor": 1_000_000}]
    r = _liq(pagos, excluir=["2026-01-20"])
    assert round(r.ajuste) == 0
    fila = next(f for f in r.filas if f.fecha == "2026-01-20")
    assert fila.excluido and fila.H == 0 and round(fila.H_calc) == 5000
