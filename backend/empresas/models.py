from django.conf import settings
from django.db import models

from .cifrado import cifrar, descifrar


class Empresa(models.Model):
    """Una constructora cliente del portal. Se identifica por el hostname completo."""

    nombre = models.CharField(max_length=120)
    dominio = models.CharField(
        max_length=120,
        unique=True,
        help_text="Hostname completo al que apunta el CNAME del cliente, ej. portal.vyp.co",
    )
    activa = models.BooleanField(default=True)

    # Módulos activos (independientes)
    portal_activo = models.BooleanField(
        default=True, help_text="Estado de cuenta y tablero del comprador"
    )
    replantea_activo = models.BooleanField(
        default=False, help_text="Simulador de planes de pago y flujo de firma"
    )

    # Imagen corporativa
    logo = models.ImageField(upload_to="empresas/logos/", blank=True)
    imagen_login = models.ImageField(
        upload_to="empresas/login/",
        blank=True,
        help_text="Foto del lado izquierdo del ingreso",
    )
    color_primario = models.CharField(max_length=7, default="#243F4E")
    color_acento = models.CharField(max_length=7, default="#8C9396")
    mensaje_bienvenida = models.CharField(
        max_length=160, default="Consulta el estado de cuenta de tu inmueble"
    )

    # Conexión IngeMAX
    imx_url_base = models.URLField(
        blank=True, help_text="https://comercial-xxx.gerpro.co — se puede completar después"
    )
    imx_token_cifrado = models.TextField(blank=True, editable=False)

    # Contacto que ve el comprador
    correo_contacto = models.EmailField(blank=True)
    telefono_contacto = models.CharField(max_length=40, blank=True)

    creada = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["nombre"]

    def __str__(self):
        return self.nombre

    @property
    def imx_token(self) -> str:
        return descifrar(self.imx_token_cifrado)

    @imx_token.setter
    def imx_token(self, valor: str):
        self.imx_token_cifrado = cifrar(valor)

    @property
    def url(self) -> str:
        return f"https://{self.dominio}"
