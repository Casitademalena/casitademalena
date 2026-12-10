"""Reglas de acceso compartidas: qué años, cursos, materias y estudiantes ve cada persona del personal."""
from django.db.models import Q
from django.http import Http404

from .models import AnioLectivo, AsignacionDocente, Curso, Materia, Matricula


def es_admin(user):
    return user.is_authenticated and (user.is_superuser or user.rol == "ADMIN")


def es_docente(user):
    return user.is_authenticated and user.rol == "DOCENTE" and not user.is_superuser


def anio_elegido(request):
    """Año pedido en ?anio= o, si no, el año activo (o el más reciente)."""
    anios = list(AnioLectivo.objects.all())
    pedido = request.GET.get("anio") or request.POST.get("anio")
    anio = next((a for a in anios if str(a.pk) == pedido), None)
    anio = anio or next((a for a in anios if a.activo), None) or (anios[0] if anios else None)
    return anio, anios


def cursos_de(user, anio=None):
    qs = Curso.objects.select_related("anio", "grado", "director")
    if anio is not None:
        qs = qs.filter(anio=anio)
    if not es_admin(user):
        qs = qs.filter(Q(asignaciones__docente=user) | Q(director=user)).distinct()
    return qs.order_by("grado__orden", "nombre")


def curso_permitido(user, curso_id):
    curso = cursos_de(user).filter(pk=curso_id).first()
    if not curso:
        raise Http404
    return curso


def materias_de(user, curso):
    """Dimensiones que la persona puede calificar en ese curso."""
    asign = AsignacionDocente.objects.filter(curso=curso)
    if not es_admin(user):
        asign = asign.filter(docente=user)
    ids = asign.values_list("materia_id", flat=True)
    return Materia.objects.filter(pk__in=ids).order_by("orden", "nombre")


def docentes_por_materia(curso):
    return {a.materia_id: a.docente for a in AsignacionDocente.objects.filter(curso=curso).select_related("docente")}


def matriculas_de(curso, incluir_retirados=False):
    qs = Matricula.objects.filter(curso=curso).select_related("estudiante")
    if not incluir_retirados:
        qs = qs.exclude(estado=Matricula.Estado.RETIRADA)
    return qs.order_by("estudiante__apellidos", "estudiante__nombres")
