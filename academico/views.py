import calendar
from collections import defaultdict
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from functools import wraps

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import Http404, HttpResponse, JsonResponse
from django.db.models import Exists, OuterRef
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from . import boletin
from .models import (
    AnioLectivo, Asistencia, ConfiguracionColegio, Estudiante, FotoEstudiante, Grado, InformePeriodo, Matricula,
    NotaParcial, Observacion, Periodo, Prematricula, Tarea, Vinculo,
)
from .modulos import MODULOS


# ---------------------------------------------------------------- utilidades
def solo_acudientes(vista):
    """Los acudientes usan el portal; docentes y administrativos van a su panel."""

    @wraps(vista)
    @login_required
    def envoltura(request, *args, **kwargs):
        if not request.user.es_acudiente:
            return redirect("panel")
        return vista(request, *args, **kwargs)

    return envoltura


def obtener_vinculo(request, estudiante_id):
    """
    PUNTO CRÍTICO DE SEGURIDAD: un acudiente solo accede a un estudiante si existe un
    vínculo ACTIVO asignado por el colegio. Si no, responde 404 (ni revela que existe).
    """
    return get_object_or_404(
        Vinculo.objects.select_related("estudiante"),
        acudiente=request.user, estudiante_id=estudiante_id, activo=True,
    )


def matricula_actual(estudiante):
    return (
        Matricula.objects.filter(estudiante=estudiante, estado=Matricula.Estado.ACTIVA, curso__anio__activo=True)
        .select_related("curso", "curso__anio", "curso__director", "curso__grado")
        .first()
    )


