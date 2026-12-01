from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("proyectos", "0001_initial"),
    ]

    operations = [
        migrations.RemoveField(
            model_name="proyectoconfig",
            name="tasa_vpn",
        ),
        migrations.AlterField(
            model_name="proyectoconfig",
            name="metodo",
            field=models.CharField(default="liquidacion", max_length=20),
        ),
    ]
