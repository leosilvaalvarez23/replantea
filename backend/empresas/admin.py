from django import forms
from django.contrib import admin
from django.utils.html import format_html

from .models import Empresa


class EmpresaForm(forms.ModelForm):
    token_nuevo = forms.CharField(
        label="Token IngeMAX",
        required=False,
        widget=forms.PasswordInput(render_value=False),
        help_text="Déjalo vacío para conservar el actual. Se guarda cifrado.",
    )

    class Meta:
        model = Empresa
        fields = "__all__"

    def save(self, commit=True):
        obj = super().save(commit=False)
        if self.cleaned_data.get("token_nuevo"):
            obj.imx_token = self.cleaned_data["token_nuevo"]
        if commit:
            obj.save()
        return obj


@admin.register(Empresa)
class EmpresaAdmin(admin.ModelAdmin):
    form = EmpresaForm
    list_display = ("nombre", "dominio", "portal_activo", "replantea_activo", "activa", "tiene_token")
    list_filter = ("portal_activo", "replantea_activo", "activa")
    readonly_fields = ("instruccion_dns", "url_portal")
    fieldsets = (
        (None, {
            "fields": ("nombre", "dominio", "activa", "instruccion_dns", "url_portal"),
        }),
        ("Módulos activos", {
            "fields": ("portal_activo", "replantea_activo"),
        }),
        ("Imagen corporativa", {
            "fields": ("logo", "imagen_login", "color_primario", "color_acento", "mensaje_bienvenida"),
            "classes": ("collapse",),
        }),
        ("Conexión IngeMAX", {
            "fields": ("imx_url_base", "token_nuevo"),
        }),
        ("Contacto", {
            "fields": ("correo_contacto", "telefono_contacto"),
            "classes": ("collapse",),
        }),
    )

    @admin.display(boolean=True, description="Token IMX")
    def tiene_token(self, obj):
        return bool(obj.imx_token_cifrado)

    @admin.display(description="Instrucción DNS para el cliente")
    def instruccion_dns(self, obj):
        if not obj.dominio:
            return "Guarda el dominio primero."
        from django.conf import settings
        ip = getattr(settings, "SERVIDOR_IP", "—")
        return format_html(
            '<code style="background:#f5f5f5;padding:4px 8px;border-radius:4px;">'
            "Crear registro A: &nbsp;<strong>{}</strong> → <strong>{}</strong>"
            "</code>",
            obj.dominio,
            ip,
        )

    @admin.display(description="URL del portal")
    def url_portal(self, obj):
        if not obj.dominio:
            return "—"
        url = obj.url
        return format_html('<a href="{}" target="_blank">{}</a>', url, url)
