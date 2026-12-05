from pathlib import Path

from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.http import FileResponse, Http404
from django.shortcuts import redirect
from django.urls import include, path

from replantea.api import api

admin.site.site_header = "Replantea — Administración"

# Pantallas SPA de Replantea (asesor/gerente/comprador)
APP = Path(settings.BASE_DIR).parent / "prototipo" / "v2"


def _archivo(ruta: str, **cabeceras):
    destino = (APP / ruta).resolve()
    if APP.resolve() not in destino.parents or not destino.is_file():
        raise Http404()
    respuesta = FileResponse(open(destino, "rb"))
    for k, v in cabeceras.items():
        respuesta[k.replace("_", "-")] = v
    return respuesta


def app(request, ruta):
    return _archivo(ruta, Cache_Control="no-cache")


def pagina_comprador(request, token):
    return _archivo("comprador.html", Cache_Control="no-store", Referrer_Policy="no-referrer")


def inicio(request):
    if getattr(request, "empresa", None):
        return redirect("/ingresar/")
    return redirect("/app/login.html")


urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/", api.urls),
    path("app/<path:ruta>", app),
    path("comprador/<str:token>", pagina_comprador),
    # Portal de clientes (autenticación y vistas del comprador)
    path("", include("cuentas.urls")),
    path("", include("portal.urls")),
    path("", inicio),
] + static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
