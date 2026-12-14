"""
Propósitos por grado.

Los propósitos y sus evidencias de aprendizaje se crean en «Propósitos» y se asignan a «Grados». Todos los cursos de
un grado los heredan: cada curso del año activo (y de los años siguientes) recibe una copia de cada evidencia del grado
(EvidenciaAprendizaje con `origen`), que es la que los docentes califican y la que sale en el boletín. Los años
anteriores no se tocan: sus boletines quedan como se emitieron.
"""
from django.db import transaction

from .models import AnioLectivo, AsignacionDocente, CalificacionEvidencia, Curso, EvidenciaAprendizaje, EvidenciaGrado


def anios_vigentes():
    """El año activo y los siguientes. Sin año activo: el más reciente."""
    activo = AnioLectivo.objects.filter(activo=True).order_by("-nombre").first()
    if activo:
        return AnioLectivo.objects.filter(nombre__gte=activo.nombre)
    return AnioLectivo.objects.order_by("-nombre")[:1]


def cursos_vigentes(grado=None):
    qs = Curso.objects.filter(anio__in=list(anios_vigentes()), grado__isnull=False)
    return qs.filter(grado=grado) if grado else qs


@transaction.atomic
def sincronizar_curso(curso):
    """
    Deja el curso con los propósitos y evidencias de su grado. Lo que ya tiene calificaciones no se borra.
    Devuelve avisos (texto) de lo que se dejó por tener calificaciones.
    """
    if not curso.grado_id or curso.anio_id not in set(anios_vigentes().values_list("pk", flat=True)):
        return []
    avisos = []
    propositos = set(curso.grado.propositos.values_list("pk", flat=True))
    plan = list(EvidenciaGrado.objects.filter(grado_id=curso.grado_id))
    propositos |= {e.materia_id for e in plan}
    actuales = list(EvidenciaAprendizaje.objects.filter(curso=curso))
    por_origen = {e.origen_id: e for e in actuales if e.origen_id}
    sueltas = {(e.materia_id, e.texto.strip().lower()): e for e in actuales if not e.origen_id}
    usadas = set()
    for eg in plan:
        ev = por_origen.get(eg.pk) or sueltas.pop((eg.materia_id, eg.texto.strip().lower()), None)
        if ev is None:
            ev = EvidenciaAprendizaje.objects.create(curso=curso, materia_id=eg.materia_id, texto=eg.texto, orden=eg.orden, origen=eg)
        elif (ev.origen_id, ev.materia_id, ev.texto, ev.orden) != (eg.pk, eg.materia_id, eg.texto, eg.orden):
            ev.origen, ev.materia_id, ev.texto, ev.orden = eg, eg.materia_id, eg.texto, eg.orden
            ev.save()
        usadas.add(ev.pk)
    for ev in actuales:
        if ev.pk in usadas:
            continue
        if ev.calificaciones.exists():
            propositos.add(ev.materia_id)
            avisos.append(f"{curso.nombre}: «{ev.texto[:60]}» ya está calificada y se dejó.")
        else:
            ev.delete()
    # Quién califica cada propósito: si nadie lo tiene, el director(a) de grupo.
    asignadas = {a.materia_id: a for a in AsignacionDocente.objects.filter(curso=curso)}
    for materia_id in propositos - set(asignadas):
        if curso.director_id:
            AsignacionDocente.objects.create(curso=curso, materia_id=materia_id, docente_id=curso.director_id)
    for materia_id, a in asignadas.items():
        if materia_id not in propositos and not CalificacionEvidencia.objects.filter(
                matricula__curso=curso, evidencia__materia_id=materia_id).exists():
            a.delete()
    return avisos


def sincronizar_grados(grados):
    avisos = []
    for curso in cursos_vigentes().filter(grado__in=grados).select_related("grado"):
        avisos += sincronizar_curso(curso)
    return avisos
