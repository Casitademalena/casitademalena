from django.urls import path

from . import views

urlpatterns = [
    path("gestion/certificados/", views.lista, name="certificados"),
    path("gestion/certificados/estudiante/<int:estudiante_id>/", views.emitir, name="certificado_emitir"),
    path("gestion/certificados/<int:cert_id>/anular/", views.anular, name="certificado_anular"),
    path("gestion/certificados/<int:cert_id>/eliminar/", views.eliminar, name="certificado_eliminar"),
    path("certificados/<int:cert_id>/", views.ver, name="certificado"),
    path("verificar/<uuid:codigo>/", views.verificar, name="verificar_certificado"),
    path("estudiante/<int:estudiante_id>/certificados/", views.de_estudiante, name="certificados_estudiante"),
]