def promedio(valores):
    valores = [Decimal(v) for v in valores]
    if not valores:
        return None
    return (sum(valores) / len(valores)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _hijo(request, estudiante_id, modulo, exigir_notas=False):
    """Contexto común de todas las páginas de un estudiante (con control de acceso)."""
    vinculo = obtener_vinculo(request, estudiante_id)
    if exigir_notas and not vinculo.puede_ver_notas:
        raise PermissionDenied
    return {
        "vinculo": vinculo, "estudiante": vinculo.estudiante,
        "matricula": matricula_actual(vinculo.estudiante), "modulo": MODULOS[modulo],
    }


def anio_prematricula():
    return AnioLectivo.objects.filter(prematricula_abierta=True).order_by("-nombre").first()


# ---------------------------------------------------------------- imágenes
def puede_ver_foto(usuario, estudiante):
    if usuario.es_acudiente:
        return Vinculo.objects.filter(acudiente=usuario, estudiante=estudiante, activo=True).exists()
    if usuario.es_administrativo:
        return True
    if usuario.rol == "DOCENTE":
        return Matricula.objects.filter(estudiante=estudiante, estado=Matricula.Estado.ACTIVA).filter(
            curso__asignaciones__docente=usuario
        ).exists() or Matricula.objects.filter(
            estudiante=estudiante, estado=Matricula.Estado.ACTIVA, curso__director=usuario
        ).exists()
    return False


@login_required
def foto_estudiante(request, estudiante_id):
    """Las fotos de menores NO tienen enlace público: solo las ve quien tenga permiso."""
    est = get_object_or_404(Estudiante, pk=estudiante_id)
    if not puede_ver_foto(request.user, est):
        raise Http404
    foto = FotoEstudiante.objects.filter(estudiante=est).first()
    if not foto:
        raise Http404
    respuesta = HttpResponse(bytes(foto.datos), content_type="image/jpeg")
    respuesta["Cache-Control"] = "private, max-age=86400"
    return respuesta


def logo(request):
    """El logo es público (se necesita en la pantalla de ingreso)."""
    cfg = ConfiguracionColegio.objects.first()
    if not cfg or not cfg.logo_datos:
        raise Http404
    respuesta = HttpResponse(bytes(cfg.logo_datos), content_type="image/png")
    respuesta["Cache-Control"] = "public, max-age=86400"
    return respuesta


TAMANOS_ICONO = (32, 180, 192, 512)  # pestaña · iPhone/iPad · Android · Android (pantalla de bienvenida)
_ICONOS = {}  # (fecha del logo, tamaño) → imagen ya generada; un logo nuevo cambia la clave


def _icono(lado, formato="PNG"):
    cfg = ConfiguracionColegio.objects.first()
    if not cfg or not cfg.logo_datos:
        raise Http404
    clave = (cfg.logo_actualizado, lado, formato)
    if clave not in _ICONOS:
        from .imagenes import icono_cuadrado

        _ICONOS.clear()  # solo se guarda el logo vigente
        for tam in TAMANOS_ICONO:
            _ICONOS[(cfg.logo_actualizado, tam, "PNG")] = icono_cuadrado(bytes(cfg.logo_datos), tam)
        _ICONOS[(cfg.logo_actualizado, 48, "ICO")] = icono_cuadrado(bytes(cfg.logo_datos), 48, "ICO")
    tipo = "image/x-icon" if formato == "ICO" else "image/png"
    respuesta = HttpResponse(_ICONOS[clave], content_type=tipo)
    respuesta["Cache-Control"] = "public, max-age=86400"
    return respuesta


def icono(request, lado):
    """Logo en cuadrado, para favoritos y para el acceso directo en la pantalla del celular (público)."""
    if lado not in TAMANOS_ICONO:
        raise Http404
    return _icono(lado)


def favicon(request):
    """Algunos navegadores piden /favicon.ico por su cuenta, sin mirar la página."""
    return _icono(48, "ICO")


def manifiesto(request):
    """Datos para «Agregar a la pantalla de inicio» en Android: nombre e íconos del colegio."""
    cfg = ConfiguracionColegio.obtener()
    datos = {"name": cfg.nombre, "short_name": "La Casita", "start_url": "/", "display": "browser",
             "background_color": "#ffffff", "theme_color": "#1f4e9c", "lang": "es"}
    if cfg.tiene_logo:
        v = int(cfg.logo_actualizado.timestamp())
        datos["icons"] = [
            {"src": f"{reverse('icono', args=[tam])}?v={v}", "sizes": f"{tam}x{tam}", "type": "image/png", "purpose": "any"}
            for tam in (192, 512)
        ]
    respuesta = JsonResponse(datos, json_dumps_params={"ensure_ascii": False})
    respuesta["Content-Type"] = "application/manifest+json"
    respuesta["Cache-Control"] = "public, max-age=3600"
    return respuesta


# ---------------------------------------------------------------- inicio y hub
@solo_acudientes
def inicio(request):
    vinculos = (
        Vinculo.objects.filter(acudiente=request.user, activo=True)
        .select_related("estudiante")
        .order_by("estudiante__apellidos", "estudiante__nombres")
    )
    hijos = [{"vinculo": v, "estudiante": v.estudiante, "matricula": matricula_actual(v.estudiante)} for v in vinculos]
    anio = anio_prematricula()
    avisos = []
    if anio:
        con_solicitud = set(
            Prematricula.objects.filter(anio=anio, estudiante__in=[h["estudiante"] for h in hijos]).values_list("estudiante_id", flat=True)
        )
        avisos = [h for h in hijos if h["vinculo"].es_principal and h["estudiante"].pk not in con_solicitud]
    from mensajes.servicio import no_leidos
    from pagos.servicio import avisos_acudiente
    principales = {v.estudiante_id for v in vinculos if v.es_principal}
    pagos = [a for a in avisos_acudiente(request.user) if a["estudiante"].pk in principales]
    return render(request, "academico/inicio.html", {
        "hijos": hijos, "anio_pre": anio, "avisos": avisos, "avisos_pago": pagos, "sin_leer": no_leidos(request.user),
    })


@solo_acudientes
def estudiante_hub(request, estudiante_id):
    ctx = _hijo(request, estudiante_id, "datos")
    vinculo, est, mat = ctx["vinculo"], ctx["estudiante"], ctx["matricula"]
    hoy = timezone.localdate()
    insignias = {}
    if mat:
        n = Tarea.objects.filter(curso=mat.curso, fecha_entrega__range=(hoy, hoy + timedelta(days=6))).count()
        if n:
            insignias["tareas"] = f"{n} esta semana"
        faltas = Asistencia.objects.filter(matricula=mat, estado=Asistencia.Estado.AUSENTE).count()
        if faltas:
            insignias["asistencia"] = f"{faltas} {'falta' if faltas == 1 else 'faltas'}"
    anios_bol = (Matricula.objects.filter(estudiante=est, informes__estado=InformePeriodo.Estado.APROBADO)
                 .values("curso__anio").distinct().count())
    if anios_bol > 1:
        insignias["boletines"] = f"{anios_bol} años"
    nuevas = Observacion.objects.filter(estudiante=est, visible_acudiente=True, enterado_en__isnull=True).count()
    if nuevas:
        insignias["observador"] = f"{nuevas} por revisar"
    anio = anio_prematricula()
    if anio:
        pre = Prematricula.objects.filter(estudiante=est, anio=anio).first()
        insignias["prematricula"] = pre.get_estado_display() if pre else "Abierta"

    from mensajes.servicio import con_no_leidos, hilos_de
    from pagos.servicio import pendientes
    sin_leer = con_no_leidos(hilos_de(request.user).filter(estudiante=est), request.user).filter(nuevo=True).count()
    if sin_leer:
        insignias["mensajes"] = f"{sin_leer} sin leer"
    if mat and vinculo.es_principal:
        debe = pendientes(mat)
        if debe:
            insignias["pagos"] = f"{len(debe)} {'mes' if len(debe) == 1 else 'meses'} pendiente{'s' if len(debe) > 1 else ''}"

    claves = ["boletines", "parciales"] if vinculo.puede_ver_notas else []
    claves += ["mensajes", "tareas", "observador", "asistencia", "pagos", "certificados", "prematricula", "datos"]
    urls = {"mensajes": reverse("mensajes") + f"?estudiante={est.pk}", "pagos": reverse("pagos_estudiante", args=[est.pk]),
            "certificados": reverse("certificados_estudiante", args=[est.pk])}
    modulos = [{"modulo": MODULOS[c], "insignia": insignias.get(c), "url": urls.get(c) or reverse(c, args=[est.pk])} for c in claves]
    ctx.update(modulos=modulos, hub=True)
    return render(request, "academico/hub.html", ctx)


@solo_acudientes
def datos(request, estudiante_id):
    return render(request, "academico/datos.html", _hijo(request, estudiante_id, "datos"))


# ---------------------------------------------------------------- boletines
def _boletin_acudiente(request, estudiante_id):
    """
    Boletines aprobados del estudiante, de CUALQUIER año que haya estado en el colegio (años anteriores incluidos).
    Por defecto se abre el año vigente; si no tiene matrícula este año, el más reciente.
    """
    ctx = _hijo(request, estudiante_id, "boletines", exigir_notas=True)
    est = ctx["estudiante"]
    aprobado = InformePeriodo.objects.filter(matricula=OuterRef("pk"), estado=InformePeriodo.Estado.APROBADO)
    historial = list(
        Matricula.objects.filter(estudiante=est).exclude(estado=Matricula.Estado.PENDIENTE)
        .filter(Exists(aprobado)).select_related("curso__anio", "curso__grado", "curso__director")
        .order_by("-curso__anio__nombre")
    )
    pedido = request.GET.get("matricula")
    actual = ctx["matricula"]
    matricula = (next((m for m in historial if str(m.pk) == pedido), None)
                 or next((m for m in historial if actual and m.pk == actual.pk), None)
                 or (historial[0] if historial else None))
    ctx.update(historial=historial, matricula_bol=matricula, periodos=[], periodo=None, informe=None)
    if matricula:
        # Solo los boletines que la rectoría/administración ya aprobó y firmó.
        aprobados = InformePeriodo.objects.filter(matricula=matricula, estado=InformePeriodo.Estado.APROBADO).values_list("periodo_id", flat=True)
        periodos = list(Periodo.objects.filter(pk__in=list(aprobados)).order_by("numero"))
        periodo = next((p for p in periodos if str(p.pk) == request.GET.get("periodo")), None) or (periodos[-1] if periodos else None)
        ctx.update(periodos=periodos, periodo=periodo)
        if periodo:
            ctx["informe"] = boletin.construir(matricula, periodo, periodos)
    return ctx


@solo_acudientes
def boletines(request, estudiante_id):
    return render(request, "academico/boletines.html", _boletin_acudiente(request, estudiante_id))


@solo_acudientes
def boletin_imprimir(request, estudiante_id):
    ctx = _boletin_acudiente(request, estudiante_id)
    if not ctx["informe"]:
        raise Http404
    return render(request, "gestion/boletin_impreso.html", {"informes": [ctx["informe"]], "periodo": ctx["periodo"]})


def verificar_boletin(request, codigo):
    """Página pública: confirma que un boletín impreso es auténtico, sin mostrar notas."""
    inf = InformePeriodo.objects.filter(codigo=codigo, estado=InformePeriodo.Estado.APROBADO).select_related("matricula__estudiante", "matricula__curso", "periodo").first()
    iniciales = ""
    if inf:
        e = inf.matricula.estudiante
        iniciales = " ".join(f"{p[0]}." for p in f"{e.nombres} {e.apellidos}".split())
    return render(request, "academico/verificar_boletin.html", {"inf": inf, "iniciales": iniciales})


# ---------------------------------------------------------------- notas parciales
@solo_acudientes
def parciales(request, estudiante_id):
    ctx = _hijo(request, estudiante_id, "parciales", exigir_notas=True)
    matricula = ctx["matricula"]
    ctx.update(periodos=[], periodo=None, grupos=[])
    if matricula:
        ids = NotaParcial.objects.filter(matricula=matricula).values_list("periodo_id", flat=True).distinct()
        periodos = list(Periodo.objects.filter(pk__in=ids))
        periodo = next((p for p in periodos if str(p.pk) == request.GET.get("periodo")), None) or (periodos[-1] if periodos else None)
        ctx.update(periodos=periodos, periodo=periodo)
        if periodo:
            por_materia = defaultdict(list)
            items = NotaParcial.objects.filter(matricula=matricula, periodo=periodo).select_related("materia")
            for n in items.order_by("materia__nombre", "-fecha", "-id"):
                por_materia[n.materia].append(n)
            ctx["grupos"] = [
                {"materia": m, "items": lista, "promedio": promedio([n.valor for n in lista])}
                for m, lista in por_materia.items()
            ]
    return render(request, "academico/parciales.html", ctx)


# ---------------------------------------------------------------- tareas (calendario)
def _mes(valor, hoy):
    try:
        anio, mes = (int(x) for x in valor.split("-"))
        return date(anio, mes, 1) if 2000 <= anio <= 2100 else hoy.replace(day=1)
    except Exception:
        return hoy.replace(day=1)


@solo_acudientes
def tareas(request, estudiante_id):
    ctx = _hijo(request, estudiante_id, "tareas")
    matricula = ctx["matricula"]
    hoy = timezone.localdate()
    primero = _mes(request.GET.get("mes"), hoy)
    ctx.update(
        hoy=hoy, mes=primero, semanas=[], agenda=[], leyenda=[],
        anterior=f"{(primero - timedelta(days=1)):%Y-%m}", siguiente=f"{(primero + timedelta(days=32)):%Y-%m}",
        es_mes_actual=primero == hoy.replace(day=1),
    )
    if matricula:
        del_mes = list(
            Tarea.objects.filter(curso=matricula.curso, fecha_entrega__year=primero.year, fecha_entrega__month=primero.month)
            .select_related("materia")
        )
        por_dia = defaultdict(list)
        for t in del_mes:
            por_dia[t.fecha_entrega].append(t)
        for semana in calendar.Calendar(firstweekday=0).monthdatescalendar(primero.year, primero.month):
            ctx["semanas"].append([
                {"fecha": d, "en_mes": d.month == primero.month, "hoy": d == hoy, "tareas": por_dia.get(d, [])} for d in semana
            ])
        ctx["agenda"] = sorted(por_dia.items())
        ctx["leyenda"] = sorted({t.materia for t in del_mes}, key=lambda m: m.nombre)
    return render(request, "academico/tareas.html", ctx)


# ---------------------------------------------------------------- observador
@solo_acudientes
def observador(request, estudiante_id):
    ctx = _hijo(request, estudiante_id, "observador")
    lista = (
        Observacion.objects.filter(estudiante=ctx["estudiante"], visible_acudiente=True)
        .select_related("registrada_por", "enterado_por")
    )
    ctx.update(observaciones=lista, por_revisar=lista.filter(enterado_en__isnull=True).count())
    return render(request, "academico/observador.html", ctx)


@solo_acudientes
@require_POST
def observacion_enterado(request, estudiante_id, observacion_id):
    vinculo = obtener_vinculo(request, estudiante_id)
    obs = get_object_or_404(Observacion, pk=observacion_id, estudiante=vinculo.estudiante, visible_acudiente=True)
    if not obs.enterado_en:
        obs.enterado_en, obs.enterado_por = timezone.now(), request.user
        obs.save(update_fields=["enterado_en", "enterado_por"])
        messages.success(request, "Listo, quedó registrado que estás enterado.")
    return redirect("observador", estudiante_id=estudiante_id)


# ---------------------------------------------------------------- asistencia
@solo_acudientes
def asistencia(request, estudiante_id):
    ctx = _hijo(request, estudiante_id, "asistencia")
    matricula = ctx["matricula"]
    ctx.update(registros=[], conteo={})
    if matricula:
        registros = list(Asistencia.objects.filter(matricula=matricula))
        ctx["registros"] = registros
        ctx["conteo"] = {
            "ausente": sum(r.estado == Asistencia.Estado.AUSENTE for r in registros),
            "excusa": sum(r.estado == Asistencia.Estado.EXCUSA for r in registros),
            "retardo": sum(r.estado == Asistencia.Estado.RETARDO for r in registros),
        }
    return render(request, "academico/asistencia.html", ctx)


# ---------------------------------------------------------------- prematrícula
class PrematriculaForm(forms.Form):
    decision = forms.ChoiceField(
        choices=Prematricula.Decision.choices, widget=forms.RadioSelect, label="¿Continuará en el colegio?"
    )
    grado = forms.ModelChoiceField(queryset=Grado.objects.all(), required=False, label="Grado al que ingresará", empty_label="Elige un grado")
    comentarios = forms.CharField(
        required=False, label="Comentarios (opcional)", widget=forms.Textarea(attrs={"rows": 3}),
    )

    def clean(self):
        datos = super().clean()
        if datos.get("decision") == Prematricula.Decision.CONTINUA and not datos.get("grado"):
            self.add_error("grado", "Elige el grado al que ingresará el próximo año.")
        return datos


@solo_acudientes
def prematricula(request, estudiante_id):
    ctx = _hijo(request, estudiante_id, "prematricula")
    est, mat, vinculo = ctx["estudiante"], ctx["matricula"], ctx["vinculo"]
    anio = anio_prematricula()
    existente = Prematricula.objects.filter(estudiante=est, anio=anio).first() if anio else (
        Prematricula.objects.filter(estudiante=est).select_related("anio", "grado").first()
    )
    puede_editar = bool(anio) and vinculo.es_principal and (existente is None or existente.estado == Prematricula.Estado.SOLICITADA)

    if request.method == "POST" and puede_editar:
        if request.POST.get("accion") == "cancelar" and existente:
            existente.delete()
            messages.success(request, "Cancelaste la solicitud. Puedes enviar una nueva mientras la prematrícula esté abierta.")
            return redirect("prematricula", estudiante_id=est.pk)
        form = PrematriculaForm(request.POST)
        if form.is_valid():
            d = form.cleaned_data
            continua = d["decision"] == Prematricula.Decision.CONTINUA
            Prematricula.objects.update_or_create(
                estudiante=est, anio=anio,
                defaults=dict(decision=d["decision"], grado=d["grado"] if continua else None,
                              comentarios=d["comentarios"], solicitada_por=request.user),
            )
            messages.success(request, "¡Recibimos tu solicitud! El colegio la revisará y verás la respuesta aquí.")
            return redirect("prematricula", estudiante_id=est.pk)
    else:
        inicial = {}
        if existente:
            inicial = {"decision": existente.decision, "grado": existente.grado_id, "comentarios": existente.comentarios}
        elif mat and mat.curso.grado and mat.curso.grado.siguiente():
            inicial = {"decision": Prematricula.Decision.CONTINUA, "grado": mat.curso.grado.siguiente().pk}
        form = PrematriculaForm(initial=inicial)

    ctx.update(form=form, anio=anio, existente=existente, puede_editar=puede_editar, es_principal=vinculo.es_principal)
    return render(request, "academico/prematricula.html", ctx)
