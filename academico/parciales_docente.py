"""
Ver notas parciales (solo lectura): año → curso → niño → notas por dimensión.
Cada docente ve únicamente las notas parciales que él o ella registró; la administración ve todas.
"""
from collections import defaultdict

from django.db.models import Count, Q
from django.http import Http404
from django.shortcuts import get_object_or_404, render
from django.urls import reverse

from .acceso import anio_elegido, es_admin, matriculas_de
from .models import Curso, Matricula, NotaParcial
from .modulos import MODULOS
from .panel import staff_requerido
from .views import promedio


def notas_visibles(user):
    """Las notas parciales que la persona puede ver: las suyas, o todas si es de la administración."""
    qs = NotaParcial.objects.all()
    if not es_admin(user):
        qs = qs.filter(registrada_por=user)
    return qs


def _cursos(user, anio):
    qs = Curso.objects.filter(anio=anio).select_related("anio", "grado", "director")
    if not es_admin(user):
        # Sus cursos de hoy y también aquellos donde dejó notas (por si luego le cambiaron la asignación).
        qs = qs.filter(
            Q(asignaciones__docente=user) | Q(director=user) | Q(matriculas__parciales__registrada_por=user)
        ).distinct()
    return qs.order_by("grado__orden", "nombre")


def _curso_permitido(user, curso_id):
    curso = get_object_or_404(Curso.objects.select_related("anio"), pk=curso_id)
    if not _cursos(user, curso.anio).filter(pk=curso.pk).exists():
        raise Http404
    return curso


@staff_requerido
def cursos(request):
    u = request.user
    anio, anios = anio_elegido(request)
    lista = list(_cursos(u, anio)) if anio else []
    ninos = dict(Matricula.objects.filter(curso__in=lista).exclude(estado=Matricula.Estado.RETIRADA)
                 .values_list("curso_id").annotate(n=Count("id")).order_by())
    notas = dict(notas_visibles(u).filter(matricula__curso__in=lista)
                 .values_list("matricula__curso_id").annotate(n=Count("id")).order_by())
    for c in lista:
        c.total = ninos.get(c.pk, 0)
        c.url = reverse("g_parciales_curso", args=[c.pk])
        n = notas.get(c.pk, 0)
        c.extra = f"{n} nota{'s' if n != 1 else ''} parcial{'es' if n != 1 else ''}" if n else "Sin notas parciales"
    modulo = MODULOS["ver_parciales"]
    return render(request, "gestion/cursos.html", {
        "modulo": modulo, "titulo": modulo.titulo,
        "descripcion": "Elige el curso y luego el niño para ver sus notas parciales"
                       + ("" if es_admin(u) else ". Solo ves las que tú registraste."),
        "anio": anio, "anios": anios, "cursos": lista,
    })


@staff_requerido
def curso(request, curso_id):
    u = request.user
    c = _curso_permitido(u, curso_id)
    conteo = dict(notas_visibles(u).filter(matricula__curso=c).values_list("matricula_id").annotate(n=Count("id")).order_by())
    mats = [m for m in matriculas_de(c, incluir_retirados=True)
            if m.estado != Matricula.Estado.RETIRADA or conteo.get(m.pk)]
    for m in mats:
        m.notas_n = conteo.get(m.pk, 0)
    return render(request, "gestion/parciales_curso.html", {
        "modulo": MODULOS["ver_parciales"], "curso": c, "matriculas": mats, "es_admin": es_admin(u),
    })


@staff_requerido
def estudiante(request, curso_id, matricula_id):
    u = request.user
    c = _curso_permitido(u, curso_id)
    m = get_object_or_404(Matricula.objects.select_related("estudiante"), pk=matricula_id, curso=c)
    todas = list(notas_visibles(u).filter(matricula=m)
                 .select_related("materia", "periodo", "registrada_por")
                 .order_by("materia__orden", "materia__nombre", "periodo__numero", "-fecha", "-id"))
    periodos = sorted({n.periodo for n in todas}, key=lambda p: p.numero)
    periodo = next((p for p in periodos if str(p.pk) == request.GET.get("periodo")), None)
    elegidas = [n for n in todas if periodo is None or n.periodo_id == periodo.pk]

    por_materia = defaultdict(list)
    for n in elegidas:
        por_materia[n.materia].append(n)
    grupos = [{"materia": mat, "items": lista, "promedio": promedio([n.valor for n in lista])}
              for mat, lista in por_materia.items()]
    return render(request, "gestion/parciales_estudiante.html", {
        "modulo": MODULOS["ver_parciales"], "curso": c, "matricula": m, "estudiante": m.estudiante,
        "periodos": periodos, "periodo": periodo, "grupos": grupos, "total": len(elegidas), "es_admin": es_admin(u),
    })
