"""
Pantallas del personal organizadas por año → curso → estudiante.
Un niño aparece una sola vez y, dentro de él, todos sus propósitos con su docente.
"""
from functools import wraps

from django import forms
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Count, Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone

from cuentas.models import Usuario

from . import boletin as bol
from . import flujo
from .acceso import (
    anio_elegido, curso_permitido, cursos_de, docentes_por_materia, es_admin, materias_de, materias_visibles,
    matriculas_de, ve_todo_el_curso,
)
from .models import (
    AnioLectivo, AsignacionDocente, Asistencia, CalificacionEvidencia, Curso, Estudiante, EvidenciaAprendizaje,
    InformePeriodo, Materia, Matricula, Nota, Observacion, Periodo, Tarea, Vinculo, letra,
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
#  Boletines: año → curso → niño (todos sus propósitos en una pantalla)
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
                           descripcion="Elige el curso para calificar las evidencias de aprendizaje de cada niño y aprobar boletines")


@staff_requerido
def boletines_curso(request, curso_id):
    u = request.user
    curso = curso_permitido(u, curso_id)
    periodo, periodos = _periodo_elegido(request, curso.anio)
    materias = list(materias_de(u, curso))
    visibles = list(materias_visibles(u, curso))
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

    evidencias = list(EvidenciaAprendizaje.objects.filter(curso=curso, materia__in=visibles).values_list("pk", flat=True))
    hechas, anteriores = {}, set()
    if periodo:
        for fila in (CalificacionEvidencia.objects.filter(matricula__in=mats, periodo=periodo, evidencia_id__in=evidencias)
                     .values("matricula_id").annotate(n=Count("id")).order_by()):
            hechas[fila["matricula_id"]] = fila["n"]
        anteriores = bol.formato_anterior_ids([m.pk for m in mats], periodo)
    filas = [{"matricula": m, "hechas": hechas.get(m.pk, 0), "total": len(evidencias), "informe": informes.get(m.pk),
              "anterior": m.pk in anteriores} for m in mats]
    conteo = {e: sum(1 for i in informes.values() if i.estado == e) for e in InformePeriodo.Estado.values}
    return render(request, "gestion/boletines_curso.html", {
        "modulo": MODULOS["boletines"], "curso": curso, "periodo": periodo, "periodos": periodos,
        "materias": materias, "ve_todo": ve_todo_el_curso(u, curso) and not es_admin(u), "filas": filas,
        "hay_evidencias": EvidenciaAprendizaje.objects.filter(curso=curso).exists(),
        "conteo": conteo, "puede_firmar": flujo.puede_firmar_docente(u, curso), "puede_aprobar": flujo.puede_aprobar(u),
        "sin_firma": not u.tiene_firma, "es_admin": es_admin(u),
    })


