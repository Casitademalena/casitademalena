"""Exportación a Excel. Solo para administrativos; cada descarga queda en ExportacionLog."""
from io import BytesIO

from django import forms
from django.contrib.admin.views.decorators import staff_member_required
from django.core.exceptions import PermissionDenied
from django.db.models import Prefetch
from django.http import HttpResponse
from django.shortcuts import render
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from .models import (
    AnioLectivo, CalificacionEvidencia, Curso, EvidenciaAprendizaje, ExportacionLog, Matricula, Periodo, Vinculo,
)


class ExportarForm(forms.Form):
    TIPOS = [
        ("listado", "Listado de estudiantes matriculados (con acudiente principal)"),
        ("evidencias", "Evidencias de aprendizaje (Logrado / En proceso, una columna por evidencia)"),
    ]
    tipo = forms.ChoiceField(choices=TIPOS, widget=forms.RadioSelect, initial="listado", label="¿Qué quieres exportar?")
    alcance = forms.ChoiceField(label="Periodo académico")
    curso = forms.ModelChoiceField(
        queryset=Curso.objects.select_related("anio"), required=False, empty_label="Todos los cursos", label="Curso"
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        grupos = []
        for anio in AnioLectivo.objects.order_by("-nombre"):
            opciones = [(f"a:{anio.pk}", f"Año escolar {anio.nombre} completo")]
            opciones += [(f"p:{p.pk}", p.nombre) for p in Periodo.objects.filter(anio=anio).order_by("numero")]
            grupos.append((f"Año {anio.nombre}", opciones))
        self.fields["alcance"].choices = grupos

    def clean(self):
        datos = super().clean()
        alcance, curso = datos.get("alcance"), datos.get("curso")
        if alcance:
            tipo, pk = alcance.split(":")
            if tipo == "p":
                periodo = Periodo.objects.select_related("anio").get(pk=pk)
                datos["periodo"], datos["anio"] = periodo, periodo.anio
            else:
                datos["periodo"], datos["anio"] = None, AnioLectivo.objects.get(pk=pk)
            if curso and curso.anio_id != datos["anio"].pk:
                raise forms.ValidationError("El curso elegido no pertenece a ese año lectivo.")
        return datos


def _seguro(valor):
    """Evita que Excel interprete texto como fórmula (inyección de fórmulas)."""
    if isinstance(valor, str) and valor[:1] in ("=", "+", "-", "@"):
        return "'" + valor
    return valor


def _libro(titulo, encabezados, filas):
    wb = Workbook()
    ws = wb.active
    ws.title = titulo[:31]
    ws.append(encabezados)
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="16243A")
        c.alignment = Alignment(vertical="center", wrap_text=True)
    for fila in filas:
        ws.append([_seguro(v) for v in fila])
    for i, enc in enumerate(encabezados, start=1):
        ancho = max([len(str(enc))] + [len(str(f[i - 1])) for f in filas if f[i - 1] is not None]) + 2
        ws.column_dimensions[get_column_letter(i)].width = min(ancho, 40)
    ws.freeze_panes = "A2"
    buffer = BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


def _matriculas(anio, curso):
    qs = (
        Matricula.objects.filter(curso__anio=anio, estado=Matricula.Estado.ACTIVA)
        .select_related("estudiante", "curso")
        .order_by("curso__nombre", "estudiante__apellidos", "estudiante__nombres")
    )
    return qs.filter(curso=curso) if curso else qs


def _listado(anio, periodo, curso):
    matriculas = _matriculas(anio, curso).prefetch_related(
        Prefetch(
            "estudiante__vinculos",
            queryset=Vinculo.objects.filter(activo=True).select_related("acudiente").order_by("-es_principal", "id"),
            to_attr="vinculos_activos",
        )
    )
    encabezados = [
        "Curso", "Apellidos", "Nombres", "Tipo documento", "Documento", "Fecha de nacimiento", "Nacionalidad",
        "Acudiente principal", "Parentesco", "Teléfono acudiente", "Correo acudiente", "Dirección de residencia",
    ]
    filas = []
    for m in matriculas:
        e = m.estudiante
        v = e.vinculos_activos[0] if e.vinculos_activos else None
        filas.append([
            m.curso.nombre, e.apellidos, e.nombres, e.get_tipo_documento_display(), e.documento, e.fecha_nacimiento, e.nacionalidad,
            str(v.acudiente) if v else "", v.get_parentesco_display() if v else "",
            v.acudiente.telefono if v else "", v.acudiente.email if v else "", v.acudiente.direccion if v else "",
        ])
    return encabezados, filas


def _evidencias(anio, periodo, curso):
    """Una fila por niño y una columna por evidencia (agrupadas por propósito). Año completo: una columna por periodo."""
    matriculas = list(_matriculas(anio, curso))
    evs = EvidenciaAprendizaje.objects.filter(curso__in={m.curso_id for m in matriculas}).select_related("materia")
    # Cursos distintos con la misma evidencia (mismo propósito y texto) comparten columna.
    columnas, clave_de = {}, {}
    for ev in evs.order_by("materia__orden", "materia__nombre", "orden", "id"):
        clave = (ev.materia.nombre, ev.texto)
        columnas.setdefault(clave, None)
        clave_de[ev.pk] = clave
    califs = CalificacionEvidencia.objects.filter(matricula__in=matriculas, evidencia_id__in=clave_de).select_related("periodo")
    if periodo:
        califs = califs.filter(periodo=periodo)
    periodos = [periodo] if periodo else list(Periodo.objects.filter(anio=anio).order_by("numero"))
    tabla = {}
    for c in califs:
        tabla[(c.matricula_id, clave_de[c.evidencia_id], c.periodo_id)] = c.get_valor_display()
    encabezados = ["Curso", "Apellidos", "Nombres", "Documento"]
    for prop, texto in columnas:
        corto = texto if len(texto) <= 60 else texto[:57] + "…"
        if periodo:
            encabezados.append(f"{prop} · {corto}")
        else:
            encabezados += [f"{prop} · {corto} · P{p.numero}" for p in periodos]
    encabezados += ["Logradas", "En proceso"]
    filas = []
    for m in matriculas:
        fila = [m.curso.nombre, m.estudiante.apellidos, m.estudiante.nombres, m.estudiante.documento]
        for clave in columnas:
            fila += [tabla.get((m.pk, clave, p.pk), "") for p in periodos]
        valores = fila[4:]
        fila += [valores.count("Logrado"), valores.count("En proceso")]
        filas.append(fila)
    return encabezados, filas


GENERADORES = {"listado": (_listado, "Listado"), "evidencias": (_evidencias, "Evidencias")}


@staff_member_required
def exportar(request):
    if not request.user.es_administrativo:
        raise PermissionDenied  # docentes no exportan
    form = ExportarForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        generar, hoja = GENERADORES[d["tipo"]]
        encabezados, filas = generar(d["anio"], d["periodo"], d["curso"])
        contenido = _libro(hoja, encabezados, filas)
        ExportacionLog.objects.create(
            usuario=request.user, tipo=d["tipo"], anio=d["anio"], periodo=d["periodo"],
            curso=d["curso"].nombre if d["curso"] else "", filas=len(filas),
        )
        sufijo = f"P{d['periodo'].numero}" if d["periodo"] else "ano-completo"
        nombre = f"{d['tipo']}_{d['anio'].nombre}_{sufijo}.xlsx"
        respuesta = HttpResponse(
            contenido, content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )
        respuesta["Content-Disposition"] = f'attachment; filename="{nombre}"'
        return respuesta
    return render(request, "academico/exportar.html", {"form": form, "title": "Exportar a Excel"})
