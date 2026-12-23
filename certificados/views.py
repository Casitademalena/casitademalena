import uuid

from django import forms
from django.contrib import messages
from django.db.models import Q
from django.http import Http404
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from academico.gestion import solo_admin
from academico.models import ConfiguracionColegio, Estudiante, Matricula, Periodo
from academico.modulos import MODULOS
from academico.views import _hijo, solo_acudientes

from .models import Certificado

MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre",
         "noviembre", "diciembre"]


def fecha_larga(d):
    return f"{d.day} de {MESES[d.month - 1]} de {d.year}"


def _detalle(matricula, hasta_periodo=None):
    periodos = list(Periodo.objects.filter(anio=matricula.curso.anio).order_by("numero"))
    grado = matricula.curso.grado.nombre if matricula.curso.grado else matricula.curso.nombre
    if matricula.estado == Matricula.Estado.RETIRADA:
        estado = f"retirado(a) el {fecha_larga(matricula.fecha_retiro)}" if matricula.fecha_retiro else "retirado(a)"
    elif matricula.curso.anio.activo:
        estado = "en curso"
    else:
        estado = "año lectivo culminado"
    if hasta_periodo:
        cursados = [p.nombre for p in periodos if p.numero <= hasta_periodo.numero]
    else:
        cursados = [p.nombre for p in periodos] if not matricula.curso.anio.activo else [p.nombre for p in periodos if p.cerrado]
    return {
        "anio": matricula.curso.anio.nombre, "grado": grado, "curso": matricula.curso.nombre,
        "jornada": matricula.curso.get_jornada_display(), "estado": estado, "periodos": cursados,
        "desde": fecha_larga(matricula.fecha),
    }


def redactar(estudiante, tipo, detalle):
    doc = f"{estudiante.get_tipo_documento_display().lower()} N° {estudiante.documento}"
    nombre = f"{estudiante.nombres} {estudiante.apellidos}".upper()
    if tipo == Certificado.Tipo.ACTIVO:
        d = detalle[0]
        return (f"Que {nombre}, identificado(a) con {doc}, se encuentra matriculado(a) y ACTIVO(A) en esta institución "
                f"en el grado {d['grado'].upper()} ({d['curso']}), jornada {d['jornada'].lower()}, durante el año lectivo "
                f"{d['anio']}, desde el {d['desde']}.")
    partes = []
    for d in detalle:
        p = f"el grado {d['grado'].upper()} en el año lectivo {d['anio']} (jornada {d['jornada'].lower()}"
        if d["periodos"]:
            p += f"; periodos cursados: {', '.join(d['periodos']).lower()}"
        p += f"; {d['estado']})"
        partes.append(p)
    return f"Que {nombre}, identificado(a) con {doc}, cursó en esta institución " + "; ".join(partes) + "."


class EmitirForm(forms.Form):
    tipo = forms.ChoiceField(choices=Certificado.Tipo.choices, widget=forms.RadioSelect)
    dirigido_a = forms.CharField(max_length=150, initial="A QUIEN INTERESE", label="Dirigido a")


@solo_admin
def lista(request):
    q = request.GET.get("q", "").strip()
    resultados = []
    if q:
        # Cada palabra debe aparecer en el nombre, el apellido o el documento; sin importar tildes ni mayúsculas.
        resultados = Estudiante.objects.all()
        for palabra in q.split():
            resultados = resultados.filter(
                Q(nombres__sin_tildes=palabra) | Q(apellidos__sin_tildes=palabra) | Q(documento__sin_tildes=palabra)
            )
        resultados = resultados[:20]
    return render(request, "certificados/lista.html", {
        "modulo": MODULOS["certificados"], "q": q, "resultados": resultados,
        "emitidos": (pagina := Paginator(Certificado.objects.select_related("estudiante", "emitido_por"), 40).get_page(request.GET.get("pagina"))),
        "pagina": pagina,
    })


def _codigo(valor):
    try:
        return uuid.UUID(valor or "")
    except ValueError:
        return uuid.uuid4()


