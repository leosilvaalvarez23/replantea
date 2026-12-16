"""Archivos de pagos de las fiducias y los pagos que se cargan en IngeMAX.

El archivo original no se guarda (trae datos personales): solo su huella SHA-256,
para reconocerlo si se sube de nuevo, y los pagos leídos.
"""
from django.conf import settings
from django.db import models

FIDUCIAS = [("alianza", "Alianza"), ("davivienda", "Davivienda")]


class ConceptoFiducia(models.Model):
    """Concepto con el que sale en el Excel de carga cada código de transacción de una fiducia."""
    fiducia = models.CharField(max_length=20, choices=FIDUCIAS)
    codigo = models.CharField(max_length=20, verbose_name="Código de transacción")
    concepto = models.CharField(max_length=100)

    class Meta:
        verbose_name = "Concepto por transacción"
        verbose_name_plural = "Conceptos por transacción"
        unique_together = [("fiducia", "codigo")]
        ordering = ["fiducia", "codigo"]

    def __str__(self):
        return f"{self.get_fiducia_display()} {self.codigo} → {self.concepto}"


class ArchivoFiducia(models.Model):
    fiducia = models.CharField(max_length=20, choices=FIDUCIAS)
    nombre = models.CharField(max_length=255, verbose_name="Archivo")
    sha256 = models.CharField(max_length=64, db_index=True)
    proyecto_fiducia = models.CharField(max_length=200, blank=True)
    fecha_archivo = models.DateField(null=True, blank=True)
    total_leido = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    total_archivo = models.DecimalField(max_digits=16, decimal_places=2, null=True, blank=True)
    avisos = models.JSONField(default=list, blank=True)
    subido_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    subido_en = models.DateTimeField(auto_now_add=True)
    generado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True,
                                     blank=True, related_name="+")
    generado_en = models.DateTimeField(null=True, blank=True)
    # Un Excel por proyecto de IngeMAX: {"<id proyecto>": {"por": "...", "en": "ISO"}}
    generados = models.JSONField(default=dict, blank=True)
    # Eliminar no borra: el archivo se oculta y queda el rastro
    eliminado_en = models.DateTimeField(null=True, blank=True)
    eliminado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True,
                                      blank=True, related_name="+")

    class Meta:
        verbose_name = "Archivo de fiducia"
        verbose_name_plural = "Archivos de fiducia"
        ordering = ["-subido_en"]

    def __str__(self):
        return self.nombre


class PagoFiducia(models.Model):
    INCLUIR, OMITIR, PENDIENTE = "incluir", "omitir", "pendiente"
    DECISIONES = [(INCLUIR, "Incluir"), (OMITIR, "Omitir"), (PENDIENTE, "Por decidir")]

    archivo = models.ForeignKey(ArchivoFiducia, on_delete=models.CASCADE, related_name="pagos")
    fila = models.PositiveIntegerField()
    encargo = models.CharField(max_length=30, db_index=True)
    documento = models.CharField(max_length=30, blank=True)
    nombre = models.CharField(max_length=200, blank=True)
    fecha = models.DateField()
    valor = models.DecimalField(max_digits=16, decimal_places=2)
    codigo = models.CharField(max_length=20, blank=True)
    transaccion = models.CharField(max_length=100, blank=True)
    estado = models.CharField(max_length=10, blank=True)
    nombre_estado = models.CharField(max_length=40, blank=True)
    comprobante = models.CharField(max_length=40, blank=True, db_index=True)
    concepto = models.CharField(max_length=100, blank=True)
    # Negocio de IngeMAX al que corresponde (por encargo)
    proyecto_imx = models.IntegerField(null=True, blank=True)
    proyecto_nombre = models.CharField(max_length=200, blank=True)
    id_venta = models.IntegerField(null=True, blank=True)
    inmueble = models.CharField(max_length=100, blank=True)
    opciones = models.JSONField(default=list, blank=True)   # negocios posibles si el encargo se repite
    # Reparto: intereses de mora y capital
    interes_sugerido = models.DecimalField(max_digits=16, decimal_places=2, null=True, blank=True)
    interes = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    interes_editado = models.BooleanField(default=False)
    alertas = models.JSONField(default=list, blank=True)   # [{"codigo", "texto", "bloquea"}]
    decision = models.CharField(max_length=10, choices=DECISIONES, default=PENDIENTE)
    # Alertas que el usuario aceptó al incluir el pago; si aparece una nueva, vuelve a "por decidir"
    confirmadas = models.JSONField(default=list, blank=True)

    class Meta:
        verbose_name = "Pago de fiducia"
        verbose_name_plural = "Pagos de fiducia"
        ordering = ["archivo", "fila"]

    @property
    def capital(self):
        return self.valor - self.interes


class GeneracionExcel(models.Model):
    """Copia exacta de cada Excel de carga generado (las líneas, no el binario)."""
    archivo = models.ForeignKey(ArchivoFiducia, on_delete=models.PROTECT, related_name="generaciones")
    proyecto_imx = models.IntegerField()
    proyecto_nombre = models.CharField(max_length=200, blank=True)
    version = models.PositiveIntegerField()
    nombre_archivo = models.CharField(max_length=255)
    lineas = models.JSONField()
    pagos = models.PositiveIntegerField()
    total = models.DecimalField(max_digits=16, decimal_places=2)
    intereses = models.DecimalField(max_digits=16, decimal_places=2)
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    fecha = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Excel generado"
        verbose_name_plural = "Excel generados"
        ordering = ["-fecha"]


class EventoRecaudo(models.Model):
    """Bitácora: quién hizo qué, cuándo, y el valor anterior y nuevo."""
    ACCIONES = [
        ("subir", "Subió el archivo"), ("validar", "Validó con IngeMAX"), ("decision", "Cambió la decisión"),
        ("interes", "Cambió el interés"), ("negocio", "Eligió el negocio"), ("concepto", "Definió el concepto"),
        ("generar", "Generó el Excel"), ("descargar", "Descargó una versión anterior"), ("eliminar", "Eliminó el archivo"),
    ]
    archivo = models.ForeignKey(ArchivoFiducia, on_delete=models.PROTECT, related_name="eventos")
    pago = models.ForeignKey(PagoFiducia, on_delete=models.PROTECT, null=True, blank=True, related_name="eventos")
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    fecha = models.DateTimeField(auto_now_add=True)
    accion = models.CharField(max_length=20, choices=ACCIONES)
    antes = models.JSONField(null=True, blank=True)
    despues = models.JSONField(null=True, blank=True)
    detalle = models.JSONField(default=dict, blank=True)

    class Meta:
        verbose_name = "Evento de recaudo"
        verbose_name_plural = "Bitácora de recaudos"
        ordering = ["-fecha", "-id"]
