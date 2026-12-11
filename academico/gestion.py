"""
Pantallas del personal organizadas por año → curso → estudiante.
Un niño aparece una sola vez y, dentro de él, todas sus dimensiones con su docente.
"""
import json
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from functools import wraps

from django import forms
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Count, Prefetch, Q
from django.forms import modelformset_factory
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone

from cuentas.models import Usuario

from . import boletin as bol
from . import flujo, salida
from .acceso import (
    anio_elegido, curso_permitido, cursos_de, docentes_por_materia, es_admin, materias_de, matriculas_de,
)
from .models import (
    AnioLectivo, AsignacionDocente, Asistencia, CalificacionLogro, Curso, Estudiante, InformePeriodo, Logro,
    Materia, Matricula, Nota, Observacion, Periodo, Tarea, Vinculo,
)
from .modulos import MODULOS
from .panel import staff_requerido


def solo_admin(vista):
    @wraps(vista)
    @staff_requerido
    def envoltura(request, *args, **kwargs):
        if not es_admin(request.user):
            raise PermissionDenied
        return vista(request, *args, **kwargs)

    return envoltura


def leer_valor(texto):
    """Lee una valoración de 0 a 100. Devuelve (valor, error)."""
    t = (texto or "").strip().replace(",", ".")
    if not t:
        return None, None
    try:
        v = Decimal(t)
        if not v.is_finite():
            raise InvalidOperation
        v = v.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    except InvalidOperation:
        return None, "Escribe un número de 0 a 100"
    if not (Decimal("0") <= v <= Decimal("100")):
        return None, "Debe estar entre 0 y 100"
    return v, None


def _periodo_elegido(request, anio):
    periodos = list(Periodo.objects.filter(anio=anio).order_by("numero")) if anio else []
    pedido = request.GET.get("periodo") or request.POST.get("periodo")
    periodo = next((p for p in periodos if str(p.pk) == pedido), None)
    periodo = periodo or next((p for p in periodos if not p.cerrado), None) or (periodos[-1] if periodos else None)
    return periodo, periodos


def selector_cursos(request, clave, destino, titulo=None, descripcion=None, extra=None):
    """Primer nivel de cualquier módulo: elige el año y luego el curso."""
    anio, anios = anio_elegido(request)
    cursos = list(cursos_de(request.user, anio)) if anio else []
    totales = dict(Matricula.objects.filter(curso__in=cursos).exclude(estado=Matricula.Estado.RETIRADA)
                   .values_list("curso_id").annotate(n=Count("id")).order_by())
    for c in cursos:
        c.total = totales.get(c.pk, 0)
        c.url = reverse(destino, args=[c.pk])
        if extra:
            c.extra = extra(c)
    return render(request, "gestion/cursos.html", {
        "modulo": MODULOS[clave], "titulo": titulo or MODULOS[clave].titulo,
        "descripcion": descripcion or MODULOS[clave].descripcion,
        "anio": anio, "anios": anios, "cursos": cursos,
    })


# ======================================================================
#  Boletines: año → curso → niño (todas sus dimensiones en una pantalla)
# ======================================================================
@staff_requerido
def boletines(request):
    conteos = {}
    for curso_id, est, n in (InformePeriodo.objects.filter(estado__in=[InformePeriodo.Estado.ENVIADO, InformePeriodo.Estado.DEVUELTO])
                             .values_list("matricula__curso_id", "estado").annotate(n=Count("id")).order_by()):
        conteos[(curso_id, est)] = n

    def estado(c):
        por = conteos.get((c.pk, InformePeriodo.Estado.ENVIADO), 0)
        dev = conteos.get((c.pk, InformePeriodo.Estado.DEVUELTO), 0)
        partes = ([f"{por} por aprobar"] if por else []) + ([f"{dev} devuelto(s)"] if dev else [])
        return " · ".join(partes)
    return selector_cursos(request, "boletines", "g_boletines_curso", extra=estado,
                           descripcion="Elige el curso para calificar a cada niño, editar logros y aprobar boletines")


