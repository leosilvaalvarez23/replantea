from django.conf import settings

from .models import Empresa


class EmpresaMiddleware:
    """Resuelve la empresa a partir del subdominio: vyp.portal.co → Empresa(subdominio='vyp').

    Cuando no hay subdominio reconocido (ej. el dominio raíz de Replantea), deja
    request.empresa = None y deja que cada vista decida qué hacer.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request.empresa = None
        if not request.path.startswith(("/admin", "/static", "/media")):
            request.empresa = self._resolver(request)
        return self.get_response(request)

    def _resolver(self, request):
        host = request.get_host().split(":")[0].lower()
        dominio = getattr(settings, "PORTAL_DOMINIO", "").lower()
        if not dominio:
            return None
        sub = host[: -len(dominio) - 1] if host.endswith("." + dominio) else ""
        if not sub:
            sub = getattr(settings, "EMPRESA_POR_DEFECTO", "")
        if not sub:
            return None
        try:
            return Empresa.objects.get(subdominio=sub, activa=True)
        except Empresa.DoesNotExist:
            return None