@solo_admin
def emitir(request, estudiante_id):
    """Formulario → vista previa (no guarda nada) → «Autorizar» crea el certificado y la familia lo ve."""
    est = get_object_or_404(Estudiante, pk=estudiante_id)
    mats = list(Matricula.objects.filter(estudiante=est).exclude(estado=Matricula.Estado.PENDIENTE)
                .select_related("curso__anio", "curso__grado").order_by("curso__anio__nombre"))
    activa = next((m for m in mats if m.estado == Matricula.Estado.ACTIVA and m.curso.anio.activo), None)
    form = EmitirForm(request.POST or None, initial={"tipo": "ACTIVO" if activa else "HISTORICO"})
    por_anio = {}
    for p in Periodo.objects.filter(anio_id__in={m.curso.anio_id for m in mats}).order_by("numero"):
        por_anio.setdefault(p.anio_id, []).append(p)
    for m in mats:
        m.periodos_lista = por_anio.get(m.curso.anio_id, [])
        # Al volver a corregir desde la vista previa se conserva lo que se había marcado.
        m.marcada = request.method != "POST" or str(m.pk) in request.POST.getlist("matriculas")
        m.hasta = request.POST.get(f"hasta_{m.pk}", "")
    accion = request.POST.get("accion")
    contexto = {"modulo": MODULOS["certificados"], "estudiante": est, "matriculas": mats, "activa": activa, "form": form}
    if accion == "corregir":
        return render(request, "certificados/emitir.html", contexto)
    if request.method == "POST" and form.is_valid():
        tipo = form.cleaned_data["tipo"]
        if tipo == Certificado.Tipo.ACTIVO:
            if not activa:
                messages.error(request, "El estudiante no tiene matrícula activa en el año vigente.")
                return redirect("certificado_emitir", estudiante_id=est.pk)
            detalle = [_detalle(activa)]
        else:
            elegidas = [m for m in mats if str(m.pk) in request.POST.getlist("matriculas")]
            if not elegidas:
                messages.error(request, "Marca al menos un año para certificar.")
                return render(request, "certificados/emitir.html", contexto)
            detalle = []
            for m in elegidas:
                hasta = next((p for p in m.periodos_lista if str(p.pk) == m.hasta), None)
                detalle.append(_detalle(m, hasta))
        cert = Certificado(
            estudiante=est, tipo=tipo, dirigido_a=form.cleaned_data["dirigido_a"].upper(),
            texto=redactar(est, tipo, detalle), detalle=detalle, emitido_por=request.user,
            codigo=_codigo(request.POST.get("codigo")),
        )
        if accion == "autorizar":
            # El código viaja desde la vista previa: tocar dos veces «Autorizar» no crea dos certificados.
            previo = Certificado.objects.filter(codigo=cert.codigo, estudiante=est).first()
            if previo:
                return redirect("certificado", cert_id=previo.pk)
            # Solo se autoriza lo que se vio: si los datos cambiaron mientras tanto, se muestra de nuevo.
            if request.POST.get("texto_visto") == cert.texto:
                cert.save()
                messages.success(request, f"Certificado N° {cert.numero} autorizado. La familia ya lo puede ver.")
                return redirect("certificado", cert_id=cert.pk)
            contexto["cambio"] = True
        return render(request, "certificados/certificado.html", {
            **contexto, "cert": cert, "vista_previa": True, "fecha_texto": fecha_larga(timezone.localdate()),
            "enviados": [(k, v) for k in request.POST if k not in ("csrfmiddlewaretoken", "accion", "codigo", "texto_visto")
                         for v in request.POST.getlist(k)],
        })
    return render(request, "certificados/emitir.html", contexto)


def _puede_ver(usuario, cert):
    if usuario.is_superuser or usuario.rol == "ADMIN":
        return True
    if usuario.es_acudiente and cert.visible_acudiente and not cert.anulado:
        return cert.estudiante.vinculos.filter(acudiente=usuario, activo=True).exists()
    return False


def ver(request, cert_id):
    if not request.user.is_authenticated:
        return redirect("login")
    cert = get_object_or_404(Certificado.objects.select_related("estudiante"), pk=cert_id)
    if not _puede_ver(request.user, cert):
        raise Http404
    return render(request, "certificados/certificado.html", {
        "cert": cert, "fecha_texto": fecha_larga(timezone.localtime(cert.fecha).date()),
        "verificar_url": request.build_absolute_uri(f"/verificar/{cert.codigo}/"),
    })


@solo_admin
@require_POST
def anular(request, cert_id):
    cert = get_object_or_404(Certificado, pk=cert_id)
    cert.anulado = True
    cert.save(update_fields=["anulado"])
    messages.success(request, f"Certificado N° {cert.numero} anulado.")
    return redirect("certificados")


@solo_admin
@require_POST
def eliminar(request, cert_id):
    """Borra del todo un certificado (p. ej. uno de prueba). Primero hay que anularlo, para no borrar uno válido por error."""
    cert = get_object_or_404(Certificado, pk=cert_id)
    if not cert.anulado:
        messages.error(request, "Para eliminar un certificado, primero anúlalo.")
        return redirect("certificados")
    numero = cert.numero
    cert.delete()
    messages.success(request, f"Certificado N° {numero} eliminado.")
    return redirect("certificados")


def verificar(request, codigo):
    """Página pública: confirma que un certificado es auténtico sin mostrar datos sensibles."""
    cert = Certificado.objects.filter(codigo=codigo).select_related("estudiante").first()
    iniciales = ""
    if cert:
        e = cert.estudiante
        iniciales = " ".join(f"{p[0]}." for p in f"{e.nombres} {e.apellidos}".split())
    return render(request, "certificados/verificar.html", {"cert": cert, "iniciales": iniciales})


@solo_acudientes
def de_estudiante(request, estudiante_id):
    ctx = _hijo(request, estudiante_id, "certificados")
    ctx["certificados"] = Certificado.objects.filter(estudiante=ctx["estudiante"], visible_acudiente=True, anulado=False)
    return render(request, "certificados/de_estudiante.html", ctx)
