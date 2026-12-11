from django.conf import settings

from .models import Empresa


class EmpresaMiddleware:
    """Resuelve la empresa a partir del hostname completo: portal.vyp.co → Empresa(dominio='portal.vyp.co').

    Fallback: EMPRESA_POR_DEFECTO (hostname) para desarrollo local.
    Cuando no hay empresa reconocida deja request.empresa = None.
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
        try:
            return Empresa.objects.get(dominio=host, activa=True)
        except Empresa.DoesNotExist:
            pass
        fallback = getattr(settings, "EMPRESA_POR_DEFECTO", "")
        if fallback:
            try:
                return Empresa.objects.get(dominio=fallback, activa=True)
            except Empresa.DoesNotExist:
                pass
        return None
