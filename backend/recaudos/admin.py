from django.contrib import admin

from .models import ArchivoFiducia, ConceptoFiducia


@admin.register(ConceptoFiducia)
class ConceptoFiduciaAdmin(admin.ModelAdmin):
    list_display = ("fiducia", "codigo", "concepto")
    list_filter = ("fiducia",)


@admin.register(ArchivoFiducia)
class ArchivoFiduciaAdmin(admin.ModelAdmin):
    list_display = ("nombre", "fiducia", "fecha_archivo", "total_leido", "subido_por", "subido_en", "generado_en")
    list_filter = ("fiducia",)
    readonly_fields = [f.name for f in ArchivoFiducia._meta.fields]
