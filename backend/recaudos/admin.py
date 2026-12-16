from django.contrib import admin

from .models import ArchivoFiducia, ConceptoFiducia, EventoRecaudo, GeneracionExcel


@admin.register(ConceptoFiducia)
class ConceptoFiduciaAdmin(admin.ModelAdmin):
    list_display = ("fiducia", "codigo", "concepto")
    list_filter = ("fiducia",)


@admin.register(ArchivoFiducia)
class ArchivoFiduciaAdmin(admin.ModelAdmin):
    list_display = ("nombre", "fiducia", "fecha_archivo", "total_leido", "subido_por", "subido_en", "generado_en",
                    "eliminado_en")
    list_filter = ("fiducia",)
    readonly_fields = [f.name for f in ArchivoFiducia._meta.fields]


class SoloLectura(admin.ModelAdmin):
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(EventoRecaudo)
class EventoRecaudoAdmin(SoloLectura):
    list_display = ("fecha", "usuario", "accion", "archivo", "pago", "antes", "despues")
    list_filter = ("accion",)


@admin.register(GeneracionExcel)
class GeneracionExcelAdmin(SoloLectura):
    list_display = ("fecha", "usuario", "archivo", "proyecto_nombre", "version", "pagos", "total")
