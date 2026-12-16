from django.db import migrations

# Los mismos conceptos que usa la macro Convertidor_Pagos_Fiducia (Davivienda);
# en Alianza solo cuenta el concepto 1 (APORTES).
INICIALES = [
    ("davivienda", "2", "Incremento Apto"),
    ("davivienda", "56", "Incremento Apto"),
    ("davivienda", "201", "Aporte Apto"),
    ("alianza", "1", "Aporte Apto"),
]


def crear(apps, schema_editor):
    Concepto = apps.get_model("recaudos", "ConceptoFiducia")
    for fiducia, codigo, concepto in INICIALES:
        Concepto.objects.get_or_create(fiducia=fiducia, codigo=codigo, defaults={"concepto": concepto})


class Migration(migrations.Migration):
    dependencies = [("recaudos", "0001_initial")]
    operations = [migrations.RunPython(crear, migrations.RunPython.noop)]
