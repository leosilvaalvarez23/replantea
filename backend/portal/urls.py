from django.urls import path

from . import views

app_name = "portal"

urlpatterns = [
    path("tablero/", views.tablero, name="tablero"),
    path("negocio/<int:id_negocio>/", views.detalle, name="detalle"),
    path("actualizar/", views.actualizar, name="actualizar"),
]
