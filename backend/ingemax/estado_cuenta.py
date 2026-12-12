"""Motor de estado de cuenta.

Une las dos fuentes de IngeMAX:
- /estado-carteras/  → cuota inicial: cuotas pactadas + abonos verificados, con mora y anticipo
                       calculados por IngeMAX (la fuente oficial de intereses).
- /obtener-negocios-ext/ → valor de venta, crédito, inmueble, fechas de escritura/entrega.

Los abonos se aplican a las cuotas por orden de vencimiento (igual que IngeMAX en su pantalla
"Forma de pago") solo para presentar el estado de cada cuota. Los intereses NO se recalculan:
se muestran los que entrega IngeMAX.
"""
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal

FECHA_VACIA = "1900-01-01"
D0 = Decimal("0")


def _d(v) -> Decimal:
    return Decimal(str(v or 0)).quantize(Decimal("1"))


def _fecha(s: str | None) -> date | None:
    if not s or s.startswith("1900"):
        return None
    for fmt in ("%d/%m/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    return None


@dataclass
class Cuota:
    numero: int
    nombre: str
    fecha: date
    valor: Decimal
    int_mora: Decimal
    int_anticipo: Decimal
    pagado: Decimal = D0

    @property
    def saldo(self) -> Decimal:
        return max(self.valor - self.pagado, D0)

    def estado(self, hoy: date) -> str:
        if self.valor == 0 or self.saldo == 0:
            return "pagada"
        if self.fecha < hoy:
            return "vencida"
        if self.pagado > 0:
            return "parcial"
        return "pendiente"


@dataclass
class Abono:
    fecha: date
    valor: Decimal
    concepto: str


_TIPO_INMUEBLE = {
    "A": "Apartamento", "C": "Casa", "L": "Local",
    "O": "Oficina", "B": "Bodega", "P": "Parqueadero",
}


@dataclass
class EstadoCuenta:
    id_negocio: int
    codigo: str
    proyecto: str
    proyecto_id: int | None
    inmueble: str
    tipo_inmueble: str
    codigo_inmueble: str
    seccion: str
    inmuebles_adicionales: list
    estado_negocio: str
    fecha_venta: date | None
    fecha_escritura: date | None
    fecha_entrega: date | None
    valor_venta: Decimal
    valor_credito: Decimal
    fecha_credito: date | None
    cuotas: list[Cuota] = field(default_factory=list)
    abonos: list[Abono] = field(default_factory=list)
    hoy: date = field(default_factory=date.today)

    @property
    def tipo_inmueble_label(self) -> str:
        return _TIPO_INMUEBLE.get(self.tipo_inmueble, "")

    @property
    def piso(self) -> str:
        """Extrae el piso del código del inmueble: '602' → '6', '1202' → '12'."""
        code = self.codigo_inmueble.strip()
        if len(code) >= 3 and code.isdigit():
            return str(int(code[:-2]))
        return ""

    @property
    def ci_pct(self) -> int:
        """% que representa la cuota inicial sobre el valor total del inmueble."""
        return int(self.ci_pactada * 100 / self.valor_venta) if self.valor_venta else 0

    @property
    def credito_pct(self) -> int:
        return int(self.valor_credito * 100 / self.valor_venta) if self.valor_venta else 0

    # ---- totales cuota inicial ----
    @property
    def ci_pactada(self):
        return sum((c.valor for c in self.cuotas), D0)

    @property
    def ci_pagada(self):
        return sum((a.valor for a in self.abonos), D0)

    @property
    def ci_saldo(self):
        return max(self.ci_pactada - self.ci_pagada, D0)

    @property
    def ci_avance(self) -> int:
        return int(self.ci_pagada * 100 / self.ci_pactada) if self.ci_pactada else 0

    @property
    def vencido(self) -> Decimal:
        return sum((c.saldo for c in self.cuotas if c.estado(self.hoy) == "vencida"), D0)

    @property
    def intereses_mora(self) -> Decimal:
        """Mora vigente según IngeMAX: la de cuotas con saldo pendiente."""
        return sum((c.int_mora for c in self.cuotas if c.saldo > 0), D0)

    @property
    def cuotas_vencidas(self) -> int:
        return sum(1 for c in self.cuotas if c.estado(self.hoy) == "vencida")

    @property
    def al_dia(self) -> bool:
        return self.vencido == 0

    @property
    def proxima_cuota(self) -> Cuota | None:
        return next((c for c in self.cuotas if c.saldo > 0 and c.fecha >= self.hoy), None)

    @property
    def total_a_pagar_hoy(self) -> Decimal:
        return self.vencido + self.intereses_mora

    @property
    def primera_fecha_vencida(self):
        vencidas = [c for c in self.cuotas if c.estado(self.hoy) == "vencida"]
        return vencidas[0].fecha if vencidas else None

    @property
    def total_a_pagar_con_proxima(self) -> Decimal:
        pago = self.proxima_cuota
        return self.total_a_pagar_hoy + (pago.valor if pago else D0)

    # ---- total negocio ----
    @property
    def saldo_total(self):
        return self.ci_saldo + self.valor_credito

    # ---- análisis temporal (pagos adelantados) ----

    def ci_pagada_a(self, fecha: date) -> Decimal:
        """Suma de abonos recibidos hasta `fecha` inclusive."""
        return sum((a.valor for a in self.abonos if a.fecha and a.fecha <= fecha), D0)

    def ci_pactada_a(self, fecha: date) -> Decimal:
        """Suma de cuotas con vencimiento hasta `fecha` inclusive."""
        return sum((c.valor for c in self.cuotas if c.fecha and c.fecha <= fecha), D0)

    def excedente_a(self, fecha: date) -> Decimal:
        """Pagado menos pactado acumulado a `fecha`.
        Positivo = el cliente pagó más de lo que debía → tiempo-valor a su favor.
        Negativo = capital vencido."""
        return self.ci_pagada_a(fecha) - self.ci_pactada_a(fecha)

    @property
    def cuotas_pendientes(self) -> list[Cuota]:
        return [c for c in self.cuotas if c.saldo > 0]

    @property
    def tiene_pagos_adelantados(self) -> bool:
        """True si en algún momento de pago el cliente tenía pagado > pactado acumulado."""
        return any(
            self.ci_pagada_a(a.fecha) > self.ci_pactada_a(a.fecha)
            for a in self.abonos
            if a.fecha
        )

    @property
    def max_excedente_historico(self) -> Decimal:
        """Mayor anticipo que el cliente llegó a tener sobre el plan pactado."""
        if not self.abonos:
            return D0
        return max(
            (self.excedente_a(a.fecha) for a in self.abonos if a.fecha),
            default=D0,
        )

    def cuotas_con_estado(self):
        return [(c, c.estado(self.hoy)) for c in self.cuotas]


def construir(negocio: dict, cartera: dict | None, hoy: date | None = None) -> EstadoCuenta:
    hoy = hoy or date.today()
    ec = EstadoCuenta(
        id_negocio=negocio["id_venta"],
        codigo=(cartera or {}).get("negociacion", ""),
        proyecto=(negocio.get("proyecto_negocio") or "").strip(),
        proyecto_id=negocio.get("proyecto_id"),
        inmueble=negocio.get("inmueble", ""),
        tipo_inmueble=negocio.get("tipo_inmueble", ""),
        codigo_inmueble=negocio.get("codigo_inmueble", ""),
        seccion=negocio.get("seccion", ""),
        inmuebles_adicionales=negocio.get("inmuebles_adicionales") or [],
        estado_negocio=negocio.get("estado_negocio", ""),
        fecha_venta=_fecha(negocio.get("fecha_venta")),
        fecha_escritura=_fecha(negocio.get("fecha_escrituracion_programada")),
        fecha_entrega=_fecha(negocio.get("fecha_entrega_programada")),
        valor_venta=_d(negocio.get("valor_venta")),
        valor_credito=_d(negocio.get("valor_credito")),
        fecha_credito=_fecha(negocio.get("fecha_credito")),
        hoy=hoy,
    )

    if cartera:
        movs = cartera.get("movimientos", [])
        pactados = [m for m in movs if m.get("pago_pactado")]
        realizados = [m for m in movs if not m.get("pago_pactado")]
    else:  # respaldo: plan y recaudo de obtener-negocios-ext
        pactados = [
            {"concepto": None, "fecha": p["fecha_pp"], "valor": p["valor"],
             "int_mora": p.get("int_mora"), "int_anticipo": p.get("int_desc")}
            for p in negocio.get("plan_pagos", [])
        ]
        realizados = negocio.get("recaudo", [])

    for i, m in enumerate(sorted(pactados, key=lambda m: _fecha(m["fecha"]) or hoy)):
        ec.cuotas.append(Cuota(
            numero=i,
            nombre=(m.get("concepto") or f"Cuota {i}").replace("CUOTA", "Cuota").replace("Cuota DE SEPARACION", "Separación"),
            fecha=_fecha(m["fecha"]),
            valor=_d(m["valor"]),
            int_mora=_d(m.get("int_mora")),
            int_anticipo=_d(m.get("int_anticipo")),
        ))

    # Abonos primarios: de cartera (tienen metadatos de interés); luego complementamos con
    # recaudo de negocios para asegurar completitud (pueden diferir en casos borde del API).
    for m in realizados:
        if _d(m.get("valor")) > 0:
            ec.abonos.append(Abono(_fecha(m["fecha"]), _d(m["valor"]), m.get("concepto") or ""))
    _claves = {(a.fecha, a.valor) for a in ec.abonos}
    for m in negocio.get("recaudo") or []:
        f, v = _fecha(m.get("fecha")), _d(m.get("valor"))
        if v > 0 and (f, v) not in _claves:
            ec.abonos.append(Abono(f, v, m.get("concepto") or ""))
            _claves.add((f, v))
    ec.abonos.sort(key=lambda a: a.fecha or hoy)

    # Aplicación de abonos por orden de vencimiento
    disponible = ec.ci_pagada
    for c in ec.cuotas:
        aplicado = min(c.valor, disponible)
        c.pagado = aplicado
        disponible -= aplicado
    return ec


def estados_del_cliente(cliente_imx, documento: str, hoy: date | None = None) -> list[EstadoCuenta]:
    from concurrent.futures import ThreadPoolExecutor, as_completed
    # negocios y cartera son independientes: se consultan en paralelo para reducir latencia
    with ThreadPoolExecutor(max_workers=2) as pool:
        f_negocios = pool.submit(cliente_imx.negocios, documento)
        f_cartera = pool.submit(cliente_imx.cartera, documento)
        negocios = f_negocios.result()
        carteras = {c["negociacion_id"]: c for c in f_cartera.result()}
    return [construir(n, carteras.get(n["id_venta"]), hoy) for n in negocios]