VALORES_EVIDENCIA = set(CalificacionEvidencia.Valor.values)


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
                messages.error(request, f"Aún falta calificar: {', '.join(falta)}." if falta else "Este boletín ya fue enviado.")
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
    formato_anterior = bol.es_formato_anterior(matricula, periodo)
    editables = {m.pk for m in materias_de(u, curso)}
    visibles = list(materias_visibles(u, curso))
    docentes = docentes_por_materia(curso)
    evidencias = list(EvidenciaAprendizaje.objects.filter(curso=curso, materia__in=visibles).order_by("orden", "id"))
    calif = {c.evidencia_id: c for c in CalificacionEvidencia.objects.filter(matricula=matricula, periodo=periodo, evidencia__in=evidencias)}
    puede_observar = es_admin(u) or curso.director_id == u.pk

    bloques = []
    if not formato_anterior:
        for m in visibles:
            de_m = [ev for ev in evidencias if ev.materia_id == m.pk]
            filas_ev = [{"evidencia": ev, "valor": calif[ev.pk].valor if ev.pk in calif else "", "error": None} for ev in de_m]
            bloques.append({
                "materia": m, "docente": docentes.get(m.pk), "propio": m.pk in editables,
                "editable": puede_editar and m.pk in editables, "evidencias": filas_ev,
            })

    if request.method == "POST":
        if not puede_editar:
            raise PermissionDenied
        errores = False
        for b in bloques:
            if not b["editable"]:
                continue  # las de otros docentes solo se ven (aunque alguien envíe el campo, no se toca)
            for f in b["evidencias"]:
                f["valor"] = request.POST.get(f"e_{f['evidencia'].pk}", "").strip()
                if f["valor"] and f["valor"] not in VALORES_EVIDENCIA:
                    f["error"], errores = "Elige «Logrado» o «En proceso»", True
        if errores:
            messages.error(request, "Revisa las evidencias marcadas en rojo. No se guardó nada todavía.")
        else:
            with transaction.atomic():
                # Se vuelve a revisar DENTRO de la transacción (con el boletín bloqueado): si mientras tanto
                # otra persona lo firmó, lo aprobó o se cerró el periodo, no se pisa nada.
                informe = InformePeriodo.objects.select_for_update().select_related("periodo").get(pk=informe.pk)
                if not flujo.editable_por(u, informe):
                    raise PermissionDenied
                for b in bloques:
                    if not b["editable"]:
                        continue
                    for f in b["evidencias"]:
                        ev = f["evidencia"]
                        if not f["valor"]:
                            CalificacionEvidencia.objects.filter(matricula=matricula, evidencia=ev, periodo=periodo).delete()
                            continue
                        CalificacionEvidencia.objects.update_or_create(
                            matricula=matricula, evidencia=ev, periodo=periodo,
                            defaults={"valor": f["valor"], "registrada_por": u},
                        )
                if puede_observar and "observaciones" in request.POST:
                    InformePeriodo.objects.filter(pk=informe.pk).update(
                        observaciones=request.POST.get("observaciones", "").strip(), actualizado=timezone.now())
            messages.success(request, f"Se guardaron las calificaciones de {matricula.estudiante.nombres}.")
            mats = list(matriculas_de(curso))
            idx = next((i for i, x in enumerate(mats) if x.pk == matricula.pk), 0)
            if request.POST.get("siguiente") and idx + 1 < len(mats):
                return redirect(f"{reverse('g_calificar_estudiante', args=[curso.pk, mats[idx + 1].pk])}?periodo={periodo.pk}")
            return redirect(url_aqui)

    for b in bloques:
        b["logradas"] = sum(1 for f in b["evidencias"] if f["valor"] == "LOGRADO")
        b["en_proceso"] = sum(1 for f in b["evidencias"] if f["valor"] == "EN_PROCESO")
        b["sin"] = len(b["evidencias"]) - b["logradas"] - b["en_proceso"]
    mats = list(matriculas_de(curso))
    idx = next((i for i, x in enumerate(mats) if x.pk == matricula.pk), 0)
    return render(request, "gestion/calificar_estudiante.html", {
        "modulo": MODULOS["boletines"], "curso": curso, "matricula": matricula, "estudiante": matricula.estudiante,
        "periodo": periodo, "periodos": periodos, "bloques": bloques, "informe": informe,
        "formato_anterior": formato_anterior, "hay_editables": any(b["editable"] for b in bloques),
        "ve_todo": ve_todo_el_curso(u, curso) and not es_admin(u),
        "puede_editar": puede_editar, "puede_observar": puede_observar and puede_editar,
        "puede_firmar": flujo.puede_firmar_docente(u, curso), "puede_aprobar": flujo.puede_aprobar(u),
        "faltantes": flujo.faltantes(informe), "sin_firma": not u.tiene_firma, "es_admin": es_admin(u),
        "anterior": mats[idx - 1] if idx > 0 else None, "siguiente": mats[idx + 1] if idx + 1 < len(mats) else None,
        "posicion": idx + 1, "total": len(mats), "valores": CalificacionEvidencia.Valor.choices,
    })


