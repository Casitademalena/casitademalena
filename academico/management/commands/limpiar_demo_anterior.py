"""
Quita los datos de la demo de la versión 1 (primaria: Quinto A, Sexto B, Matemáticas, Sociales...).
No toca nada más. Por defecto solo muestra lo que borraría; para borrar: --confirmar
"""
from django.core.management.base import BaseCommand
from django.db import transaction

from academico.models import (
    AsignacionDocente, Asistencia, CalificacionLogro, Curso, Grado, HistorialNota, InformePeriodo, Logro, Materia,
    Matricula, Nota, NotaParcial, Prematricula, Tarea,
)

CURSOS_V1 = ["Quinto A", "Sexto B", "Sexto A"]
MATERIAS_V1 = ["Matemáticas", "Lengua Castellana", "Ciencias Naturales", "Inglés", "Sociales"]
GRADOS_V1 = ["Cuarto", "Quinto", "Sexto", "Séptimo"]


class Command(BaseCommand):
    help = "Muestra (o con --confirmar, borra) los cursos, materias y grados de la demo anterior de primaria."

    def add_arguments(self, parser):
        parser.add_argument("--confirmar", action="store_true", help="Borra de verdad. Sin esto solo muestra el resumen.")

    def handle(self, *args, confirmar=False, **opts):
        from pagos.models import Pago, RegistroPago

        cursos = Curso.objects.filter(nombre__in=CURSOS_V1)
        materias = Materia.objects.filter(nombre__in=MATERIAS_V1)
        grados = Grado.objects.filter(nombre__in=GRADOS_V1)
        mats = Matricula.objects.filter(curso__in=cursos)
        notas = Nota.objects.filter(matricula__in=mats) | Nota.objects.filter(materia__in=materias)
        pasos = [
            ("historial de notas", HistorialNota.objects.filter(nota__in=notas)),
            ("notas de periodo", notas),
            ("notas parciales", NotaParcial.objects.filter(matricula__in=mats) | NotaParcial.objects.filter(materia__in=materias)),
            ("calificaciones de logros", CalificacionLogro.objects.filter(matricula__in=mats) | CalificacionLogro.objects.filter(logro__materia__in=materias)),
            ("logros", Logro.objects.filter(curso__in=cursos) | Logro.objects.filter(materia__in=materias)),
            ("boletines de periodo", InformePeriodo.objects.filter(matricula__in=mats)),
            ("asistencia", Asistencia.objects.filter(matricula__in=mats)),
            ("pagos", Pago.objects.filter(matricula__in=mats)),
            ("historial de pagos", RegistroPago.objects.filter(matricula__in=mats)),
            ("tareas", Tarea.objects.filter(curso__in=cursos) | Tarea.objects.filter(materia__in=materias)),
            ("asignaciones de docentes", AsignacionDocente.objects.filter(curso__in=cursos) | AsignacionDocente.objects.filter(materia__in=materias)),
            ("prematrículas a grados de primaria", Prematricula.objects.filter(grado__in=grados)),
            ("matrículas", mats),
            ("cursos", cursos),
            ("materias", materias),
            ("grados", grados),
        ]
        for nombre, qs in pasos:
            self.stdout.write(f"  {nombre}: {qs.distinct().count()}")
        if not confirmar:
            self.stdout.write(self.style.WARNING("Nada se borró. Si el resumen está bien, repite con --confirmar."))
            return
        with transaction.atomic():
            for _, qs in pasos:
                qs.model.objects.filter(pk__in=list(qs.values_list("pk", flat=True))).delete()
        self.stdout.write(self.style.SUCCESS("Datos de la demo anterior eliminados. Los estudiantes y familias se conservan."))
