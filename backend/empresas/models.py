from django.conf import settings
from django.db import models

from .cifrado import cifrar, descifrar


class Empresa(models.Model):
    """Una constructora cliente del portal. Se identifica por su subdominio."""

    nombre = models.CharField(max_length=120)
    subdominio = models.SlugField(
        max_length=40, unique=True, help_text="vyp → vyp.<dominio del portal>"
    )
    activa = models.BooleanField(default=True)

    # Imagen corporativa
    logo = models.ImageField(upload_to="empresas/logos/")
    imagen_login = models.ImageField(
        upload_to="empresas/login/", help_text="Foto del lado izquierdo del ingreso"
    )
    color_primario = models.CharField(max_length=7, default="#243F4E")
    color_acento = models.CharField(max_length=7, default="#8C9396")
    mensaje_bienvenida = models.CharField(
        max_length=160, default="Consulta el estado de cuenta de tu inmueble"
    )

    # Conexión IngeMAX
    imx_url_base = models.URLField(help_text="https://comercial-xxx.gerpro.co")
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
        return f"https://{self.subdominio}.{settings.PORTAL_DOMINIO}"
