import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    """Reconstruida para coincidir con el esquema en producción (campo subdominio)."""

    initial = True
    dependencies = []

    operations = [
        migrations.CreateModel(
            name="Empresa",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("nombre", models.CharField(max_length=120)),
                ("subdominio", models.SlugField(max_length=40, unique=True)),
                ("activa", models.BooleanField(default=True)),
                ("logo", models.ImageField(upload_to="empresas/logos/")),
                ("imagen_login", models.ImageField(help_text="Foto del lado izquierdo del ingreso", upload_to="empresas/login/")),
                ("color_primario", models.CharField(default="#243F4E", max_length=7)),
                ("color_acento", models.CharField(default="#8C9396", max_length=7)),
                ("mensaje_bienvenida", models.CharField(default="Consulta el estado de cuenta de tu inmueble", max_length=160)),
                ("imx_url_base", models.URLField(help_text="https://comercial-xxx.gerpro.co")),
                ("imx_token_cifrado", models.TextField(blank=True, editable=False)),
                ("correo_contacto", models.EmailField(blank=True, max_length=254)),
                ("telefono_contacto", models.CharField(blank=True, max_length=40)),
                ("creada", models.DateTimeField(auto_now_add=True)),
            ],
            options={"ordering": ["nombre"]},
        ),
    ]