def _lineas(texto):
    """Una evidencia por línea (se ignoran las vacías y las viñetas del comienzo)."""
    lineas = []
    for linea in (texto or "").splitlines():
        linea = linea.strip().lstrip("-•*·").strip()
        if linea:
            lineas.append(linea)
    return lineas


@staff_requerido
def evidencias(request, curso_id):
    """Propósitos del curso y sus evidencias de aprendizaje. Solo la administración (rectoría o secretaría) las edita."""
    u = request.user
    curso = curso_permitido(u, curso_id)
    puede_editar = es_admin(u)
    url = reverse("g_evidencias", args=[curso.pk])
    if request.GET.get("periodo"):
        url += f"?periodo={request.GET['periodo']}"

    asignaciones = {a.materia_id: a for a in AsignacionDocente.objects.filter(curso=curso).select_related("docente")}
    base = EvidenciaAprendizaje.objects.filter(curso=curso).select_related("materia").order_by("orden", "id")
    todas = list(base)
    ids = set(asignaciones) | {ev.materia_id for ev in todas}
    materias = list(Materia.objects.filter(pk__in=ids).order_by("orden", "nombre"))
    docentes = list(Usuario.objects.filter(rol="DOCENTE", is_active=True).order_by("first_name", "last_name", "username"))
    origenes = list(Curso.objects.filter(evidencias__isnull=False).exclude(pk=curso.pk).select_related("anio", "grado")
                    .distinct().order_by("-anio__nombre", "nombre"))
    origenes.sort(key=lambda c: (c.grado_id != curso.grado_id,))  # los del mismo grado primero

    if request.method == "POST":
        if not puede_editar:
            raise PermissionDenied
        accion = request.POST.get("accion")
        if accion == "copiar":
            origen = next((c for c in origenes if str(c.pk) == request.POST.get("origen")), None)
            if origen and not todas:
                with transaction.atomic():
                    n = 0
                    for ev in EvidenciaAprendizaje.objects.filter(curso=origen):
                        ev.copiar_a(curso)
                        n += 1
                    for a in AsignacionDocente.objects.filter(curso=origen):
                        # El propósito también queda en este curso; si no tiene docente aquí, se deja el del curso de origen.
                        AsignacionDocente.objects.get_or_create(curso=curso, materia_id=a.materia_id, defaults={"docente": a.docente})
                messages.success(request, f"Se copiaron {n} evidencias de {origen}. Revisa los docentes de cada propósito.")
            return redirect(url)

        if accion == "nuevo_proposito":
            existente = next((m for m in Materia.objects.all() if str(m.pk) == request.POST.get("existente")), None)
            nombre = request.POST.get("nombre", "").strip()[:80]
            lineas = _lineas(request.POST.get("evidencias_nuevas"))
            docente = next((d for d in docentes if str(d.pk) == request.POST.get("docente")), None)
            if not (existente or nombre):
                messages.error(request, "Escribe el nombre del propósito o elige uno que ya exista.")
            elif not lineas:
                messages.error(request, "Escribe al menos una evidencia de aprendizaje (una por línea).")
            else:
                with transaction.atomic():
                    materia = existente or Materia.objects.filter(nombre__iexact=nombre).first()
                    if materia is None:
                        orden = (Materia.objects.order_by("-orden").values_list("orden", flat=True).first() or 0) + 1
                        materia = Materia.objects.create(nombre=nombre, orden=orden)
                    elif not materia.activa:
                        Materia.objects.filter(pk=materia.pk).update(activa=True)
                    inicio = base.filter(materia=materia).count()
                    for i, texto in enumerate(lineas, start=1):
                        EvidenciaAprendizaje.objects.create(curso=curso, materia=materia, texto=texto, orden=inicio + i)
                    if docente:
                        AsignacionDocente.objects.update_or_create(curso=curso, materia=materia, defaults={"docente": docente})
                messages.success(request, f"Propósito «{materia}» con {len(lineas)} evidencia(s) en {curso.nombre}."
                                 + ("" if docente or materia.pk in asignaciones else " Falta elegir el docente que lo califica."))
                return redirect(url)
            return redirect(url)

        # Guardar cambios de los propósitos que ya están en el curso
        borradas, no_borradas, cambiadas, nuevas = 0, [], 0, 0
        with transaction.atomic():
            for ev in todas:
                if request.POST.get(f"del_{ev.pk}"):
                    if ev.calificaciones.exists():
                        no_borradas.append(ev.texto[:60])
                    else:
                        ev.delete()
                        borradas += 1
                    continue
                texto = request.POST.get(f"ev_{ev.pk}")
                if texto is not None and texto.strip() and texto.strip() != ev.texto:
                    EvidenciaAprendizaje.objects.filter(pk=ev.pk).update(texto=texto.strip())
                    cambiadas += 1
            for m in materias:
                lineas = _lineas(request.POST.get(f"nuevas_{m.pk}"))
                inicio = max([ev.orden for ev in todas if ev.materia_id == m.pk] + [0])
                for i, texto in enumerate(lineas, start=1):
                    EvidenciaAprendizaje.objects.create(curso=curso, materia=m, texto=texto, orden=inicio + i)
                    nuevas += 1
                docente = next((d for d in docentes if str(d.pk) == request.POST.get(f"doc_{m.pk}")), None)
                a = asignaciones.get(m.pk)
                if docente and (a is None or a.docente_id != docente.pk):
                    AsignacionDocente.objects.update_or_create(curso=curso, materia=m, defaults={"docente": docente})
        for texto in no_borradas:
            messages.error(request, f"«{texto}» ya tiene calificaciones y no se puede borrar.")
        partes = [f"{cambiadas} editada(s)"] * bool(cambiadas) + [f"{nuevas} nueva(s)"] * bool(nuevas) + [f"{borradas} borrada(s)"] * bool(borradas)
        messages.success(request, "Evidencias guardadas" + (f": {', '.join(partes)}." if partes else ". No había cambios."))
        return redirect(url)

    bloques = []
    for m in materias:
        a = asignaciones.get(m.pk)
        bloques.append({"materia": m, "docente": a.docente if a else None,
                        "evidencias": [ev for ev in todas if ev.materia_id == m.pk]})
    return render(request, "gestion/evidencias.html", {
        "modulo": MODULOS["boletines"], "curso": curso, "bloques": bloques, "puede_editar": puede_editar,
        "docentes": docentes, "origenes": origenes, "hay": bool(todas), "periodo_q": request.GET.get("periodo", ""),
        "catalogo": [m for m in Materia.objects.all() if m.pk not in ids],
    })


