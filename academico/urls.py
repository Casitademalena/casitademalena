from django.urls import path

from . import exportar, gestion, panel, parciales_docente, views

urlpatterns = [
    path("", views.inicio, name="inicio"),
    path("logo/", views.logo, name="logo"),
    path("foto/<int:estudiante_id>/", views.foto_estudiante, name="foto"),
    # Portal de acudientes
    path("estudiante/<int:estudiante_id>/", views.estudiante_hub, name="estudiante"),
    path("estudiante/<int:estudiante_id>/datos/", views.datos, name="datos"),
    path("estudiante/<int:estudiante_id>/boletines/", views.boletines, name="boletines"),
    path("estudiante/<int:estudiante_id>/notas-parciales/", views.parciales, name="parciales"),
    path("estudiante/<int:estudiante_id>/tareas/", views.tareas, name="tareas"),
    path("estudiante/<int:estudiante_id>/observador/", views.observador, name="observador"),
    path("estudiante/<int:estudiante_id>/observador/<int:observacion_id>/enterado/", views.observacion_enterado, name="observacion_enterado"),
    path("estudiante/<int:estudiante_id>/asistencia/", views.asistencia, name="asistencia"),
    path("estudiante/<int:estudiante_id>/prematricula/", views.prematricula, name="prematricula"),
    # Panel de docentes y administrativos
    path("panel/", panel.panel, name="panel"),
    path("panel/calificar/", panel.calificar, name="calificar"),
    path("panel/asistencia/", panel.tomar_asistencia, name="tomar_asistencia"),
    path("gestion/exportar/", exportar.exportar, name="exportar"),
    # Navegación por año → curso → estudiante
    path("panel/boletines/", gestion.boletines, name="g_boletines"),
    path("panel/boletines/curso/<int:curso_id>/", gestion.boletines_curso, name="g_boletines_curso"),
    path("panel/boletines/curso/<int:curso_id>/estudiante/<int:matricula_id>/", gestion.calificar_estudiante, name="g_calificar_estudiante"),
    path("panel/boletines/curso/<int:curso_id>/logros/", gestion.logros, name="g_logros"),
    path("panel/boletines/curso/<int:curso_id>/imprimir/", gestion.imprimir_boletines, name="g_imprimir_boletines"),
    path("panel/boletines/copiar-anio/", gestion.copiar_anio, name="g_copiar_anio"),
    path("panel/mi-firma/", gestion.mi_firma, name="g_mi_firma"),
    path("panel/estudiantes/", gestion.estudiantes, name="g_estudiantes"),
    path("panel/estudiantes/curso/<int:curso_id>/", gestion.estudiantes_curso, name="g_estudiantes_curso"),
    path("panel/estudiantes/<int:estudiante_id>/", gestion.ficha, name="g_ficha"),
    path("panel/docentes/", gestion.docentes, name="g_docentes"),
    path("panel/docentes/<int:docente_id>/", gestion.docente_detalle, name="g_docente"),
    path("panel/notas-parciales/", parciales_docente.cursos, name="g_parciales"),
    path("panel/notas-parciales/curso/<int:curso_id>/", parciales_docente.curso, name="g_parciales_curso"),
    path("panel/notas-parciales/curso/<int:curso_id>/estudiante/<int:matricula_id>/", parciales_docente.estudiante,
         name="g_parciales_estudiante"),
    path("panel/tareas/", gestion.tareas, name="g_tareas"),
    path("panel/tareas/curso/<int:curso_id>/", gestion.tareas_curso, name="g_tareas_curso"),
    path("panel/observador/", gestion.observador, name="g_observador"),
    path("panel/asistencia/cursos/", gestion.asistencia, name="g_asistencia"),
    path("estudiante/<int:estudiante_id>/boletines/imprimir/", views.boletin_imprimir, name="boletin_imprimir"),
    path("verificar/boletin/<uuid:codigo>/", views.verificar_boletin, name="verificar_boletin"),
]
