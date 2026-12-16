"""Cupo de consultas simultáneas a IngeMAX (por proceso de Django).

Protege el API de GERPRO en un pico (p. ej. un correo masivo a los clientes) y
evita que todos los hilos del servidor queden esperando a IngeMAX. Con
IMX_MAX_SIMULTANEAS = 2 y 3 procesos, como máximo 6 consultas a la vez.
"""
import threading
from contextlib import contextmanager

from django.conf import settings

_semaforo = None
_creando = threading.Lock()


class SinCupo(Exception):
    """Se esperó el máximo y IngeMAX siguió ocupado."""


def _obtener():
    global _semaforo
    if _semaforo is None:
        with _creando:
            if _semaforo is None:
                _semaforo = threading.BoundedSemaphore(settings.IMX_MAX_SIMULTANEAS)
    return _semaforo


@contextmanager
def cupo_imx():
    s = _obtener()
    if not s.acquire(timeout=settings.IMX_ESPERA_CUPO):
        raise SinCupo("IngeMAX está ocupado; intenta de nuevo en unos segundos.")
    try:
        yield
    finally:
        s.release()
