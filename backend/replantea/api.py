from typing import List, Optional

from django.contrib.auth import authenticate, login, logout
from django.core.cache import cache
from django.middleware.csrf import get_token
from ninja import NinjaAPI, Schema
from ninja.errors import HttpError

from replantea.auth import AuthRol, asesor_o_gerente, cualquier_usuario, solo_gerente

solo_admin = AuthRol("administrador")
from solicitudes.api import comprador as comprador_router
from solicitudes.api import router as solicitudes_router
from solicitudes.servicios import ErrorNegocio
from recaudos.api import router as recaudos_router
from recaudos.servicios import ErrorRecaudo

api = NinjaAPI(title="Replantea API", version="0.3.0", docs_url="/docs")


@api.exception_handler(ErrorNegocio)
def _error_negocio(request, exc: ErrorNegocio):
    cuerpo = {"detail": exc.mensaje}
    if exc.detalle:
        cuerpo["errores"] = exc.detalle
    return api.create_response(request, cuerpo, status=exc.status)


api.add_router("/solicitudes", solicitudes_router)
api.add_router("/comprador", comprador_router)
api.add_router("/recaudos", recaudos_router)


@api.exception_handler(ErrorRecaudo)
def _error_recaudo(request, exc: ErrorRecaudo):
    return api.create_response(request, {"detail": exc.mensaje, **exc.extra}, status=exc.status)


# ---------------------------------------------------------------------------
# Schemas
# ---------------------------------------------------------------------------


class PagoSchema(Schema):
    fecha: str
    valor: float


class EvaluarRequest(Schema):
    pactado: List[PagoSchema]
    recaudo: List[PagoSchema] = []
    propuesta: List[PagoSchema]
    proyecto_id: int
    valor_venta: float


class LoginIn(Schema):
    username: str
    password: str


# ---------------------------------------------------------------------------
# Sesión
# ---------------------------------------------------------------------------

LOGIN_MAX_FALLOS = 5
LOGIN_BLOQUEO_SEGUNDOS = 15 * 60


def _usuario(u) -> dict:
    return {"id": u.id, "username": u.username, "nombre": u.get_full_name() or u.username, "rol": u.rol}


@api.get("/health")
def health(request):
    return {"status": "ok", "version": "0.3.0"}


@api.get("/auth/csrf", tags=["auth"])
def csrf(request):
    """Entrega el token CSRF (y fija su cookie). El navegador lo envía en X-CSRFToken al modificar datos."""
    return {"csrf": get_token(request)}


@api.post("/auth/login", tags=["auth"])
def login_view(request, datos: LoginIn):
    ip = request.META.get("HTTP_X_FORWARDED_FOR", "").split(",")[0].strip() or request.META.get("REMOTE_ADDR", "")
    clave = f"login:{ip}:{datos.username.strip().lower()}"
    if cache.get(clave, 0) >= LOGIN_MAX_FALLOS:
        raise HttpError(429, "Demasiados intentos. Espera unos minutos e inténtalo de nuevo.")
    user = authenticate(request, username=datos.username.strip(), password=datos.password)
    if user is None or not user.is_active:
        cache.add(clave, 0, timeout=LOGIN_BLOQUEO_SEGUNDOS)
        try:
            cache.incr(clave)
        except ValueError:
            cache.set(clave, 1, timeout=LOGIN_BLOQUEO_SEGUNDOS)
        raise HttpError(401, "Usuario o contraseña incorrectos.")
    cache.delete(clave)
    login(request, user)
    return _usuario(user)


@api.post("/auth/logout", auth=cualquier_usuario, tags=["auth"])
def logout_view(request):
    logout(request)
    return {"ok": True}


@api.get("/auth/yo", auth=cualquier_usuario, tags=["auth"])
def yo(request):
    return _usuario(request.auth)


# ---------------------------------------------------------------------------
# Proyectos
# ---------------------------------------------------------------------------

CAMPOS_PROYECTO = (
    "id", "id_imx", "nombre", "tasa_cia", "tasa_cliente",
    "tope_pct", "umbral_pct", "cuota_min", "concepto", "concepto_abono", "dias_gracia", "interes_minimo", "activo",
)


@api.get("/proyectos", auth=cualquier_usuario, tags=["proyectos"])
def get_proyectos(request, todos: bool = False):
    from proyectos.models import ProyectoConfig
    # Solo gerencia ve los inactivos; las tasas las ven asesores y gerentes (no el comprador)
    if todos and request.auth.rol not in ("gerente", "administrador"):
        raise HttpError(403, "Solo gerencia puede ver los proyectos inactivos.")
    qs = ProyectoConfig.objects.all() if todos else ProyectoConfig.objects.filter(activo=True)
    return list(qs.values(*CAMPOS_PROYECTO))