@staff_requerido
def boletines_curso(request, curso_id):
    u = request.user
    curso = curso_permitido(u, curso_id)
    periodo, periodos = _periodo_elegido(request, curso.anio)
    materias = list(materias_de(u, curso))
    mats = list(matriculas_de(curso))
    informes = {}
    if periodo:
        informes = bol.informes_de(mats, periodo)

    if request.method == "POST" and periodo:
        accion = request.POST.get("accion")
        n = 0
        if accion == "enviar_todos" and flujo.puede_firmar_docente(u, curso):
            n = sum(flujo.enviar(inf, u) for inf in informes.values())
            messages.success(request, f"{n} boletín(es) firmados y enviados a aprobación." if n else "No había boletines completos por enviar.")
        elif accion == "aprobar_todos" and flujo.puede_aprobar(u):
            n = sum(flujo.aprobar(inf, u) for inf in informes.values())
            messages.success(request, f"{n} boletín(es) aprobados, firmados y publicados para las familias." if n else "No había boletines por aprobar.")
        else:
            raise PermissionDenied
        return redirect(f"{reverse('g_boletines_curso', args=[curso.pk])}?periodo={periodo.pk}")

    hechas = {}
    if periodo:
        for fila in (Nota.objects.filter(matricula__in=mats, periodo=periodo, materia__in=materias)
                     .values("matricula_id").annotate(n=Count("id"))):
            hechas[fila["matricula_id"]] = fila["n"]
    filas = [{"matricula": m, "hechas": hechas.get(m.pk, 0), "total": len(materias), "informe": informes.get(m.pk)} for m in mats]
    conteo = {e: sum(1 for i in informes.values() if i.estado == e) for e in InformePeriodo.Estado.values}
    return render(request, "gestion/boletines_curso.html", {
        "modulo": MODULOS["boletines"], "curso": curso, "periodo": periodo, "periodos": periodos,
        "materias": materias, "filas": filas, "hay_logros": Logro.objects.filter(curso=curso).exists(),
        "conteo": conteo, "puede_firmar": flujo.puede_firmar_docente(u, curso), "puede_aprobar": flujo.puede_aprobar(u),
        "sin_firma": not u.tiene_firma,
    })


