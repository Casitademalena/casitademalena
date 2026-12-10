from django.urls import path

from . import views

urlpatterns = [
    path("documentos/", views.lista, name="documentos"),
    path("documentos/<int:doc_id>/", views.descargar, name="documento"),
    path("documentos/<int:doc_id>/cambiar/", views.cambiar, name="documento_cambiar"),
]
