import os

from contextlib import contextmanager

import httpx

from ingemax.limite import SinCupo, cupo_imx

IMX_BASE = "https://comercial-vyp.gerpro.co/api/"


def _headers() -> dict:
    token = os.environ.get("IMX_TOKEN", "")
    if not token:
        raise ValueError("IMX_TOKEN no configurado")
    return {"IMX-TOKEN": token}


@contextmanager
def _cliente():
    """Cliente HTTP dentro del cupo de consultas simultáneas a IngeMAX."""
    try:
        with cupo_imx(), httpx.Client(timeout=20) as client:
            yield client
    except SinCupo as e:
        raise httpx.PoolTimeout(str(e)) from e


def _extract_negocios(data) -> list:
    if isinstance(data, list):
        return data
    for key in ("negs", "negocios", "results", "data"):
        if key in data and isinstance(data[key], list):
            return data[key]
    return []


def fetch_proyectos() -> list:
    """Lista de proyectos de IngeMAX."""
    with _cliente() as client:
        r = client.get(f"{IMX_BASE}obtener-proyectos-ext/", headers=_headers())
    r.raise_for_status()
    data = r.json()
    return data if isinstance(data, list) else []


def fetch_negocios(proyecto_id: int) -> list:
    """Negocios de un proyecto de IngeMAX. Síncrono: Ninja lo ejecuta en un hilo."""
    with _cliente() as client:
        r = client.get(
            f"{IMX_BASE}obtener-negocios-ext/?proyecto={proyecto_id}",
            headers=_headers(),
        )
    r.raise_for_status()
    return _extract_negocios(r.json())


def fetch_negocio(proyecto_id: int, id_venta: int):
    """Un negocio por id de venta, o None si no existe."""
    for n in fetch_negocios(proyecto_id):
        if n.get("id_venta") == id_venta or n.get("id") == id_venta:
            return n
    return None


def fetch_cartera_negocio(documento: str, id_venta: int) -> dict | None:
    """Cartera (estado-carteras/) de un negocio específico del documento, o None."""
    with _cliente() as client:
        r = client.get(
            f"{IMX_BASE}estado-carteras/",
            params={"documento": documento},
            headers=_headers(),
        )
    if r.status_code == 404:
        return None
    r.raise_for_status()
    datos = r.json()
    if not isinstance(datos, list):
        return None
    for c in datos:
        if c.get("negociacion_id") == id_venta:
            return c
    return None


def fetch_cliente(documento: str) -> dict | None:
    """Correo y nombre del cliente desde obtener-cliente-ext/."""
    with _cliente() as client:
        r = client.get(
            f"{IMX_BASE}obtener-cliente-ext/",
            params={"documento": documento},
            headers=_headers(),
        )
    if r.status_code == 404:
        return None
    r.raise_for_status()
    d = r.json()
    if isinstance(d, list):
        d = d[0] if d else None
    if not d or not isinstance(d, dict):
        return None
    return {
        "correo": (d.get("correo") or "").strip().lower(),
        "nombre": (d.get("nombre") or "").strip(),
    }