@staff_requerido
def calificar_estudiante(request, curso_id, matricula_id):
    u = request.user
    curso = curso_permitido(u, curso_id)
    matricula = get_object_or_404(Matricula.objects.select_related("estudiante"), pk=matricula_id, curso=curso)
    periodo, periodos = _periodo_elegido(request, curso.anio)
    if not periodo:
        messages.error(request, "Este año no tiene periodos. Pide a la secretaría que los cree.")
        return redirect("g_boletines_curso", curso_id=curso.pk)
    informe, _ = InformePeriodo.objects.get_or_create(matricula=matricula, periodo=periodo)
    url_aqui = f"{reverse('g_calificar_estudiante', args=[curso.pk, matricula.pk])}?periodo={periodo.pk}"

    # --- Flujo: firmar y enviar / aprobar / devolver
    accion = request.POST.get("accion") if request.method == "POST" else None
    if accion in ("enviar", "aprobar", "devolver"):
        if accion == "enviar" and flujo.puede_firmar_docente(u, curso):
            falta = flujo.faltantes(informe)
            if flujo.enviar(informe, u):
                messages.success(request, "Boletín firmado y enviado a aprobación.")
            else:
                messages.error(request, f"Aún falta valorar: {', '.join(falta)}." if falta else "Este boletín ya fue enviado.")
        elif accion == "aprobar" and flujo.puede_aprobar(u):
            if flujo.aprobar(informe, u):
                messages.success(request, "Boletín aprobado y firmado. Ya lo ve la familia.")
        elif accion == "devolver" and flujo.puede_aprobar(u):
            motivo = request.POST.get("motivo", "").strip()
            if not motivo:
                messages.error(request, "Escribe el motivo para que el docente sepa qué corregir.")
            elif flujo.devolver(informe, u, motivo):
                messages.success(request, "Boletín devuelto al docente.")
        else:
            raise PermissionDenied
        return redirect(url_aqui)

    puede_editar = flujo.editable_por(u, informe)
    materias = list(materias_de(u, curso))
    docentes = docentes_por_materia(curso)
    logros = list(Logro.objects.filter(curso=curso, materia__in=materias).order_by("orden", "id"))
    calif = {c.logro_id: c for c in CalificacionLogro.objects.filter(matricula=matricula, periodo=periodo, logro__in=logros)}
    notas = {n.materia_id: n for n in Nota.objects.filter(matricula=matricula, periodo=periodo, materia__in=materias)}
    puede_observar = es_admin(u) or curso.director_id == u.pk

    bloques = []
    for m in materias:
        de_m = [lg for lg in logros if lg.materia_id == m.pk]
        bloques.append({
            "materia": m, "docente": docentes.get(m.pk), "nota": notas.get(m.pk),
            "logros": [{"logro": lg, "calif": calif.get(lg.pk), "valor": "", "descripcion": "", "error": None} for lg in de_m],
            "directo": {"valor": "", "observacion": "", "error": None},
        })

    if request.method == "POST":
        if not puede_editar:
            raise PermissionDenied
        errores = False
        for b in bloques:
            for f in b["logros"]:
                lg = f["logro"]
                f["valor"] = request.POST.get(f"v_{lg.pk}", "").strip()
                f["descripcion"] = request.POST.get(f"d_{lg.pk}", "").strip()
                f["nuevo"], f["error"] = leer_valor(f["valor"])
                errores |= bool(f["error"])
            if not b["logros"]:
                d = b["directo"]
                d["valor"] = request.POST.get(f"m_{b['materia'].pk}", "").strip()
                d["observacion"] = request.POST.get(f"o_{b['materia'].pk}", "").strip()
                d["nuevo"], d["error"] = leer_valor(d["valor"])
                errores |= bool(d["error"])
        if errores:
            messages.error(request, "Revisa las valoraciones marcadas en rojo. No se guardó nada todavía.")
        else:
            with transaction.atomic():
                # Se vuelve a revisar DENTRO de la transacción (con el boletín bloqueado): si mientras tanto
                # otra persona lo firmó, lo aprobó o se cerró el periodo, no se pisa nada.
                informe = InformePeriodo.objects.select_for_update().select_related("periodo").get(pk=informe.pk)
                if not flujo.editable_por(u, informe):
                    raise PermissionDenied
                for b in bloques:
                    if b["logros"]:
                        for f in b["logros"]:
                            lg = f["logro"]
                            if f["nuevo"] is None:
                                CalificacionLogro.objects.filter(matricula=matricula, logro=lg, periodo=periodo).delete()
                                continue
                            CalificacionLogro.objects.update_or_create(
                                matricula=matricula, logro=lg, periodo=periodo,
                                defaults={"valor": f["nuevo"], "registrada_por": u,
                                          "descripcion": f["descripcion"] or lg.descripcion_sugerida(f["nuevo"])},
                            )
                        Nota.recalcular(matricula, b["materia"], periodo, usuario=u)
                    else:
                        d = b["directo"]
                        if d["nuevo"] is None:
                            continue
                        nota = (Nota.objects.filter(matricula=matricula, materia=b["materia"], periodo=periodo).first()
                                or Nota(matricula=matricula, materia=b["materia"], periodo=periodo))
                        nota.valor, nota.observacion, nota._usuario = d["nuevo"], d["observacion"], u
                        nota.save()
                if puede_observar and "observaciones" in request.POST:
                    InformePeriodo.objects.filter(pk=informe.pk).update(
                        observaciones=request.POST.get("observaciones", "").strip(), actualizado=timezone.now())
            messages.success(request, f"Se guardaron las valoraciones de {matricula.estudiante.nombres}.")
            mats = list(matriculas_de(curso))
            idx = next((i for i, x in enumerate(mats) if x.pk == matricula.pk), 0)
            if request.POST.get("siguiente") and idx + 1 < len(mats):
                return redirect(f"{reverse('g_calificar_estudiante', args=[curso.pk, mats[idx + 1].pk])}?periodo={periodo.pk}")
            return redirect(url_aqui)
    else:
        for b in bloques:
            for f in b["logros"]:
                c = f["calif"]
                if c:
                    f["valor"], f["descripcion"] = bol.texto(c.valor), c.descripcion
            if b["nota"] and not b["logros"]:
                b["directo"]["valor"], b["directo"]["observacion"] = bol.texto(b["nota"].valor), b["nota"].observacion

    sugerencias = {
        lg.pk: {"Excelente": lg.desc_excelente, "Sobresaliente": lg.desc_sobresaliente, "Bueno": lg.desc_bueno,
                "Aceptable": lg.desc_aceptable, "Deficiente": lg.desc_deficiente}
        for lg in logros
    }
    mats = list(matriculas_de(curso))
    idx = next((i for i, x in enumerate(mats) if x.pk == matricula.pk), 0)
    return render(request, "gestion/calificar_estudiante.html", {
        "modulo": MODULOS["boletines"], "curso": curso, "matricula": matricula, "estudiante": matricula.estudiante,
        "periodo": periodo, "periodos": periodos, "bloques": bloques, "informe": informe,
        "puede_editar": puede_editar, "puede_observar": puede_observar and puede_editar,
        "puede_firmar": flujo.puede_firmar_docente(u, curso), "puede_aprobar": flujo.puede_aprobar(u),
        "faltantes": flujo.faltantes(informe), "sin_firma": not u.tiene_firma,
        "anterior": mats[idx - 1] if idx > 0 else None, "siguiente": mats[idx + 1] if idx + 1 < len(mats) else None,
        "posicion": idx + 1, "total": len(mats), "sugerencias": json.dumps(sugerencias),
    })


