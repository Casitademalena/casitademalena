"""
Módulo «Cursos» (rectoría y secretaría): por año, crear o editar cada curso y agregar o quitar niños.
Los propósitos del curso son los de su grado (se editan en Grados o en Propósitos).
Módulo «Personas autorizadas» (docentes): quién puede recoger a cada niño de su curso.
"""
from django import forms
from django.contrib import messages
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from cuentas.models import PersonaAutorizada, Usuario

from .acceso import anio_elegido, curso_permitido, matriculas_de
from .gestion import selector_cursos, solo_admin
from .models import Curso, Estudiante, Matricula, Vinculo
from .modulos import MODULOS
from .panel import staff_requerido
from .propositos import sincronizar_curso


def tiene_historial(matricula):
    """¿La matrícula ya tiene algo guardado (calificaciones, boletines, asistencia, pagos…)?"""
    for rel in matricula._meta.related_objects:
        if rel.one_to_many and getattr(matricula, rel.get_accessor_name()).exists():
            return True
    return False


class CursoPanelForm(forms.ModelForm):
    class Meta:
        model = Curso
        fields = ("nombre", "grado", "jornada", "sede", "director")

    def __init__(self, *args, anio, **kwargs):
        super().__init__(*args, **kwargs)
        self.anio = anio
        docentes = Usuario.objects.filter(rol="DOCENTE", is_active=True).order_by("first_name", "last_name")
        self.fields["director"].queryset = docentes
        self.fields["director"].label = "Director(a) de grupo"

    def clean_nombre(self):
        nombre = self.cleaned_data["nombre"].strip()
        if Curso.objects.filter(anio=self.anio, nombre__iexact=nombre).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError(f"Ya hay un curso «{nombre}» en {self.anio}.")
        return nombre


@solo_admin
def cursos(request):
    def acciones(anio):
        return [
            {"texto": f"+ Nuevo curso en {anio.nombre}", "url": reverse("g_curso_nuevo") + f"?anio={anio.pk}", "clase": "rojo"},
            {"texto": "Periodos del año", "url": reverse("admin:academico_periodo_changelist") + f"?anio__id__exact={anio.pk}", "clase": "sec"},
            {"texto": "Nuevo año lectivo", "url": reverse("admin:academico_aniolectivo_add"), "clase": "sec"},
        ]
    return selector_cursos(request, "cursos", "g_curso", acciones=acciones,
                           descripcion="Elige un curso para cambiar sus datos o sus niños, o crea uno nuevo")


@solo_admin
def curso_nuevo(request):
    anio, _ = anio_elegido(request)
    if not anio:
        messages.error(request, "Primero crea el año lectivo.")
        return redirect("admin:academico_aniolectivo_add")
    return _formulario(request, Curso(anio=anio), anio)


@solo_admin
def curso(request, curso_id):
    c = get_object_or_404(Curso.objects.select_related("anio", "grado", "director"), pk=curso_id)
    if request.method == "POST" and request.POST.get("accion") in ("agregar", "quitar"):
        return _ninos(request, c)
    return _formulario(request, c, c.anio)


def _formulario(request, c, anio):
    nuevo = c.pk is None
    form = CursoPanelForm(request.POST if request.method == "POST" else None, instance=c, anio=anio)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            c = form.save(commit=False)
            c.anio = anio
            c.save()
            avisos = sincronizar_curso(c)
        for texto in avisos:
            messages.warning(request, texto)
        messages.success(request, f"Curso {c.nombre} {'creado' if nuevo else 'guardado'}."
                         + (" Ahora agrega sus niños." if nuevo else ""))
        return redirect("g_curso", curso_id=c.pk)
    return render(request, "gestion/curso.html", _contexto(c, anio, form))


def _contexto(c, anio, form):
    ctx = {"modulo": MODULOS["cursos"], "curso": c, "anio": anio, "form": form, "nuevo": c.pk is None}
    if c.pk:
        mats = list(matriculas_de(c, incluir_retirados=True))
        ocupados = set(Matricula.objects.filter(curso__anio=anio).exclude(estado=Matricula.Estado.RETIRADA)
                       .values_list("estudiante_id", flat=True))
        ctx.update(
            matriculas=mats,
            activos=sum(1 for m in mats if m.estado != Matricula.Estado.RETIRADA),
            disponibles=Estudiante.objects.filter(activo=True).exclude(pk__in=ocupados).order_by("apellidos", "nombres"),
        )
    return ctx


def _ninos(request, c):
    accion = request.POST["accion"]
    if accion == "agregar":
        ids = request.POST.getlist("estudiantes")
        ocupados = set(Matricula.objects.filter(curso__anio=c.anio).exclude(estado=Matricula.Estado.RETIRADA)
                       .values_list("estudiante_id", flat=True))
        n = 0
        with transaction.atomic():
            for est in Estudiante.objects.filter(pk__in=ids, activo=True).exclude(pk__in=ocupados):
                m, creada = Matricula.objects.get_or_create(estudiante=est, curso=c)
                if not creada:  # estaba retirado de este mismo curso: vuelve
                    m.estado, m.fecha_retiro = Matricula.Estado.ACTIVA, None
                    m.save()
                n += 1
        if n:
            messages.success(request, f"Se agregaron {n} niño{'s' if n != 1 else ''} a {c.nombre}.")
        else:
            messages.warning(request, "Marca al menos un niño que no esté en otro curso este año.")
    else:
        m = get_object_or_404(Matricula, pk=request.POST.get("matricula"), curso=c)
        if tiene_historial(m):
            m.estado = Matricula.Estado.RETIRADA
            m.save()
            messages.success(request, f"{m.estudiante.nombre_completo} quedó retirado(a) de {c.nombre}. "
                                      "Se conserva lo que ya tenía (calificaciones, asistencia, pagos).")
        else:
            nombre = m.estudiante.nombre_completo
            m.delete()
            messages.success(request, f"{nombre} salió de {c.nombre}.")
    return redirect(reverse("g_curso", args=[c.pk]) + "#ninos")


# ======================================================================
#  Personas autorizadas para recoger a los niños (docentes)
# ======================================================================
@staff_requerido
def autorizados(request):
    return selector_cursos(request, "autorizados", "g_autorizados_curso",
                           descripcion="Elige el curso para ver quién puede recoger a cada niño")


@staff_requerido
def autorizados_curso(request, curso_id):
    c = curso_permitido(request.user, curso_id)
    mats = list(matriculas_de(c))
    vinculos = {}
    for v in (Vinculo.objects.filter(estudiante__in=[m.estudiante_id for m in mats], activo=True)
              .select_related("acudiente").order_by("-es_principal", "id")):
        vinculos.setdefault(v.estudiante_id, []).append(v)
    acudientes = {v.acudiente_id for lista in vinculos.values() for v in lista}
    por_acudiente = {}
    for p in PersonaAutorizada.objects.filter(acudiente_id__in=acudientes):
        por_acudiente.setdefault(p.acudiente_id, []).append(p)
    filas = []
    for m in mats:
        lista = vinculos.get(m.estudiante_id, [])
        vistos, personas = set(), []
        for v in lista:
            for p in por_acudiente.get(v.acudiente_id, []):
                clave = (p.nombre.strip().lower(), p.documento)
                if clave not in vistos:
                    vistos.add(clave)
                    personas.append(p)
        filas.append({"matricula": m, "vinculos": lista, "autorizados": personas})
    return render(request, "gestion/autorizados.html", {"modulo": MODULOS["autorizados"], "curso": c, "filas": filas})