class ProyectoUpdateSchema(Schema):
    tasa_cia: Optional[float] = None
    tasa_cliente: Optional[float] = None
    tope_pct: Optional[float] = None
    umbral_pct: Optional[float] = None
    cuota_min: Optional[int] = None
    concepto: Optional[str] = None
    concepto_abono: Optional[str] = None
    dias_gracia: Optional[int] = None
    interes_minimo: Optional[int] = None
    activo: Optional[bool] = None


@api.post("/proyectos/sincronizar", auth=solo_gerente, tags=["proyectos"])
def sincronizar_proyectos(request):
    from proyectos.models import ProyectoConfig
    from imx_client import fetch_proyectos
    proyectos_imx = _imx(fetch_proyectos)
    nuevos = []
    for p in proyectos_imx:
        _, creado = ProyectoConfig.objects.get_or_create(
            id_imx=p["id"],
            defaults={"nombre": p["nombre_proyecto"], "activo": False},
        )
        if creado:
            nuevos.append(p["nombre_proyecto"])
    return {"sincronizados": len(proyectos_imx), "nuevos": len(nuevos), "nombres_nuevos": nuevos}


@api.patch("/proyectos/{proyecto_id}", auth=solo_gerente, tags=["proyectos"])
def update_proyecto(request, proyecto_id: int, data: ProyectoUpdateSchema):
    from proyectos.models import ProyectoConfig
    try:
        p = ProyectoConfig.objects.get(id=proyecto_id)
    except ProyectoConfig.DoesNotExist:
        raise HttpError(404, "Proyecto no encontrado")
    campos = data.dict(exclude_unset=True)

    for k in ("tasa_cia", "tasa_cliente"):
        if k in campos and not (0 <= campos[k] <= 0.1):
            raise HttpError(422, f"{k}: debe estar entre 0 y 10 % mensual.")
    for k in ("tope_pct", "umbral_pct"):
        if k in campos and not (0 <= campos[k] <= 0.2):
            raise HttpError(422, f"{k}: debe estar entre 0 y 20 % del valor de venta.")
    if "dias_gracia" in campos and not (0 <= campos["dias_gracia"] <= 30):
        raise HttpError(422, "dias_gracia: debe estar entre 0 y 30 días.")
    if "interes_minimo" in campos and not (0 <= campos["interes_minimo"] <= 1_000_000):
        raise HttpError(422, "interes_minimo: debe estar entre 0 y 1.000.000 de pesos.")
    if "cuota_min" in campos and campos["cuota_min"] < 0:
        raise HttpError(422, "cuota_min: no puede ser negativa.")
    for k in ("concepto", "concepto_abono"):
        if k in campos:
            campos[k] = (campos[k] or "").strip()
            if not campos[k]:
                raise HttpError(422, f"{k}: no puede quedar vacío.")
    umbral = campos.get("umbral_pct", p.umbral_pct)
    tope = campos.get("tope_pct", p.tope_pct)
    if umbral > tope:
        raise HttpError(422, "El umbral de aprobación no puede superar el tope de descuento.")

    for k, v in campos.items():
        setattr(p, k, v)
    p.save()
    return {"ok": True}


# ---------------------------------------------------------------------------
# Usuarios
# ---------------------------------------------------------------------------



def _u(u) -> dict:
    return {
        "id": u.id, "username": u.username,
        "nombre": u.first_name, "apellido": u.last_name,
        "nombre_completo": u.get_full_name() or u.username,
        "rol": u.rol, "activo": u.is_active,
    }


class UsuarioCreateIn(Schema):
    username: str
    nombre: str
    apellido: str
    rol: str
    password: str


class UsuarioUpdateIn(Schema):
    nombre: Optional[str] = None
    apellido: Optional[str] = None
    rol: Optional[str] = None
    activo: Optional[bool] = None


ROLES_VALIDOS = {"administrador", "gerente", "asesor"}


@api.get("/usuarios", auth=solo_admin, tags=["usuarios"])
def listar_usuarios(request):
    from usuarios.models import Usuario
    return [_u(u) for u in Usuario.objects.order_by("first_name", "last_name", "username")]


