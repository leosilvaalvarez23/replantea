from django.db import models


class CodigoAcceso(models.Model):
    """Código OTP de un solo uso para que un comprador inicie sesión en el portal."""

    empresa = models.ForeignKey(
        "empresas.Empresa", on_delete=models.CASCADE, related_name="codigos_acceso"
    )
    documento = models.CharField(max_length=20, db_index=True)
    codigo_hash = models.CharField(max_length=128)
    correo = models.EmailField()
    creado = models.DateTimeField(auto_now_add=True)
    expira = models.DateTimeField()
    intentos = models.PositiveSmallIntegerField(default=0)
    usado = models.BooleanField(default=False)
    ip = models.GenericIPAddressField(null=True, blank=True)

    class Meta:
        ordering = ["-creado"]
        verbose_name = "código de acceso"
        verbose_name_plural = "códigos de acceso"

    def __str__(self):
        return f"{self.empresa.subdominio}:{self.documento} ({self.creado:%d/%m/%Y %H:%M})"


class AccesoAdicional(models.Model):
    """Permite a un codeudor (no cliente principal) acceder a negocios específicos.

    El API de IngeMAX solo expone al cliente principal. El asesor registra aquí
    los codeudores que necesitan ver un negocio puntual.
    """

    empresa = models.ForeignKey(
        "empresas.Empresa", on_delete=models.CASCADE, related_name="accesos_adicionales"
    )
    documento = models.CharField(max_length=20, db_index=True)
    id_negocio = models.IntegerField()
    nota = models.CharField(max_length=200, blank=True)
    creado = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("empresa", "documento", "id_negocio")
        verbose_name = "acceso adicional"
        verbose_name_plural = "accesos adicionales"

    def __str__(self):
        return f"{self.empresa.subdominio}:{self.documento} → negocio {self.id_negocio}"
