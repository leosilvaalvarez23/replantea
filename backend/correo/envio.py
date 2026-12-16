"""Envío de correos sin hacer esperar al usuario.

Un grupo pequeño de hilos por proceso: la respuesta sale de inmediato y el
correo se envía detrás. Con CORREO_ASINCRONO = False (pruebas) se envía en línea.
"""
import logging
from concurrent.futures import ThreadPoolExecutor

from django.conf import settings

log = logging.getLogger(__name__)
_hilos = ThreadPoolExecutor(max_workers=4, thread_name_prefix="correo")


def _ejecutar(funcion, args, kwargs):
    try:
        funcion(*args, **kwargs)
    except Exception:
        log.exception("Error enviando correo en segundo plano")


def en_segundo_plano(funcion, *args, **kwargs) -> None:
    if not settings.CORREO_ASINCRONO:
        _ejecutar(funcion, args, kwargs)
        return
    _hilos.submit(_ejecutar, funcion, args, kwargs)