class LogroForm(forms.ModelForm):
    class Meta:
        model = Logro
        fields = ("orden", "texto", "porcentaje", "desc_excelente", "desc_sobresaliente", "desc_bueno",
                  "desc_aceptable", "desc_deficiente")
        widgets = {f: forms.Textarea(attrs={"rows": 2}) for f in
                   ("desc_excelente", "desc_sobresaliente", "desc_bueno", "desc_aceptable", "desc_deficiente")}


@staff_requerido
def logros(request, curso_id):
    u = request.user
    curso = curso_permitido(u, curso_id)
    materias = list(materias_de(u, curso))
    pedido = request.GET.get("materia") or request.POST.get("materia")
    materia = next((m for m in materias if str(m.pk) == pedido), None) or (materias[0] if materias else None)
    ctx = {"modulo": MODULOS["boletines"], "curso": curso, "materias": materias, "materia": materia,
           "periodo_q": request.GET.get("periodo", "")}
    if not materia:
        return render(request, "gestion/logros.html", ctx)
    puede_editar = es_admin(u) or curso.anio.activo
    base = Logro.objects.filter(curso=curso, materia=materia).order_by("orden", "id")
    LogroFormSet = modelformset_factory(Logro, form=LogroForm, extra=1 if base.exists() else 5, can_delete=True)
    url = f"{reverse('g_logros', args=[curso.pk])}?materia={materia.pk}"

    # Cursos de donde se pueden copiar logros de esta dimensión (este año u otros), los más parecidos primero.
    origenes = list(
        Curso.objects.filter(logros__materia=materia).exclude(pk=curso.pk).select_related("anio", "grado").distinct()
        .order_by("-anio__nombre", "nombre")
    )
    origenes.sort(key=lambda c: (c.grado_id != curso.grado_id,))

    if request.method == "POST":
        if not puede_editar:
            raise PermissionDenied
        if request.POST.get("accion") == "copiar":
            origen = next((c for c in origenes if str(c.pk) == request.POST.get("origen")), None)
            if origen and not base.exists():
                n = 0
                for lg in Logro.objects.filter(curso=origen, materia=materia):
                    lg.copiar_a(curso)
                    n += 1
                messages.success(request, f"Se copiaron {n} logros de {origen}. Ajusta los que cambian.")
            return redirect(url)
        formset = LogroFormSet(request.POST, queryset=base)
        if formset.is_valid():
            with transaction.atomic():
                for f in formset.deleted_forms:
                    if f.instance.pk:
                        if f.instance.calificaciones.exists():
                            messages.error(request, f"«{f.instance.texto}» ya tiene calificaciones y no se puede borrar.")
                        else:
                            f.instance.delete()
                for obj in formset.save(commit=False):
                    obj.curso, obj.materia = curso, materia
                    obj.save()
            total = sum(base.values_list("porcentaje", flat=True))
            if base.exists() and total != 100:
                messages.warning(request, f"Los porcentajes suman {bol.texto(total)}%. Lo normal es que sumen 100%.")
            messages.success(request, "Logros guardados. Se usan en los 4 periodos del año.")
            return redirect(url)
    else:
        formset = LogroFormSet(queryset=base)
    ctx.update(formset=formset, puede_editar=puede_editar, origenes=origenes, hay=base.exists())
    return render(request, "gestion/logros.html", ctx)


