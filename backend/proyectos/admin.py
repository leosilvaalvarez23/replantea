from django.contrib import admin

from .models import ProyectoConfig


@admin.register(ProyectoConfig)
class ProyectoConfigAdmin(admin.ModelAdmin):
    list_display = ("nombre", "id_imx", "tasa_cia", "tasa_cliente", "tope_pct", "activo")
    list_filter = ("activo",)
    fieldsets = (
        (None, {"fields": ("nombre", "id_imx", "activo")}),
        ("Tasas", {"fields": ("tasa_cia", "tasa_cliente", "dias_gracia", "interes_minimo")}),
        ("Límites", {"fields": ("tope_pct", "umbral_pct", "cuota_min")}),
        ("Conceptos IngeMAX", {"fields": ("concepto", "concepto_abono")}),
    )
