"""Lectura de los archivos de pagos que envían las fiducias.

Cada fiducia tiene su formato y sus reglas. Este módulo no depende de Django ni
de IngeMAX: recibe los bytes del archivo y devuelve los movimientos que son
pagos de clientes, con las alertas propias del archivo.

- Alianza: Excel "Movimientos Negocios". Solo cuenta el concepto 1, que debe
  venir con la transacción "APORTES"; los barridos y rendimientos se ignoran.
- Davivienda: TXT "2x63_Mov_Monetario" (suelto o dentro del .zip). Se toman
  todos los bloques de transacción; un estado distinto de "Confirmado" se alerta.
"""
from __future__ import annotations

import io
import re
import zipfile
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

MAX_TXT = 5 * 1024 * 1024          # tope del TXT descomprimido (evita archivos inflados)
PREFIJO_DAVIVIENDA = "2X63_MOV_MONETARIO"


class ArchivoInvalido(Exception):
    """El archivo no tiene el formato esperado."""


@dataclass
class Movimiento:
    fila: int                  # línea o fila del archivo, para ubicarlo
    encargo: str
    documento: str
    nombre: str
    fecha: date
    valor: Decimal
    codigo: str                # código de la transacción en la fiducia
    transaccion: str           # nombre de la transacción
    estado: str = ""           # código de estado (Davivienda)
    nombre_estado: str = ""
    comprobante: str = ""
    alertas: list = field(default_factory=list)   # [(codigo, texto)]


@dataclass
class Lectura:
    fiducia: str               # "alianza" | "davivienda"
    nombre_archivo: str        # en Davivienda, el TXT (aunque venga en .zip)
    proyecto: str = ""
    fecha_archivo: date | None = None
    movimientos: list = field(default_factory=list)
    total_archivo: Decimal | None = None   # lo que el archivo dice que suma (si lo dice)
    avisos: list = field(default_factory=list)

    @property
    def total_leido(self) -> Decimal:
        return sum((m.valor for m in self.movimientos), Decimal(0))


def normalizar_encargo(e) -> str:
    """Encargo sin espacios ni ceros a la izquierda (así se compara con IngeMAX)."""
    s = re.sub(r"\D", "", str(e or ""))
    return s.lstrip("0")


def leer(contenido: bytes, nombre: str) -> Lectura:
    """Detecta la fiducia por el tipo de archivo y lo lee."""
    n = nombre.lower()
    if n.endswith(".xlsx"):
        return leer_alianza(contenido, nombre)
    if n.endswith(".zip") or n.endswith(".txt"):
        return leer_davivienda(contenido, nombre)
    raise ArchivoInvalido("Formato no reconocido: sube el Excel de Alianza o el .zip / .txt de Davivienda.")


# ---------------------------------------------------------------------------
# Alianza
# ---------------------------------------------------------------------------