@solo_admin
def copiar_anio(request):
    """Copia cursos, dimensiones (con su docente) y logros de un año al siguiente. Nunca sobrescribe."""
    anios = list(AnioLectivo.objects.all())
    origen = next((a for a in anios if str(a.pk) == (request.POST.get("origen") or request.GET.get("origen"))), None)
    if not origen:
        origen = next((a for a in anios if a.activo), anios[0] if anios else None)
    if request.method == "POST" and origen:
        destino = next((a for a in anios if str(a.pk) == request.POST.get("destino")), None)
        if not destino or destino == origen:
            messages.error(request, "Elige un año de destino distinto al de origen.")
            return redirect(f"{reverse('g_copiar_anio')}?origen={origen.pk}")
        resumen = {"cursos": 0, "dimensiones": 0, "logros": 0}
        with transaction.atomic():
            for c in Curso.objects.filter(anio=origen):
                nuevo, creado = Curso.objects.get_or_create(
                    anio=destino, nombre=c.nombre, defaults={"grado": c.grado, "jornada": c.jornada, "sede": c.sede, "director": c.director})
                resumen["cursos"] += creado
                for a in AsignacionDocente.objects.filter(curso=c):
                    _, creada = AsignacionDocente.objects.get_or_create(curso=nuevo, materia=a.materia, defaults={"docente": a.docente})
                    resumen["dimensiones"] += creada
                for materia_id in Logro.objects.filter(curso=c).values_list("materia_id", flat=True).distinct():
                    if Logro.objects.filter(curso=nuevo, materia_id=materia_id).exists():
                        continue  # ya tiene logros propios: no se tocan
                    for lg in Logro.objects.filter(curso=c, materia_id=materia_id):
                        lg.copiar_a(nuevo)
                        resumen["logros"] += 1
            if not Periodo.objects.filter(anio=destino).exists():
                crear_periodos(destino)
        messages.success(request, f"Copiado a {destino}: {resumen['cursos']} curso(s) nuevos, {resumen['dimensiones']} dimensión(es) "
                                  f"asignadas y {resumen['logros']} logro(s). Revisa los docentes asignados para el nuevo año.")
        return redirect(f"{reverse('g_boletines')}?anio={destino.pk}")
    return render(request, "gestion/copiar_anio.html", {"modulo": MODULOS["boletines"], "anios": anios, "origen": origen})


NOMBRES_PERIODO = ["Primer periodo", "Segundo periodo", "Tercer periodo", "Cuarto periodo"]


def crear_periodos(anio):
    for i, nombre in enumerate(NOMBRES_PERIODO, start=1):
        Periodo.objects.get_or_create(anio=anio, numero=i, defaults={"nombre": nombre})


class FirmaForm(forms.Form):
    cargo = forms.CharField(max_length=60, required=False, help_text="Sale debajo de tu firma. Ej: Rectora, Directora de grupo.")
    imagen = forms.ImageField(required=False, label="Imagen de la firma",
                              help_text="Foto o escaneo de tu firma en papel blanco. El fondo blanco se quita solo.")
    quitar = forms.BooleanField(required=False, label="Quitar mi firma")

    def clean_imagen(self):
        from .imagenes import validar_imagen
        return validar_imagen(self.cleaned_data.get("imagen"))


@staff_requerido
def mi_firma(request):
    from cuentas.models import Usuario
    from .imagenes import procesar_firma
    u = request.user
    form = FirmaForm(request.POST or None, request.FILES or None, initial={"cargo": u.cargo})
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        cambios = {"cargo": d["cargo"]}
        if d["imagen"]:
            cambios.update(firma=procesar_firma(d["imagen"]), firma_actualizada=timezone.now())
        elif d["quitar"]:
            cambios.update(firma=None, firma_actualizada=None)
        Usuario.objects.filter(pk=u.pk).update(**cambios)
        messages.success(request, "Firma actualizada. Se pondrá sola en los boletines y certificados que firmes.")
        return redirect("g_mi_firma")
    return render(request, "gestion/mi_firma.html", {"modulo": MODULOS["firma"], "form": form})


@staff_requerido
def imprimir_boletines(request, curso_id):
    curso = curso_permitido(request.user, curso_id)
    periodo, periodos = _periodo_elegido(request, curso.anio)
    if not periodo:
        raise Http404
    mats = list(matriculas_de(curso))
    if request.GET.get("matricula"):
        mats = [m for m in mats if str(m.pk) == request.GET["matricula"]]
    informes = bol.construir_varios(mats, periodo, periodos)
    return render(request, "gestion/boletin_impreso.html", {"informes": informes, "curso": curso, "periodo": periodo})


# ======================================================================
#  Estudiantes: año → curso → ficha del niño
# ======================================================================
@staff_requerido
def estudiantes(request):
    return selector_cursos(request, "estudiantes", "g_estudiantes_curso", titulo="Estudiantes",
                           descripcion="Elige el curso para ver la ficha de cada niño")


