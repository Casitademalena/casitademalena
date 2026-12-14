"""
Borra TODA la información de notas y boletines de prueba y deja una demo nueva con propósitos y evidencias de
aprendizaje para los niños que ya están matriculados. Pensado para una plataforma que solo tiene datos de prueba.

- Borra: boletines, calificaciones, evidencias, asignaciones de propósitos y los propósitos/dimensiones viejos.
- Crea: los 3 propósitos de la demo, su docente en cada curso, evidencias por nivel y calificaciones
  («Logrado» / «En proceso») para cada niño. Los periodos terminados quedan aprobados; el periodo en curso, en
  diligenciamiento.
- No toca: estudiantes, matrículas, acudientes, usuarios, cursos, periodos, asistencia, pagos, mensajes, observador,
  certificados ni documentos. Las tareas se pasan al propósito nuevo más parecido.
"""
import random

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from academico.models import (
    AsignacionDocente, CalificacionEvidencia, ConfiguracionColegio, Curso, EvidenciaAprendizaje, EvidenciaGrado, InformePeriodo,
    Materia, Matricula, Periodo, Tarea,
)
from cuentas.models import Usuario

from .cargar_demo import EVIDENCIAS, plan_de_grados, P_COMUNICADORES, P_DISFRUTAN, P_IDENTIDAD, PROPOSITOS

OBSERVACIONES = [
    "Excelente proceso durante el periodo.", "Avanza con entusiasmo; seguir reforzando la lectura en casa.",
    "Muy buena actitud y participación en clase.", "Se destaca por su compañerismo.",
]


def _proposito_parecido(nombre):
    """Para no perder las tareas: dimensión vieja → propósito nuevo más cercano."""
    n = nombre.lower()
    if any(x in n for x in ("comunica", "ingl", "estétic", "estetic", "lengua")):
        return P_COMUNICADORES
    if any(x in n for x in ("corporal", "socio", "afectiv", "comportamiento", "espiritual", "identidad")):
        return P_IDENTIDAD
    return P_DISFRUTAN


def ya_reiniciado():
    return ConfiguracionColegio.objects.filter(demo_boletines__isnull=False).exists()


