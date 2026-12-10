from django.urls import path

from . import views

urlpatterns = [
    path("gestion/pagos/", views.inicio, name="pagos"),
    path("gestion/pagos/curso/<int:curso_id>/", views.curso, name="pagos_curso"),
    path("gestion/pagos/curso/<int:curso_id>/marcar/", views.marcar, name="pagos_marcar"),
    path("gestion/pagos/curso/<int:curso_id>/recordar/", views.recordar, name="pagos_recordar"),
    path("estudiante/<int:estudiante_id>/pagos/", views.estudiante, name="pagos_estudiante"),
]
