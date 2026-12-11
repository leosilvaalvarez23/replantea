from django.contrib.auth.models import AbstractUser
from django.db import models


class Usuario(AbstractUser):
    ROL_CHOICES = [
        ("administrador", "Administrador"),
        ("gerente", "Gerente"),
        ("asesor", "Asesor"),
    ]
    rol = models.CharField(max_length=20, choices=ROL_CHOICES, default="asesor")
    # Null = super admin (acceso a todas las empresas desde /admin/)
    empresa = models.ForeignKey(
        "empresas.Empresa",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="usuarios",
        help_text="Empresa a la que pertenece. Vacío = administrador global.",
    )

    class Meta:
        verbose_name = "Usuario"
        verbose_name_plural = "Usuarios"

    def save(self, *args, **kwargs):
        if self.is_superuser:
            self.rol = "administrador"
        super().save(*args, **kwargs)

    def __str__(self):
        empresa = f" · {self.empresa}" if self.empresa_id else ""
        return f"{self.get_full_name() or self.username} ({self.get_rol_display()}){empresa}"