def _resumen_salida(n, cerradas, siguen):
    texto = f"{n} niño{'s' if n != 1 else ''} marcado{'s' if n != 1 else ''} como egresado{'s' if n != 1 else ''}. "
    texto += (f"Se cerraron {len(cerradas)} cuenta{'s' if len(cerradas) != 1 else ''} de acudientes"
              if cerradas else "No se cerró ninguna cuenta")
    if siguen:
        texto += f"; {len(siguen)} sigue{'n' if len(siguen) != 1 else ''} abierta{'s' if len(siguen) != 1 else ''} porque tiene{'n' if len(siguen) != 1 else ''} otro niño en el colegio"
    return texto + ". Notas, boletines y pagos quedan guardados."


@staff_requerido
def estudiantes_curso(request, curso_id):
    curso = curso_permitido(request.user, curso_id)
    if request.method == "POST" and request.POST.get("accion") == "egresados":
        if not es_admin(request.user):
            raise PermissionDenied
        elegidos = Estudiante.objects.filter(
            matriculas__curso=curso, pk__in=[v for v in request.POST.getlist("estudiante") if v.isdigit()],
        ).distinct()
        if not elegidos:
            messages.error(request, "No marcaste a ningún niño.")
        else:
            messages.success(request, _resumen_salida(*salida.marcar_egresados(list(elegidos))))
        return redirect("g_estudiantes_curso", curso.pk)
    mats = list(matriculas_de(curso, incluir_retirados=True))
    nuevas = dict(Observacion.objects.filter(estudiante__matriculas__in=mats).values_list("estudiante_id").annotate(n=Count("id")))
    for m in mats:
        m.observaciones_n = nuevas.get(m.estudiante_id, 0)
    return render(request, "gestion/estudiantes_curso.html", {
        "modulo": MODULOS["estudiantes"], "curso": curso, "matriculas": mats,
        "docentes": sorted(docentes_por_materia(curso).items(), key=lambda x: x[0]),
        "asignaciones": AsignacionDocente.objects.filter(curso=curso).select_related("materia", "docente").order_by("materia__orden", "materia__nombre"),
        "es_admin": es_admin(request.user),
        "activos": [m for m in mats if m.estudiante.activo],
    })


@solo_admin
def egresados(request):
    """Niños que ya salieron del colegio, con el estado de las cuentas de sus familias. Desde aquí se reactivan."""
    if request.method == "POST" and request.POST.get("accion") == "reactivar":
        pk = request.POST.get("estudiante", "")
        est = get_object_or_404(Estudiante, pk=int(pk) if pk.isdigit() else 0, activo=False)
        n = salida.reactivar(est)
        messages.success(request, f"{est.nombre_completo} vuelve a estar activo. "
                                  f"Se reabrieron {n} cuenta{'s' if n != 1 else ''} de acudientes.")
        return redirect("g_egresados")
    lista = list(Estudiante.objects.filter(activo=False).order_by("-fecha_salida", "apellidos", "nombres")
                 .prefetch_related(Prefetch("vinculos", queryset=Vinculo.objects.filter(activo=True).select_related("acudiente"),
                                            to_attr="vinculos_activos"),
                                   Prefetch("matriculas", queryset=Matricula.objects.select_related("curso__anio")
                                            .order_by("-curso__anio__nombre"), to_attr="mats")))
    return render(request, "gestion/egresados.html", {"modulo": MODULOS["estudiantes"], "egresados": lista})


class ObservacionForm(forms.ModelForm):
    class Meta:
        model = Observacion
        fields = ("fecha", "tipo", "descripcion", "compromisos", "visible_acudiente")
        widgets = {"fecha": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
                   "descripcion": forms.Textarea(attrs={"rows": 3}), "compromisos": forms.Textarea(attrs={"rows": 2})}


def _matriculas_visibles(user, estudiante):
    qs = Matricula.objects.filter(estudiante=estudiante).select_related("curso", "curso__anio", "curso__grado", "curso__director")
    if not es_admin(user):
        qs = qs.filter(Q(curso__asignaciones__docente=user) | Q(curso__director=user)).distinct()
    return list(qs.order_by("-curso__anio__nombre"))


