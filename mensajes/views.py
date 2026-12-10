from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Count
from django.http import Http404
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from academico.acceso import cursos_de, es_admin, matriculas_de
from academico.models import AnioLectivo, Matricula
from academico.modulos import MODULOS
from academico.panel import staff_requerido

from . import servicio
from .models import Envio, Hilo, MensajeHilo


class NuevoForm(forms.Form):
    asunto = forms.CharField(max_length=150)
    cuerpo = forms.CharField(label="Mensaje", widget=forms.Textarea(attrs={"rows": 6}), max_length=5000)


class RespuestaForm(forms.Form):
    cuerpo = forms.CharField(label="Tu respuesta", widget=forms.Textarea(attrs={"rows": 3}), max_length=5000)


@login_required
def bandeja(request):
    u = request.user
    if u.es_acudiente:
        hilos = servicio.con_no_leidos(servicio.hilos_de(u), u).select_related("remitente", "estudiante")
        filtro = request.GET.get("estudiante")
        if filtro and filtro.isdigit():
            hilos = hilos.filter(estudiante_id=filtro)
        pagina = Paginator(hilos, 30).get_page(request.GET.get("pagina"))
        return render(request, "mensajes/bandeja_familia.html", {"modulo": MODULOS["mensajes"], "hilos": pagina,
                                                                 "pagina": pagina, "filtro": filtro if filtro and filtro.isdigit() else ""})
    if not u.is_staff:
        return redirect("inicio")
    envios = Envio.objects.filter(remitente=u).select_related("curso")
    respuestas = dict(
        MensajeHilo.objects.filter(hilo__envio__remitente=u).exclude(autor=u)
        .values_list("hilo__envio_id").annotate(n=Count("id"))
    )
    hilos_nuevos = servicio.con_no_leidos(Hilo.objects.filter(remitente=u), u).filter(nuevo=True)
    nuevos_por_envio = {}
    for h in hilos_nuevos.values("envio_id"):
        nuevos_por_envio[h["envio_id"]] = nuevos_por_envio.get(h["envio_id"], 0) + 1
    pagina = Paginator(envios, 30).get_page(request.GET.get("pagina"))
    envios = list(pagina)
    for e in envios:
        e.nuevos = nuevos_por_envio.get(e.pk, 0)
        e.respuestas = respuestas.get(e.pk, 0)
    return render(request, "mensajes/bandeja_staff.html", {
        "modulo": MODULOS["mensajes"], "envios": envios, "total_nuevos": sum(nuevos_por_envio.values()), "pagina": pagina,
    })


@staff_requerido
def envio(request, envio_id):
    e = get_object_or_404(Envio, pk=envio_id, remitente=request.user)
    hilos = (servicio.con_no_leidos(e.hilos.all(), request.user).select_related("estudiante")
             .annotate(n=Count("mensajes")).order_by("-nuevo", "estudiante__apellidos"))
    return render(request, "mensajes/envio.html", {"modulo": MODULOS["mensajes"], "envio": e, "hilos": hilos})


@staff_requerido
def nuevo(request):
    u = request.user
    anio = AnioLectivo.objects.filter(activo=True).first()
    cursos = list(cursos_de(u, anio)) if anio else []
    pedido = request.GET.get("curso") or request.POST.get("curso")
    todos = pedido == "todos" and es_admin(u)
    curso = next((c for c in cursos if str(c.pk) == pedido), None)
    mats = list(matriculas_de(curso)) if curso else []
    if pedido and not (curso or todos):
        raise Http404
    form = NuevoForm(request.POST or None)
    if request.method == "POST" and (curso or todos) and form.is_valid():
        if todos:
            destino = list(Matricula.objects.filter(curso__in=cursos).exclude(estado=Matricula.Estado.RETIRADA).select_related("estudiante"))
        else:
            elegidos = set(request.POST.getlist("estudiantes"))
            destino = [m for m in mats if str(m.pk) in elegidos] if request.POST.get("alcance") == "algunos" else mats
        if not destino:
            messages.error(request, "Elige al menos un estudiante.")
        else:
            d = form.cleaned_data
            ahora = timezone.now()
            with transaction.atomic():
                env = Envio.objects.create(remitente=u, asunto=d["asunto"], cuerpo=d["cuerpo"],
                                           curso=curso if (curso and request.POST.get("alcance") != "algunos") else None,
                                           destinatarios=len(destino))
                correos = set()
                for m in {m.estudiante_id: m for m in destino}.values():
                    h = Hilo.objects.create(envio=env, remitente=u, estudiante=m.estudiante, asunto=d["asunto"])
                    MensajeHilo.objects.create(hilo=h, autor=u, cuerpo=d["cuerpo"])
                    servicio.marcar_leido(h, u)
                    correos.update(servicio.correos_familia(m.estudiante))
            servicio.avisar(sorted(correos), d["asunto"])
            messages.success(request, f"Mensaje enviado a {env.destinatarios} familia(s). Cada una te responde en privado.")
            return redirect("mensajes_envio", envio_id=env.pk)
    return render(request, "mensajes/nuevo.html", {
        "modulo": MODULOS["mensajes"], "cursos": cursos, "curso": curso, "todos": todos, "matriculas": mats, "form": form,
        "alcance": request.POST.get("alcance") or ("algunos" if request.GET.get("estudiante") else "todo"),
        "elegidos": set(request.POST.getlist("estudiantes")) or ({request.GET["estudiante"]} if request.GET.get("estudiante") else set()),
        "es_admin": es_admin(u),
    })


@login_required
def hilo(request, hilo_id):
    u = request.user
    h = get_object_or_404(Hilo.objects.select_related("remitente", "estudiante", "envio"), pk=hilo_id)
    if not servicio.puede_ver(u, h):
        raise Http404
    form = RespuestaForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        MensajeHilo.objects.create(hilo=h, autor=u, cuerpo=form.cleaned_data["cuerpo"])
        Hilo.objects.filter(pk=h.pk).update(ultimo=timezone.now())
        servicio.marcar_leido(h, u)
        if u.es_acudiente:
            servicio.avisar([h.remitente.email] if h.remitente.email else [], f"Respuesta de la familia de {h.estudiante.nombres}: {h.asunto}")
        else:
            servicio.avisar(servicio.correos_familia(h.estudiante), h.asunto)
        messages.success(request, "Respuesta enviada." if u.es_acudiente else "Mensaje enviado.")
        return redirect("mensajes_hilo", hilo_id=h.pk)
    servicio.marcar_leido(h, u)
    return render(request, "mensajes/hilo.html", {
        "modulo": MODULOS["mensajes"], "hilo": h, "mensajes_hilo": h.mensajes.select_related("autor"), "form": form,
    })
