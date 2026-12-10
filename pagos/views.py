from django.contrib import messages
from django.db import IntegrityError, transaction
from django.db.models import Count
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from academico.acceso import anio_elegido, curso_permitido, cursos_de, matriculas_de
from academico.gestion import solo_admin
from academico.models import Matricula
from academico.modulos import MODULOS
from academico.views import _hijo, solo_acudientes

from . import servicio
from .models import NOMBRE_MES, Pago, RegistroPago


@solo_admin
def inicio(request):
    anio, anios = anio_elegido(request)
    cursos = list(cursos_de(request.user, anio)) if anio else []
    deudores_curso = servicio.deudores_por_curso(cursos)
    totales = dict(Matricula.objects.filter(curso__in=cursos, estado=Matricula.Estado.ACTIVA)
                   .values_list("curso_id").annotate(n=Count("id")).order_by())
    for c in cursos:
        c.total = totales.get(c.pk, 0)
        c.url = reverse("pagos_curso", args=[c.pk])
        deudores = deudores_curso.get(c.pk, 0)
        c.extra = f"{deudores} con pagos pendientes" if deudores else "Al día"
    return render(request, "gestion/cursos.html", {
        "modulo": MODULOS["pagos"], "titulo": "Pagos de pensión", "descripcion": "Elige el curso para marcar los pagos del mes",
        "anio": anio, "anios": anios, "cursos": cursos,
    })


@solo_admin
def curso(request, curso_id):
    c = curso_permitido(request.user, curso_id)
    meses = servicio.meses_del_anio(c.anio)
    exigibles = set(servicio.meses_exigibles(c.anio))
    mats = list(matriculas_de(c))
    pagados = {(p.matricula_id, p.mes) for p in Pago.objects.filter(matricula__in=mats)}
    filas = []
    for m in mats:
        celdas = []
        for mes in meses:
            pagado = (m.pk, mes) in pagados
            if pagado:
                estado = "pagado"
            elif not servicio.aplica(m):
                estado = "exento"
            elif mes in exigibles:
                estado = "debe"
            else:
                estado = "futuro"
            celdas.append({"mes": mes, "estado": estado})
        filas.append({"matricula": m, "celdas": celdas, "debe": sum(x["estado"] == "debe" for x in celdas)})
    return render(request, "pagos/curso.html", {
        "modulo": MODULOS["pagos"], "curso": c, "meses": [(m, NOMBRE_MES[m]) for m in meses], "filas": filas,
        "deudores": sum(1 for f in filas if f["debe"]), "hoy": timezone.localdate(),
    })


@solo_admin
@require_POST
def marcar(request, curso_id):
    c = curso_permitido(request.user, curso_id)
    try:
        mat_id, mes = (int(x) for x in request.POST.get("celda", "").split("-"))
    except ValueError:
        return redirect("pagos_curso", curso_id=c.pk)
    m = Matricula.objects.filter(pk=mat_id, curso=c).first()
    if not m or mes not in servicio.meses_del_anio(c.anio):
        return JsonResponse({"error": "no válido"}, status=400) if request.headers.get("X-Requested-With") else redirect("pagos_curso", curso_id=c.pk)
    # Un clic = cambiar de pagado a pendiente o al revés, en una sola transacción.
    # Si llega un doble clic simultáneo, el segundo no rompe nada (la tabla no admite dos pagos del mismo mes).
    with transaction.atomic():
        borrados, _ = Pago.objects.filter(matricula=m, mes=mes).delete()
        pagado = not borrados
        if pagado:
            try:
                with transaction.atomic():
                    Pago.objects.create(matricula=m, mes=mes, registrado_por=request.user)
            except IntegrityError:
                pass  # otra persona lo marcó en el mismo instante: queda pagado
        RegistroPago.objects.create(matricula=m, mes=mes, pagado=pagado, usuario=request.user)
    if request.headers.get("X-Requested-With") == "fetch":
        estado = "pagado" if pagado else ("exento" if not servicio.aplica(m) else ("debe" if mes in servicio.meses_exigibles(c.anio) else "futuro"))
        return JsonResponse({"estado": estado, "debe": len(servicio.pendientes(m))})
    return redirect(f"{reverse('pagos_curso', args=[c.pk])}#m{m.pk}")


@solo_admin
@require_POST
def recordar(request, curso_id):
    c = curso_permitido(request.user, curso_id)
    enviados = sin_correo = 0
    for m in matriculas_de(c):
        r = servicio.enviar_recordatorio(m, request.user)
        if r:
            enviados += 1
            sin_correo += not r.enviado_a
    if enviados:
        txt = f"Recordatorio registrado para {enviados} familia(s). También lo verán al entrar a la plataforma."
        if sin_correo:
            txt += f" {sin_correo} no tienen correo registrado."
        messages.success(request, txt)
    else:
        messages.info(request, "Nadie tiene meses pendientes en este curso.")
    return redirect("pagos_curso", curso_id=c.pk)


@solo_acudientes
def estudiante(request, estudiante_id):
    ctx = _hijo(request, estudiante_id, "pagos")
    ctx["estado"] = servicio.estado_matricula(ctx["matricula"]) if ctx["matricula"] else None
    return render(request, "pagos/estudiante.html", ctx)