class Command(BaseCommand):
    help = ("Borra todas las notas y boletines de prueba y carga una demo nueva por propósitos y evidencias para los "
            "niños matriculados. Exige --confirmar.")

    def add_arguments(self, parser):
        parser.add_argument("--confirmar", action="store_true", help="Sin esto solo muestra qué se borraría.")

    def handle(self, *args, confirmar=False, **opts):
        for nombre, n in {
            "boletines (informes de periodo)": InformePeriodo.objects.count(),
            "calificaciones de evidencias": CalificacionEvidencia.objects.count(),
            "evidencias de aprendizaje": EvidenciaAprendizaje.objects.count(),
            "propósitos asignados a docentes": AsignacionDocente.objects.count(),
            "propósitos/dimensiones": Materia.objects.count(),
        }.items():
            self.stdout.write(f"  {nombre}: {n}")
        if not confirmar:
            raise CommandError("No se borró nada. Vuelve a correrlo con --confirmar.")

        hoy, ahora = timezone.localdate(), timezone.now()
        rectora = (Usuario.objects.filter(rol="ADMIN", is_active=True).order_by("id").first()
                   or Usuario.objects.filter(is_superuser=True).order_by("id").first())
        area = {"comunicacion": Usuario.objects.filter(username="docente5", rol="DOCENTE").first(),
                "corporal": Usuario.objects.filter(username="docente6", rol="DOCENTE").first()}
        cualquiera = Usuario.objects.filter(rol="DOCENTE", is_active=True).order_by("id").first()

        with transaction.atomic():
            CalificacionEvidencia.objects.all().delete()
            InformePeriodo.objects.all().delete()
            EvidenciaAprendizaje.objects.all().delete()
            AsignacionDocente.objects.all().delete()

            nuevos = {}
            for orden, (nombre, _) in enumerate(PROPOSITOS, start=1):
                m, _ = Materia.objects.update_or_create(nombre=nombre, defaults={"orden": orden, "activa": True})
                nuevos[nombre] = m
            for t in Tarea.objects.exclude(materia__in=nuevos.values()).select_related("materia"):
                t.materia = nuevos[_proposito_parecido(t.materia.nombre)]
                t.save(update_fields=["materia"])
            Materia.objects.exclude(pk__in=[m.pk for m in nuevos.values()]).delete()

            evidencias, calif, informes, por_curso = [], [], [], {}
            cursos = list(Curso.objects.select_related("anio", "grado", "director"))
            for c in cursos:
                nivel = c.grado.nombre if c.grado and c.grado.nombre in EVIDENCIAS else "Transición"
                for nombre, quien in PROPOSITOS:
                    docente = area.get(quien) or c.director or cualquiera
                    if docente is None:
                        continue
                    AsignacionDocente.objects.create(curso=c, materia=nuevos[nombre], docente=docente)
                    for orden, texto in enumerate(EVIDENCIAS[nivel][nombre], start=1):
                        ev = EvidenciaAprendizaje(curso=c, materia=nuevos[nombre], texto=texto, orden=orden)
                        evidencias.append(ev)
                        por_curso.setdefault(c.pk, []).append((ev, docente))
            EvidenciaAprendizaje.objects.bulk_create(evidencias, batch_size=1000)
            EvidenciaGrado.objects.all().delete()
            plan_de_grados(nuevos)

            for c in cursos:
                periodos = list(Periodo.objects.filter(anio=c.anio).order_by("numero"))
                actual = next((p for p in periodos if not p.cerrado), None) if c.anio.activo else None
                for m in Matricula.objects.filter(curso=c).exclude(estado=Matricula.Estado.PENDIENTE).select_related("estudiante"):
                    rng = random.Random(f"{m.estudiante.documento}-{c.anio.nombre}")
                    habilidad = rng.randint(55, 95)
                    for p in periodos:
                        if c.anio.activo and ((actual and p.numero > actual.numero) or (p.fecha_inicio and p.fecha_inicio > hoy)):
                            continue  # periodos que aún no llegan
                        for ev, docente in por_curso.get(c.pk, []):
                            logrado = rng.randint(0, 100) < habilidad + p.numero * 5
                            calif.append(CalificacionEvidencia(
                                matricula=m, evidencia=ev, periodo=p, registrada_por=docente,
                                valor=CalificacionEvidencia.Valor.LOGRADO if logrado else CalificacionEvidencia.Valor.EN_PROCESO))
                        aprobado = not (c.anio.activo and actual is not None and p.pk == actual.pk)
                        informes.append(InformePeriodo(
                            matricula=m, periodo=p,
                            estado=InformePeriodo.Estado.APROBADO if aprobado else InformePeriodo.Estado.BORRADOR,
                            observaciones=rng.choice(OBSERVACIONES) if aprobado else "",
                            enviado_por=c.director if aprobado else None, enviado_en=ahora if aprobado else None,
                            aprobado_por=rectora if aprobado else None, aprobado_en=ahora if aprobado else None,
                        ))
            CalificacionEvidencia.objects.bulk_create(calif, batch_size=1000)
            InformePeriodo.objects.bulk_create(informes, batch_size=1000)
            cfg = ConfiguracionColegio.obtener()
            ConfiguracionColegio.objects.filter(pk=cfg.pk).update(demo_boletines=ahora)

        self.stdout.write(self.style.SUCCESS(
            f"Listo: notas y boletines de prueba reiniciados. {len(PROPOSITOS)} propósitos, {len(evidencias)} evidencias, "
            f"{len(calif)} calificaciones y {len(informes)} boletines (periodos terminados aprobados; el periodo en curso, "
            f"en diligenciamiento)."))
