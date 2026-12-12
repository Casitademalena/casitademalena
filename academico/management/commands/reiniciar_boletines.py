"""
Borra TODA la información de notas y boletines y carga calificaciones de demostración nuevas (propósitos y evidencias
de aprendizaje) para los niños que ya están matriculados. Pensado para una plataforma que solo tiene datos de prueba.

No toca estudiantes, matrículas, acudientes, docentes, cursos, propósitos ni sus docentes, asistencia, pagos,
mensajes, observador, tareas ni certificados.
"""
import random

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from academico.models import (
    AsignacionDocente, CalificacionEvidencia, CalificacionLogro, Curso, EvidenciaAprendizaje, HistorialNota,
    InformePeriodo, Logro, Matricula, Nota, NotaParcial, Periodo,
)
from cuentas.models import Usuario

from .cargar_demo import LOGROS_NIVELES, LOGROS_TRANSICION

GENERICAS = [
    "Participa con interés en las actividades propuestas.",
    "Expresa con sus palabras lo que aprendió.",
    "Aplica lo trabajado en situaciones de la vida diaria.",
]
OBSERVACIONES = [
    "Excelente proceso durante el periodo.", "Avanza con entusiasmo; seguir reforzando la lectura en casa.",
    "Muy buena actitud y participación en clase.", "Se destaca por su compañerismo.",
]


def hay_datos_anteriores():
    """True si quedan datos del formato anterior (lo que este comando borra y que la plataforma ya no crea)."""
    return Nota.objects.exists() or Logro.objects.exists() or NotaParcial.objects.exists() or CalificacionLogro.objects.exists()


def _evidencias_de(curso, materia):
    nivel = curso.grado.nombre if curso.grado else ""
    if nivel == "Transición" and materia.nombre in LOGROS_TRANSICION:
        return [t for t, _ in LOGROS_TRANSICION[materia.nombre]]
    if materia.nombre in LOGROS_NIVELES.get(nivel, {}):
        return LOGROS_NIVELES[nivel][materia.nombre]
    return GENERICAS


class Command(BaseCommand):
    help = ("Borra todas las notas y boletines (formato anterior y nuevo, y notas parciales) y carga calificaciones "
            "de demostración por evidencias para los niños matriculados. Exige --confirmar.")

    def add_arguments(self, parser):
        parser.add_argument("--confirmar", action="store_true", help="Sin esto solo muestra qué se borraría.")

    def handle(self, *args, confirmar=False, **opts):
        conteo = {
            "boletines (informes de periodo)": InformePeriodo.objects.count(),
            "valoraciones numéricas": Nota.objects.count(),
            "historial de valoraciones": HistorialNota.objects.count(),
            "calificaciones de logros": CalificacionLogro.objects.count(),
            "logros": Logro.objects.count(),
            "notas parciales": NotaParcial.objects.count(),
            "calificaciones de evidencias": CalificacionEvidencia.objects.count(),
            "evidencias de aprendizaje": EvidenciaAprendizaje.objects.count(),
        }
        for nombre, n in conteo.items():
            self.stdout.write(f"  {nombre}: {n}")
        if not confirmar:
            raise CommandError("No se borró nada. Vuelve a correrlo con --confirmar.")

        hoy = timezone.localdate()
        ahora = timezone.now()
        rectora = Usuario.objects.filter(rol="ADMIN", is_active=True).order_by("id").first() \
            or Usuario.objects.filter(is_superuser=True).order_by("id").first()
        with transaction.atomic():
            HistorialNota.objects.all().delete()
            Nota.objects.all().delete()
            CalificacionLogro.objects.all().delete()
            Logro.objects.all().delete()
            NotaParcial.objects.all().delete()
            CalificacionEvidencia.objects.all().delete()
            InformePeriodo.objects.all().delete()
            EvidenciaAprendizaje.objects.all().delete()

            evidencias, calif, informes = [], [], []
            cursos = list(Curso.objects.select_related("anio", "grado", "director"))
            por_curso = {}
            for c in cursos:
                for a in AsignacionDocente.objects.filter(curso=c).select_related("materia", "docente"):
                    for orden, texto in enumerate(_evidencias_de(c, a.materia), start=1):
                        ev = EvidenciaAprendizaje(curso=c, materia=a.materia, texto=texto, orden=orden)
                        evidencias.append(ev)
                        por_curso.setdefault(c.pk, []).append((ev, a.docente))
            EvidenciaAprendizaje.objects.bulk_create(evidencias, batch_size=1000)

            for c in cursos:
                periodos = list(Periodo.objects.filter(anio=c.anio).order_by("numero"))
                actual = next((p for p in periodos if not p.cerrado), None) if c.anio.activo else None
                mats = Matricula.objects.filter(curso=c).exclude(estado=Matricula.Estado.PENDIENTE).select_related("estudiante")
                for m in mats:
                    rng = random.Random(f"{m.estudiante.documento}-{c.anio.nombre}")
                    habilidad = rng.randint(55, 95)
                    for p in periodos:
                        if c.anio.activo and actual and p.numero > actual.numero:
                            continue  # periodos que aún no llegan
                        if c.anio.activo and p.fecha_inicio and p.fecha_inicio > hoy:
                            continue
                        for ev, docente in por_curso.get(c.pk, []):
                            logrado = rng.randint(0, 100) < habilidad + p.numero * 5
                            calif.append(CalificacionEvidencia(
                                matricula=m, evidencia=ev, periodo=p, registrada_por=docente,
                                valor=CalificacionEvidencia.Valor.LOGRADO if logrado else CalificacionEvidencia.Valor.EN_PROCESO))
                        en_curso = c.anio.activo and actual is not None and p.pk == actual.pk
                        estado = InformePeriodo.Estado.BORRADOR if en_curso else InformePeriodo.Estado.APROBADO
                        aprobado = estado == InformePeriodo.Estado.APROBADO
                        informes.append(InformePeriodo(
                            matricula=m, periodo=p, estado=estado,
                            observaciones=rng.choice(OBSERVACIONES) if aprobado else "",
                            enviado_por=c.director if aprobado else None, enviado_en=ahora if aprobado else None,
                            aprobado_por=rectora if aprobado else None, aprobado_en=ahora if aprobado else None,
                        ))
            CalificacionEvidencia.objects.bulk_create(calif, batch_size=1000)
            InformePeriodo.objects.bulk_create(informes, batch_size=1000)

        self.stdout.write(self.style.SUCCESS(
            f"Listo: se borraron las notas y boletines anteriores. Nuevos: {len(evidencias)} evidencias de aprendizaje, "
            f"{len(calif)} calificaciones y {len(informes)} boletines (los periodos terminados quedan aprobados; "
            f"el periodo en curso, en diligenciamiento)."))
