from django.urls import path

from . import views

urlpatterns = [
    path("mensajes/", views.bandeja, name="mensajes"),
    path("mensajes/nuevo/", views.nuevo, name="mensajes_nuevo"),
    path("mensajes/envio/<int:envio_id>/", views.envio, name="mensajes_envio"),
    path("mensajes/<int:hilo_id>/", views.hilo, name="mensajes_hilo"),
]
