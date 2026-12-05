from django.urls import path

from . import views

app_name = "cuentas"

urlpatterns = [
    path("ingresar/", views.ingreso, name="ingreso"),
    path("ingresar/codigo/", views.codigo, name="codigo"),
    path("ingresar/reenviar/", views.reenviar, name="reenviar"),
    path("salir/", views.salir, name="salir"),
]
