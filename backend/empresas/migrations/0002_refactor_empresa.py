from django.db import migrations, models


class Migration(migrations.Migration):
    """
    - subdominio (SlugField 40) → dominio (CharField 120, hostname completo)
    - portal_activo / replantea_activo para activar módulos por empresa
    - logo, imagen_login, imx_url_base pasan a ser opcionales (blank=True)
    """

    dependencies = [
        ("empresas", "0001_initial"),
    ]

    operations = [
        # 1. Renombrar el campo y ampliar su tipo
        migrations.RenameField(
            model_name="empresa",
            old_name="subdominio",
            new_name="dominio",
        ),
        migrations.AlterField(
            model_name="empresa",
            name="dominio",
            field=models.CharField(
                max_length=120,
                unique=True,
                help_text="Hostname completo al que apunta el CNAME del cliente, ej. portal.vyp.co",
            ),
        ),
        # 2. Nuevos flags de módulos
        migrations.AddField(
            model_name="empresa",
            name="portal_activo",
            field=models.BooleanField(
                default=True,
                help_text="Estado de cuenta y tablero del comprador",
            ),
        ),
        migrations.AddField(
            model_name="empresa",
            name="replantea_activo",
            field=models.BooleanField(
                default=False,
                help_text="Simulador de planes de pago y flujo de firma",
            ),
        ),
        # 3. Hacer opcionales los campos de imagen y URL IMX
        migrations.AlterField(
            model_name="empresa",
            name="logo",
            field=models.ImageField(blank=True, upload_to="empresas/logos/"),
        ),
        migrations.AlterField(
            model_name="empresa",
            name="imagen_login",
            field=models.ImageField(
                blank=True,
                help_text="Foto del lado izquierdo del ingreso",
                upload_to="empresas/login/",
            ),
        ),
        migrations.AlterField(
            model_name="empresa",
            name="imx_url_base",
            field=models.URLField(
                blank=True,
                help_text="https://comercial-xxx.gerpro.co — se puede completar después",
            ),
        ),
    ]
