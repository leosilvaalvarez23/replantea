from django.contrib import admin

from .models import AccesoAdicional, CodigoAcceso


@admin.register(CodigoAcceso)
class CodigoAccesoAdmin(admin.ModelAdmin):
    list_display = ("empresa", "documento", "correo", "creado", "expira", "intentos", "usado", "ip")
    list_filter = ("empresa", "usado")
    search_fields = ("documento", "correo")
    readonly_fields = ("codigo_hash", "creado", "ip")
    ordering = ("-creado",)


@admin.register(AccesoAdicional)
class AccesoAdicionalAdmin(admin.ModelAdmin):
    list_display = ("empresa", "documento", "id_negocio", "nota", "creado")
    list_filter = ("empresa",)
    search_fields = ("documento",)