@staff_requerido
def ficha(request, estudiante_id):
    u = request.user
    est = get_object_or_404(Estudiante, pk=estudiante_id)
    mats = _matriculas_visibles(u, est)
    if not mats:
        raise Http404
    actual = mats[0]
    curso = actual.curso
    if request.method == "POST" and request.POST.get("accion") == "observacion":
        form = ObservacionForm(request.POST)
        if form.is_valid():
            obs = form.save(commit=False)
            obs.estudiante, obs.registrada_por = est, u
            obs.save()
            messages.success(request, "Observación registrada.")
            return redirect(reverse("g_ficha", args=[est.pk]) + "#observador")
    elif request.method == "POST" and request.POST.get("accion") in ("egresado", "reactivar"):
        if not es_admin(u):
            raise PermissionDenied
        if request.POST["accion"] == "egresado":
            messages.success(request, _resumen_salida(*salida.marcar_egresados([est])))
        elif not est.activo:
            n = salida.reactivar(est)
            messages.success(request, f"{est.nombres} vuelve a estar activo. "
                                      f"Se reabrieron {n} cuenta{'s' if n != 1 else ''} de acudientes.")
        return redirect("g_ficha", est.pk)
    else:
        form = ObservacionForm(initial={"fecha": timezone.localdate()})

    asignaciones = list(AsignacionDocente.objects.filter(curso=curso).select_related("materia", "docente").order_by("materia__orden", "materia__nombre"))
    periodos = list(Periodo.objects.filter(anio=curso.anio).order_by("numero"))
    notas = {(n.materia_id, n.periodo_id): n.valor for n in Nota.objects.filter(matricula=actual)}
    filas = []
    for a in asignaciones:
        valores = [notas.get((a.materia_id, p.pk)) for p in periodos]
        filas.append({"asignacion": a, "valores": [bol.celda(v) if v is not None else None for v in valores],
                      "promedio": bol.media(valores)})
    obs = Observacion.objects.filter(estudiante=est).select_related("registrada_por")
    if not es_admin(u):
        obs = obs.filter(Q(registrada_por=u) | Q(visible_acudiente=True))
    asist = Asistencia.objects.filter(matricula=actual)
    ctx = {
        "modulo": MODULOS["estudiantes"], "estudiante": est, "matricula": actual, "curso": curso, "matriculas": mats,
        "periodos": periodos, "filas": filas, "observaciones": obs[:30], "form": form,
        "vinculos": Vinculo.objects.filter(estudiante=est, activo=True).select_related("acudiente") if es_admin(u) else [],
        "asistencia": {e: asist.filter(estado=e).count() for e in ("AUSENTE", "EXCUSA", "RETARDO")},
        "es_admin": es_admin(u),
    }
    if es_admin(u):
        from pagos.servicio import estado_matricula
        ctx["pagos"] = estado_matricula(actual)
    return render(request, "gestion/ficha.html", ctx)


# ======================================================================
#  Docentes: lista → un docente con todos sus cursos y dimensiones
# ======================================================================
@solo_admin
def docentes(request):
    anio, anios = anio_elegido(request)
    lista = list(Usuario.objects.filter(rol="DOCENTE", is_active=True).order_by("first_name", "last_name", "username"))
    for d in lista:
        asign = AsignacionDocente.objects.filter(docente=d, curso__anio=anio).select_related("curso", "materia")
        d.cursos_txt = sorted({a.curso.nombre for a in asign})
        d.materias_n = asign.count()
        d.dirige = list(Curso.objects.filter(director=d, anio=anio).values_list("nombre", flat=True))
    return render(request, "gestion/docentes.html", {"modulo": MODULOS["docentes"], "docentes": lista, "anio": anio, "anios": anios})