@solo_admin
def copiar_anio(request):
    """Copia cursos, propósitos (con su docente) y evidencias de aprendizaje de un año a otro. Nunca sobrescribe."""
    anios = list(AnioLectivo.objects.all())
    origen = next((a for a in anios if str(a.pk) == (request.POST.get("origen") or request.GET.get("origen"))), None)
    if not origen:
        origen = next((a for a in anios if a.activo), anios[0] if anios else None)
    if request.method == "POST" and origen:
        destino = next((a for a in anios if str(a.pk) == request.POST.get("destino")), None)
        if not destino or destino == origen:
            messages.error(request, "Elige un año de destino distinto al de origen.")
            return redirect(f"{reverse('g_copiar_anio')}?origen={origen.pk}")
        resumen = {"cursos": 0, "propositos": 0, "evidencias": 0}
        with transaction.atomic():
            for c in Curso.objects.filter(anio=origen):
                nuevo, creado = Curso.objects.get_or_create(
                    anio=destino, nombre=c.nombre, defaults={"grado": c.grado, "jornada": c.jornada, "sede": c.sede, "director": c.director})
                resumen["cursos"] += creado
                for a in AsignacionDocente.objects.filter(curso=c):
                    _, creada = AsignacionDocente.objects.get_or_create(curso=nuevo, materia=a.materia, defaults={"docente": a.docente})
                    resumen["propositos"] += creada
                for materia_id in EvidenciaAprendizaje.objects.filter(curso=c).values_list("materia_id", flat=True).distinct():
                    if EvidenciaAprendizaje.objects.filter(curso=nuevo, materia_id=materia_id).exists():
                        continue  # ya tiene evidencias propias: no se tocan
                    for ev in EvidenciaAprendizaje.objects.filter(curso=c, materia_id=materia_id):
                        ev.copiar_a(nuevo)
                        resumen["evidencias"] += 1
            if not Periodo.objects.filter(anio=destino).exists():
                crear_periodos(destino)
        messages.success(request, f"Copiado a {destino}: {resumen['cursos']} curso(s) nuevos, {resumen['propositos']} propósito(s) "
                                  f"asignados y {resumen['evidencias']} evidencia(s) de aprendizaje. Revisa los docentes asignados para el nuevo año.")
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