def _fecha_alianza(v) -> date | None:
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    s = str(v or "").strip()
    for fmt in ("%d/%m/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(s[:10], fmt).date()
        except ValueError:
            pass
    return None


def _decimal(v) -> Decimal | None:
    if v is None or v == "":
        return None
    try:
        return Decimal(str(v)).quantize(Decimal("0.01"))
    except InvalidOperation:
        return None


def leer_alianza(contenido: bytes, nombre: str) -> Lectura:
    import openpyxl

    try:
        wb = openpyxl.load_workbook(io.BytesIO(contenido), read_only=True, data_only=True)
    except Exception as e:  # noqa: BLE001 — cualquier error de openpyxl es "no es un Excel válido"
        raise ArchivoInvalido("No se pudo abrir el Excel de Alianza.") from e
    ws = wb.worksheets[0]
    filas = list(ws.iter_rows(values_only=True))
    wb.close()

    lect = Lectura(fiducia="alianza", nombre_archivo=nombre)
    cab = None
    for i, fila in enumerate(filas[:15]):
        textos = [str(v).strip().upper() for v in fila if v is not None]
        for t in textos:
            if t.startswith("PROYECTO:"):
                lect.proyecto = t.split(":", 1)[1].strip()
            elif t.startswith("FECHA FINAL:"):
                lect.fecha_archivo = _fecha_alianza(t.split(":", 1)[1].strip())
        if "ENCARGO" in textos and "COD_CONCEPTO" in textos:
            cab = i
            break
    if cab is None:
        raise ArchivoInvalido("El Excel no tiene las columnas de Alianza (ENCARGO, COD_CONCEPTO…).")

    col = {str(v).strip().upper(): j for j, v in enumerate(filas[cab]) if v is not None}
    faltan = [c for c in ("ENCARGO", "FECHA", "APORTES", "NUMERO_COMPROBANTE", "COD_CONCEPTO", "TRANSACCION")
              if c not in col]
    if faltan:
        raise ArchivoInvalido("Al Excel de Alianza le faltan columnas: " + ", ".join(faltan) + ".")

    def celda(fila, nombre_col):
        j = col.get(nombre_col)
        return fila[j] if j is not None and j < len(fila) else None

    for i, fila in enumerate(filas[cab + 1:], start=cab + 2):
        encargo = celda(fila, "ENCARGO")
        if encargo in (None, ""):
            continue
        codigo = str(celda(fila, "COD_CONCEPTO") or "").strip()
        if codigo.endswith(".0"):
            codigo = codigo[:-2]
        trans = str(celda(fila, "TRANSACCION") or "").strip()
        es_concepto_1 = codigo == "1"
        es_aporte = trans.upper() == "APORTES"
        if not es_concepto_1 and not es_aporte:
            continue                      # barridos, rendimientos, retiros: no son pagos
        alertas = []
        if es_concepto_1 != es_aporte:
            alertas.append(("transaccion", f"Concepto {codigo or '—'} con transacción «{trans or '—'}»: "
                                           "en Alianza el concepto 1 siempre debe ser APORTES."))
        fecha = _fecha_alianza(celda(fila, "FECHA"))
        valor = _decimal(celda(fila, "APORTES"))
        if fecha is None:
            raise ArchivoInvalido(f"Fila {i}: la fecha no es válida.")
        if valor is None or valor <= 0:
            alertas.append(("valor", "El aporte no tiene un valor positivo."))
            valor = valor or Decimal(0)
        comp = celda(fila, "NUMERO_COMPROBANTE")
        lect.movimientos.append(Movimiento(
            fila=i, encargo=str(encargo).strip(), documento=str(celda(fila, "IDENTIFICACION") or "").strip(),
            nombre=str(celda(fila, "TITULAR") or "").strip(), fecha=fecha, valor=valor,
            codigo=codigo, transaccion=trans, comprobante=str(comp).strip() if comp is not None else "",
            alertas=alertas,
        ))
    return lect


# ---------------------------------------------------------------------------
# Davivienda
# ---------------------------------------------------------------------------

MESES = {"ENE": 1, "JAN": 1, "FEB": 2, "MAR": 3, "ABR": 4, "APR": 4, "MAY": 5, "JUN": 6, "JUL": 7,
         "AGO": 8, "AUG": 8, "SEP": 9, "SET": 9, "OCT": 10, "NOV": 11, "DIC": 12, "DEC": 12}


def _fecha_davivienda(s: str) -> date:
    """'06-OCT-26' -> 2026-10-06 (meses en español o inglés)."""
    p = s.strip().split("-")
    if len(p) != 3:
        raise ArchivoInvalido(f"Fecha no reconocida en el TXT: {s!r}.")
    mes = MESES.get(p[1][:3].upper()) or (int(p[1]) if p[1].isdigit() else None)
    if not mes:
        raise ArchivoInvalido(f"Mes no reconocido en el TXT: {p[1]!r}.")
    y = int(p[2])
    return date(2000 + y if y < 100 else y, mes, int(p[0]))


def _valor_davivienda(s: str) -> Decimal:
    """'5000000,00' -> 5000000.00 (coma decimal, punto de miles opcional)."""
    try:
        return Decimal(s.strip().replace(".", "").replace(",", ".")).quantize(Decimal("0.01"))
    except InvalidOperation as e:
        raise ArchivoInvalido(f"Valor no reconocido en el TXT: {s!r}.") from e


def _txt_de_zip(contenido: bytes) -> tuple[str, bytes, list]:
    avisos = []
    try:
        z = zipfile.ZipFile(io.BytesIO(contenido))
    except zipfile.BadZipFile as e:
        raise ArchivoInvalido("El .zip está dañado o no es un zip.") from e
    candidatos = [i for i in z.infolist()
                  if not i.is_dir() and i.filename.rsplit("/", 1)[-1].upper().startswith(PREFIJO_DAVIVIENDA)]
    if not candidatos:
        raise ArchivoInvalido("El .zip no trae el archivo 2x63_Mov_Monetario con los pagos.")
    elegido = max(candidatos, key=lambda i: i.filename.rsplit("/", 1)[-1].upper())
    if len(candidatos) > 1:
        avisos.append(f"El .zip trae {len(candidatos)} archivos de movimientos; se leyó el más reciente.")
    if elegido.file_size > MAX_TXT:
        raise ArchivoInvalido("El archivo de movimientos es demasiado grande.")
    return elegido.filename.rsplit("/", 1)[-1], z.read(elegido), avisos


def leer_davivienda(contenido: bytes, nombre: str) -> Lectura:
    avisos = []
    if nombre.lower().endswith(".zip"):
        nombre, contenido, avisos = _txt_de_zip(contenido)
    if not nombre.upper().startswith(PREFIJO_DAVIVIENDA):
        raise ArchivoInvalido("El TXT no es el de movimientos de Davivienda (2x63_Mov_Monetario…).")
    try:
        texto = contenido.decode("utf-8")
    except UnicodeDecodeError:
        texto = contenido.decode("latin-1")
    texto = texto.replace("﻿", "")

    lect = Lectura(fiducia="davivienda", nombre_archivo=nombre, avisos=avisos)
    codigo = nombre_tx = None
    en_bloque = esperando_total = False
    suma_bloque = Decimal(0)
    total = Decimal(0)
    bloques = bloques_con_total = 0
    descuadres = []
    for i, linea in enumerate(texto.splitlines(), start=1):
        linea = linea.strip()
        if not linea:
            continue
        c = [x.strip() for x in linea.split(";")]
        etiqueta = c[0].upper()
        if etiqueta.startswith("FECHA:") and lect.fecha_archivo is None and len(c) > 1:
            lect.fecha_archivo = _fecha_davivienda(c[1])
        elif etiqueta.startswith("PROYECTO:") and not lect.proyecto and len(c) > 2:
            lect.proyecto = f"{c[1]} - {c[2]}"
        elif etiqueta.startswith("TRANSACCION:"):
            codigo = c[1] if len(c) > 1 else ""
            nombre_tx = c[2] if len(c) > 2 else ""
            en_bloque, esperando_total, suma_bloque = True, False, Decimal(0)
            bloques += 1
        elif en_bloque and linea.startswith("---"):
            en_bloque, esperando_total = False, True
        elif en_bloque and len(c) >= 6 and c[0].isdigit():
            if lect.fecha_archivo is None:
                raise ArchivoInvalido("El TXT no trae la línea 'Fecha:' antes de los pagos.")
            valor = _valor_davivienda(c[3])
            alertas = []
            if c[5].upper() != "CONFIRMADO":
                alertas.append(("estado", f"La fiducia reporta el pago en estado «{c[5] or c[4]}», no Confirmado."))
            if valor <= 0:
                alertas.append(("valor", "El pago no tiene un valor positivo."))
            lect.movimientos.append(Movimiento(
                fila=i, encargo=c[0], documento=c[1], nombre=c[2], fecha=lect.fecha_archivo, valor=valor,
                codigo=codigo or "", transaccion=nombre_tx or "", estado=c[4], nombre_estado=c[5],
                alertas=alertas,
            ))
            suma_bloque += valor
        elif esperando_total and "TOTAL:" in linea.upper():
            v = _valor_davivienda(c[-1])
            total += v
            bloques_con_total += 1
            if v != suma_bloque:
                descuadres.append(f"{codigo} {nombre_tx}")
            esperando_total = False

    if bloques and bloques_con_total == bloques:
        lect.total_archivo = total
    else:
        lect.avisos.append("El TXT no informa el total de todos los bloques: no se pudo verificar la suma.")
    if descuadres:
        lect.avisos.append("La suma de los pagos no cuadra con el TOTAL del TXT en: " + ", ".join(descuadres) + ".")
    _comprobantes_davivienda(lect.movimientos)
    return lect


def _comprobantes_davivienda(movs: list) -> None:
    """Como la macro: últimos 4 del encargo + fecha dd-mm-aaaa; si se repite en el
    archivo, cada uno lleva un consecutivo al inicio (1…, 2…)."""
    base = [m.encargo[-4:] + m.fecha.strftime("%d-%m-%Y") for m in movs]
    cuenta: dict = {}
    for b in base:
        cuenta[b] = cuenta.get(b, 0) + 1
    vistos: dict = {}
    for m, b in zip(movs, base):
        if cuenta[b] > 1:
            vistos[b] = vistos.get(b, 0) + 1
            m.comprobante = f"{vistos[b]}{b}"
        else:
            m.comprobante = b