@solo_admin
def docente_detalle(request, docente_id):
    docente = get_object_or_404(Usuario, pk=docente_id, rol="DOCENTE")
    anio, anios = anio_elegido(request)
    cursos = list(Curso.objects.filter(anio=anio).select_related("grado", "director").order_by("grado__orden", "nombre")) if anio else []
    materias = list(Materia.objects.filter(Q(activa=True) | Q(asignaciones__curso__in=cursos)).distinct())
    actuales = {(a.curso_id, a.materia_id): a for a in AsignacionDocente.objects.filter(curso__in=cursos).select_related("docente")}

    if request.method == "POST":
        marcadas = set(request.POST.getlist("asig"))
        dirige = set(request.POST.getlist("director"))
        reasignadas = 0
        with transaction.atomic():
            for c in cursos:
                for m in materias:
                    clave = f"{c.pk}-{m.pk}"
                    a = actuales.get((c.pk, m.pk))
                    if clave in marcadas:
                        if a is None:
                            AsignacionDocente.objects.create(docente=docente, curso=c, materia=m)
                        elif a.docente_id != docente.pk:
                            a.docente = docente
                            a.save()
                            reasignadas += 1
                    elif a is not None and a.docente_id == docente.pk:
                        a.delete()
                if str(c.pk) in dirige and c.director_id != docente.pk:
                    c.director = docente
                    c.save(update_fields=["director"])
                elif str(c.pk) not in dirige and c.director_id == docente.pk:
                    c.director = None
                    c.save(update_fields=["director"])
        msg = f"Asignaciones de {docente} guardadas."
        if reasignadas:
            msg += f" {reasignadas} dimensión(es) pasaron de otro docente a {docente}."
        messages.success(request, msg)
        return redirect(f"{reverse('g_docente', args=[docente.pk])}?anio={anio.pk}")

    filas = []
    for c in cursos:
        celdas = []
        for m in materias:
            a = actuales.get((c.pk, m.pk))
            celdas.append({"clave": f"{c.pk}-{m.pk}", "materia": m, "mio": bool(a and a.docente_id == docente.pk),
                           "otro": a.docente if a and a.docente_id != docente.pk else None})
        filas.append({"curso": c, "celdas": celdas, "dirige": c.director_id == docente.pk})
    return render(request, "gestion/docente_detalle.html", {
        "modulo": MODULOS["docentes"], "docente": docente, "anio": anio, "anios": anios, "filas": filas, "materias": materias,
    })


# ======================================================================
#  Tareas: año → curso → calendario y formulario
# ======================================================================
class TareaForm(forms.ModelForm):
    class Meta:
        model = Tarea
        fields = ("materia", "titulo", "descripcion", "fecha_entrega")
        widgets = {"fecha_entrega": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
                   "descripcion": forms.Textarea(attrs={"rows": 3})}


@staff_requerido
def tareas(request):
    return selector_cursos(request, "tareas", "g_tareas_curso", descripcion="Elige el curso para programar tareas y actividades")


@staff_requerido
def tareas_curso(request, curso_id):
    u = request.user
    curso = curso_permitido(u, curso_id)
    materias = materias_de(u, curso)
    if request.method == "POST":
        if request.POST.get("borrar"):
            t = get_object_or_404(Tarea, pk=request.POST["borrar"], curso=curso)
            if not (es_admin(u) or t.creada_por_id == u.pk):
                raise PermissionDenied
            t.delete()
            messages.success(request, "Tarea eliminada.")
            return redirect("g_tareas_curso", curso_id=curso.pk)
        form = TareaForm(request.POST)
        form.fields["materia"].queryset = materias
        if form.is_valid():
            t = form.save(commit=False)
            t.curso, t.creada_por = curso, u
            t.save()
            messages.success(request, f"Tarea «{t.titulo}» programada para el {t.fecha_entrega:%d/%m/%Y}.")
            return redirect("g_tareas_curso", curso_id=curso.pk)
    else:
        form = TareaForm(initial={"fecha_entrega": timezone.localdate()})
        form.fields["materia"].queryset = materias
    hoy = timezone.localdate()
    lista = Tarea.objects.filter(curso=curso).select_related("materia", "creada_por")
    return render(request, "gestion/tareas_curso.html", {
        "modulo": MODULOS["tareas"], "curso": curso, "form": form,
        "proximas": lista.filter(fecha_entrega__gte=hoy).order_by("fecha_entrega"),
        "pasadas": lista.filter(fecha_entrega__lt=hoy).order_by("-fecha_entrega")[:30],
        "es_admin": es_admin(u),
    })


# ======================================================================
#  Observador y asistencia: entrar por curso
# ======================================================================
@staff_requerido
def observador(request):
    return selector_cursos(request, "observador", "g_estudiantes_curso",
                           descripcion="Elige el curso y luego el niño para registrar una observación")


@staff_requerido
def asistencia(request):
    anio, anios = anio_elegido(request)
    cursos = list(cursos_de(request.user, anio)) if anio else []
    for c in cursos:
        c.total = Matricula.objects.filter(curso=c, estado=Matricula.Estado.ACTIVA).count()
        c.url = f"{reverse('tomar_asistencia')}?curso={c.pk}"
    return render(request, "gestion/cursos.html", {
        "modulo": MODULOS["tomar_asistencia"], "titulo": "Asistencia", "descripcion": "Elige el curso para tomar la asistencia del día",
        "anio": anio, "anios": anios, "cursos": cursos,
    })
