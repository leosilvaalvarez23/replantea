"""Comando de siembra: crea o actualiza la empresa VyP con sus imágenes y token.

Uso:
    python manage.py sembrar_empresa vyp

El token se lee de la variable de entorno IMX_TOKEN_VYP (nunca en el código).
Las imágenes se toman de <RAIZ>/seed/vyp/ (logo_web.png, login_web.jpg).
Es idempotente: si la empresa ya existe, actualiza los campos que cambien.
"""
import os
from pathlib import Path

from django.conf import settings
from django.core.files import File
from django.core.management.base import BaseCommand, CommandError


EMPRESAS = {
    "vyp": {
        "nombre": "Viviendas y Proyectos",
        "dominio": os.environ.get("DOMINIO_VYP", "portal.vyp.co"),
        "imx_url_base": os.environ.get("IMX_URL_VYP", "https://comercial-vyp.gerpro.co"),
        "token_env": "IMX_TOKEN_VYP",
        "color_primario": "#243F4E",
        "color_acento": "#8C9396",
        "mensaje_bienvenida": "Consulta el estado de cuenta de tu inmueble",
        "logo_archivo": "logo_web.png",
        "login_archivo": "login_web.jpg",
        "correo_contacto": "",
        "telefono_contacto": "",
        "portal_activo": True,
        "replantea_activo": False,
    },
}


class Command(BaseCommand):
    help = "Crea o actualiza una empresa del portal (vyp, …)"

    def add_arguments(self, parser):
        parser.add_argument(
            "empresa_key",
            choices=list(EMPRESAS.keys()),
            help="Identificador de la empresa a sembrar",
        )
        parser.add_argument(
            "--forzar-imagenes",
            action="store_true",
            help="Reemplaza las imágenes aunque ya existan",
        )

    def handle(self, *args, **options):
        empresa_key = options["empresa_key"]
        cfg = EMPRESAS[empresa_key]

        token = os.environ.get(cfg["token_env"], "").strip()
        if not token:
            raise CommandError(
                f"Variable de entorno {cfg['token_env']} vacía. "
                "Ponla en .env o expórtala antes de correr el comando."
            )

        from empresas.models import Empresa

        empresa, creada = Empresa.objects.get_or_create(
            dominio=cfg["dominio"],
            defaults={"nombre": cfg["nombre"]},
        )
        accion = "Creada" if creada else "Actualizada"

        empresa.nombre = cfg["nombre"]
        empresa.imx_url_base = cfg["imx_url_base"]
        empresa.color_primario = cfg["color_primario"]
        empresa.color_acento = cfg["color_acento"]
        empresa.mensaje_bienvenida = cfg["mensaje_bienvenida"]
        empresa.correo_contacto = cfg["correo_contacto"]
        empresa.telefono_contacto = cfg["telefono_contacto"]
        empresa.portal_activo = cfg["portal_activo"]
        empresa.replantea_activo = cfg["replantea_activo"]
        empresa.activa = True
        empresa.imx_token = token

        seed_dir = Path(settings.BASE_DIR).parent / "seed" / empresa_key

        def _cargar_imagen(campo_actual, nombre_archivo, nombre_campo):
            if campo_actual and not options["forzar_imagenes"]:
                self.stdout.write(f"  {nombre_campo}: ya existe (--forzar-imagenes para reemplazar)")
                return
            ruta = seed_dir / nombre_archivo
            if not ruta.exists():
                self.stderr.write(f"  {nombre_campo}: no se encontró {ruta}")
                return
            with open(ruta, "rb") as f:
                getattr(empresa, nombre_campo).save(nombre_archivo, File(f), save=False)
            self.stdout.write(f"  {nombre_campo}: cargado desde {ruta}")

        _cargar_imagen(empresa.logo, cfg["logo_archivo"], "logo")
        _cargar_imagen(empresa.imagen_login, cfg["login_archivo"], "imagen_login")

        empresa.save()

        self.stdout.write(
            self.style.SUCCESS(
                f"{accion} empresa '{empresa.nombre}'\n"
                f"  Dominio: {empresa.dominio}\n"
                f"  URL IngeMAX: {empresa.imx_url_base}\n"
                f"  Token cifrado: {bool(empresa.imx_token_cifrado)}\n"
                f"  Portal activo: {empresa.portal_activo}\n"
                f"  Replantea activo: {empresa.replantea_activo}\n"
                f"  URL: {empresa.url}"
            )
        )