@api.post("/usuarios", auth=solo_admin, tags=["usuarios"])
def crear_usuario(request, datos: UsuarioCreateIn):
    from usuarios.models import Usuario
    from django.contrib.auth.password_validation import validate_password
    from django.core.exceptions import ValidationError as DjValError
    if datos.rol not in ROLES_VALIDOS:
        raise HttpError(422, f"Rol inválido. Usa: {', '.join(ROLES_VALIDOS)}.")
    if Usuario.objects.filter(username=datos.username.strip()).exists():
        raise HttpError(409, "Ya existe un usuario con ese nombre de usuario.")
    try:
        validate_password(datos.password)
    except DjValError as e:
        raise HttpError(422, " ".join(e.messages))
    u = Usuario(username=datos.username.strip(), first_name=datos.nombre.strip(),
                last_name=datos.apellido.strip(), rol=datos.rol)
    u.set_password(datos.password)
    u.save()
    return _u(u)


@api.patch("/usuarios/{usuario_id}", auth=solo_admin, tags=["usuarios"])
def actualizar_usuario(request, usuario_id: int, datos: UsuarioUpdateIn):
    from usuarios.models import Usuario
    try:
        u = Usuario.objects.get(pk=usuario_id)
    except Usuario.DoesNotExist:
        raise HttpError(404, "Usuario no encontrado.")
    if u.pk == request.auth.pk and datos.activo is False:
        raise HttpError(409, "No puedes desactivarte a ti mismo.")
    if datos.rol is not None and datos.rol not in ROLES_VALIDOS:
        raise HttpError(422, f"Rol inválido. Usa: {', '.join(ROLES_VALIDOS)}.")
    if datos.nombre is not None:
        u.first_name = datos.nombre.strip()
    if datos.apellido is not None:
        u.last_name = datos.apellido.strip()
    if datos.rol is not None:
        u.rol = datos.rol
    if datos.activo is not None:
        u.is_active = datos.activo
    u.save()
    return _u(u)


@api.post("/usuarios/{usuario_id}/reset_password", auth=solo_admin, tags=["usuarios"])
def reset_password(request, usuario_id: int):
    from usuarios.models import Usuario
    import secrets as _s
    try:
        u = Usuario.objects.get(pk=usuario_id)
    except Usuario.DoesNotExist:
        raise HttpError(404, "Usuario no encontrado.")
    nueva = _s.token_urlsafe(10)
    u.set_password(nueva)
    u.save()
    return {"password_temporal": nueva}


# ---------------------------------------------------------------------------
# IngeMAX (proxy; el token nunca sale del servidor)
# ---------------------------------------------------------------------------

def _imx(llamada):
    try:
        return llamada()
    except ValueError as e:
        raise HttpError(503, str(e))
    except Exception as e:
        raise HttpError(502, f"Error IngeMAX: {e}")


@api.get("/negocios", auth=asesor_o_gerente, tags=["ingemax"])
def get_negocios(request, proyecto_id: int = 1):
    from imx_client import fetch_negocios
    return _imx(lambda: fetch_negocios(proyecto_id))


@api.get("/negocio/{id_venta}", auth=asesor_o_gerente, tags=["ingemax"])
def get_negocio(request, id_venta: int, proyecto_id: int = 1):
    from imx_client import fetch_negocio
    n = _imx(lambda: fetch_negocio(proyecto_id, id_venta))
    if n is None:
        raise HttpError(404, f"Negocio {id_venta} no encontrado en proyecto {proyecto_id}")
    return n


# ---------------------------------------------------------------------------
# Motor
# ---------------------------------------------------------------------------

@api.post("/evaluar", auth=asesor_o_gerente, tags=["motor"])
def evaluar_propuesta(request, req: EvaluarRequest):
    from proyectos.models import ProyectoConfig
    from engine.engine import ConfigProyecto, evaluar

    try:
        proyecto = ProyectoConfig.objects.get(id_imx=req.proyecto_id, activo=True)
    except ProyectoConfig.DoesNotExist:
        raise HttpError(404, "Proyecto no encontrado")

    cfg = ConfigProyecto(
        tasa_cia=proyecto.tasa_cia,
        tasa_cliente=proyecto.tasa_cliente,
        tope_pct=proyecto.tope_pct,
        umbral_pct=proyecto.umbral_pct,
        cuota_min=proyecto.cuota_min,
        concepto=proyecto.concepto,
        concepto_abono=proyecto.concepto_abono,
        dias_gracia=proyecto.dias_gracia,
    )
    pactado = [{"fecha": p.fecha, "valor": p.valor} for p in req.pactado]
    recaudo = [{"fecha": p.fecha, "valor": p.valor} for p in req.recaudo]
    propuesta = [{"fecha": p.fecha, "valor": p.valor} for p in req.propuesta]
    res = evaluar(pactado, recaudo, propuesta, cfg, req.valor_venta)
    return {
        "ajuste_calculado": res.ajuste_calculado,
        "ajuste": res.ajuste,
        "topado": res.topado,
        "tope": res.tope,
        "requiere_aprobacion": res.requiere_aprobacion,
    }