@staff_requerido
def estudiantes_curso(request, curso_id):
    curso = curso_permitido(request.user, curso_id)
    mats = list(matriculas_de(curso, incluir_retirados=True))
    nuevas = dict(Observacion.objects.filter(estudiante__matriculas__in=mats).values_list("estudiante_id").annotate(n=Count("id")))
    for m in mats:
        m.observaciones_n = nuevas.get(m.estudiante_id, 0)
    return render(request, "gestion/estudiantes_curso.html", {
        "modulo": MODULOS["estudiantes"], "curso": curso, "matriculas": mats,
        "docentes": sorted(docentes_por_materia(curso).items(), key=lambda x: x[0]),
        "asignaciones": AsignacionDocente.objects.filter(curso=curso).select_related("materia", "docente").order_by("materia__orden", "materia__nombre"),
    })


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
    else:
        form = ObservacionForm(initial={"fecha": timezone.localdate()})

    asignaciones = list(AsignacionDocente.objects.filter(curso=curso).select_related("materia", "docente").order_by("materia__orden", "materia__nombre"))
    periodos = list(Periodo.objects.filter(anio=curso.anio).order_by("numero"))
    # Por periodo: «3 de 5 logradas» (evidencias). Si ese periodo quedó en el formato anterior, su valoración numérica.
    notas = {(n.materia_id, n.periodo_id): n.valor for n in Nota.objects.filter(matricula=actual)}
    total_ev = dict(EvidenciaAprendizaje.objects.filter(curso=curso).values_list("materia_id").annotate(n=Count("id")).order_by())
    calif = {}
    for materia_id, periodo_id, valor in CalificacionEvidencia.objects.filter(matricula=actual).values_list(
            "evidencia__materia_id", "periodo_id", "valor"):
        par = calif.setdefault((materia_id, periodo_id), [0, 0])
        par[0] += valor == CalificacionEvidencia.Valor.LOGRADO
        par[1] += 1
    filas = []
    for a in asignaciones:
        celdas = []
        for p in periodos:
            par = calif.get((a.materia_id, p.pk))
            if par:
                celdas.append({"texto": f"{par[0]} de {total_ev.get(a.materia_id, par[1])}", "titulo": "evidencias logradas"})
            elif notas.get((a.materia_id, p.pk)) is not None:
                v = notas[(a.materia_id, p.pk)]
                celdas.append({"texto": f"{bol.texto(v)} {letra(v)}", "titulo": "valoración (formato anterior)"})
            else:
                celdas.append(None)
        filas.append({"asignacion": a, "celdas": celdas, "evidencias": total_ev.get(a.materia_id, 0)})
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
            msg += f" {reasignadas} propósito(s) pasaron de otro docente a {docente}."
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
