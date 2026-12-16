"""Cliente del API externo de IngeMAX (Gerpro).

Reglas importantes (ver documentación de endpoints):
- Autenticación con header IMX-TOKEN (token fijo por empresa).
- Los filtros de /estado-carteras/ se combinan con OR: aquí SOLO se consulta por documento.
- Las fechas vacías llegan como 1900-01-01.
"""
import hashlib
import json
import logging
import urllib.error
import urllib.parse
import urllib.request

from django.conf import settings
from django.core.cache import cache

from .limite import SinCupo, cupo_imx

log = logging.getLogger("portal")


class IngemaxError(Exception):
    pass


class ClienteIngemax:
    def __init__(self, empresa):
        self.empresa = empresa
        self.base = empresa.imx_url_base.rstrip("/")

    # ---------- bajo nivel ----------
    def _get(self, ruta: str, params: dict | None = None, cache_min: int | None = None):
        url = f"{self.base}/api/{ruta}"
        if params:
            url += "?" + urllib.parse.urlencode(params)
        clave = "imx:" + hashlib.sha256(f"{self.empresa.pk}:{url}".encode()).hexdigest()
        minutos = settings.IMX_CACHE_MINUTOS if cache_min is None else cache_min
        if minutos and (hit := cache.get(clave)) is not None:
            return hit

        req = urllib.request.Request(
            url, headers={"IMX-TOKEN": self.empresa.imx_token, "Accept": "application/json"}
        )
        try:
            with cupo_imx():
                # mientras esperaba turno, otro hilo pudo traer lo mismo
                if minutos and (hit := cache.get(clave)) is not None:
                    return hit
                with urllib.request.urlopen(req, timeout=30) as r:
                    datos = json.loads(r.read().decode())
        except SinCupo as e:
            log.warning("IngeMAX %s → sin cupo tras %ss", ruta, settings.IMX_ESPERA_CUPO)
            raise IngemaxError("IngeMAX está ocupado; intenta de nuevo en unos segundos.") from e
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None  # "no existe": cliente, proyecto o negocio inexistente
            log.error("IngeMAX %s → HTTP %s", ruta, e.code)
            raise IngemaxError(f"IngeMAX respondió {e.code}") from e
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as e:
            log.error("IngeMAX %s → %s", ruta, e)
            raise IngemaxError("No fue posible consultar IngeMAX") from e

        if minutos:
            cache.set(clave, datos, minutos * 60)
        return datos

    # ---------- endpoints ----------
    def cliente(self, documento: str) -> dict | None:
        """Solo devolvemos lo que el portal necesita; descartamos datos sensibles
        (ingresos, fecha de nacimiento, estado civil…)."""
        d = self._get("obtener-cliente-ext/", {"documento": documento})
        if not d or not isinstance(d, dict):
            return None
        return {
            "nombre": (d.get("nombre") or "").strip(),
            "documento": d.get("documento"),
            "correo": (d.get("correo") or "").strip().lower(),
        }

    def negocios(self, documento: str) -> list[dict]:
        d = self._get("obtener-negocios-ext/", {"documento": documento})
        return (d or {}).get("negs", []) if isinstance(d, dict) else []

    def cartera(self, documento: str) -> list[dict]:
        d = self._get("estado-carteras/", {"documento": documento})
        return d if isinstance(d, list) else []

    def imagen_proyecto(self, proyecto_id: int) -> str | None:
        d = self._get(f"obtener-imagen-proyecto-ext/{proyecto_id}/", cache_min=60 * 24)
        return (d or {}).get("imagen_base64") if isinstance(d, dict) else None

    def invalidar(self, documento: str):
        for ruta in ("obtener-negocios-ext/", "estado-carteras/", "obtener-cliente-ext/"):
            url = f"{self.base}/api/{ruta}?" + urllib.parse.urlencode({"documento": documento})
            cache.delete("imx:" + hashlib.sha256(f"{self.empresa.pk}:{url}".encode()).hexdigest())
