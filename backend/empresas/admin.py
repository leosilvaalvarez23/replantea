from django import forms
from django.contrib import admin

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
    list_display = ("nombre", "subdominio", "activa", "tiene_token")
    fieldsets = (
        (None, {"fields": ("nombre", "subdominio", "activa")}),
        ("Imagen", {"fields": ("logo", "imagen_login", "color_primario", "color_acento", "mensaje_bienvenida")}),
        ("IngeMAX", {"fields": ("imx_url_base", "token_nuevo")}),
        ("Contacto", {"fields": ("correo_contacto", "telefono_contacto")}),
    )

    @admin.display(boolean=True, description="Token")
    def tiene_token(self, obj):
        return bool(obj.imx_token_cifrado)
