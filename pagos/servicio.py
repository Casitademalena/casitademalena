"""Cálculo de meses pendientes. Solo cuentan los meses ya iniciados: el actual y los anteriores."""
from django.conf import settings
from django.core.mail import send_mail
from django.utils import timezone

from academico.models import Matricula, Vinculo

from .models import NOMBRE_MES, ConfiguracionPension, Pago, RecordatorioPago


def meses_del_anio(anio):
    cfg = ConfiguracionPension.objects.filter(anio=anio).first()
    inicio, fin = (cfg.mes_inicio, cfg.mes_fin) if cfg else (2, 11)
    return list(range(inicio, fin + 1))


def numero_anio(anio):
    try:
        return int(str(anio.nombre).strip()[:4])
    except ValueError:
        return None


def meses_exigibles(anio, hoy=None):
    """Meses del año que ya llegaron (incluye el mes actual). Los meses futuros nunca cuentan como deuda."""
    hoy = hoy or timezone.localdate()
    n = numero_anio(anio)
    meses = meses_del_anio(anio)
    if n is None or hoy.year < n:
        return []
    if hoy.year > n:
        return meses
    return [m for m in meses if m <= hoy.month]


def aplica(matricula):
    return matricula.estado == Matricula.Estado.ACTIVA and not matricula.exento_pension


def pendientes(matricula, hoy=None, pagados=None, exigibles=None):
    if not aplica(matricula):
        return []
    if pagados is None:
        pagados = set(Pago.objects.filter(matricula=matricula).values_list("mes", flat=True))
    if exigibles is None:
        exigibles = meses_exigibles(matricula.curso.anio, hoy)
    return [m for m in exigibles if m not in pagados]


def deudores_por_curso(cursos, hoy=None):
    """{curso_id: cuántos niños deben algo}, con 3 consultas en total (no una tanda por niño)."""
    from collections import defaultdict
    cursos = list(cursos)
    exig = {c.pk: meses_exigibles(c.anio, hoy) for c in cursos}
    mats = list(Matricula.objects.filter(curso__in=cursos, estado=Matricula.Estado.ACTIVA, exento_pension=False)
                .values_list("pk", "curso_id"))
    pagados = defaultdict(set)
    for mat_id, mes in Pago.objects.filter(matricula_id__in=[m for m, _ in mats]).values_list("matricula_id", "mes"):
        pagados[mat_id].add(mes)
    deudores = defaultdict(int)
    for mat_id, curso_id in mats:
        if any(m not in pagados[mat_id] for m in exig[curso_id]):
            deudores[curso_id] += 1
    return deudores


def nombres(meses):
    return [NOMBRE_MES[m] for m in meses]


def estado_matricula(matricula, hoy=None):
    pagados = set(Pago.objects.filter(matricula=matricula).values_list("mes", flat=True))
    exigibles = set(meses_exigibles(matricula.curso.anio, hoy))
    meses = []
    for m in meses_del_anio(matricula.curso.anio):
        if m in pagados:
            estado = "pagado"
        elif not aplica(matricula):
            estado = "exento"
        elif m in exigibles:
            estado = "debe"
        else:
            estado = "futuro"
        meses.append({"mes": m, "nombre": NOMBRE_MES[m], "estado": estado})
    debe = [x["nombre"] for x in meses if x["estado"] == "debe"]
    return {"meses": meses, "debe": debe, "exento": not aplica(matricula)}


def avisos_acudiente(usuario, hoy=None):
    """Para el aviso en el inicio de los padres: [{estudiante, matricula, meses}] solo de quienes deben."""
    from collections import defaultdict
    mats = list(Matricula.objects.filter(
        estudiante__vinculos__acudiente=usuario, estudiante__vinculos__activo=True, estado=Matricula.Estado.ACTIVA,
    ).select_related("estudiante", "curso__anio").distinct().order_by("estudiante__apellidos", "curso__anio__nombre"))
    pagados = defaultdict(set)
    for mat_id, mes in Pago.objects.filter(matricula__in=mats).values_list("matricula_id", "mes"):
        pagados[mat_id].add(mes)
    exig = {}
    avisos = []
    for m in mats:
        if m.curso.anio_id not in exig:
            exig[m.curso.anio_id] = meses_exigibles(m.curso.anio, hoy)
        p = pendientes(m, hoy, pagados=pagados[m.pk], exigibles=exig[m.curso.anio_id])
        if p:
            avisos.append({"estudiante": m.estudiante, "matricula": m, "meses": nombres(p)})
    return avisos


def enviar_recordatorio(matricula, usuario=None, hoy=None):
    """Correo a los acudientes activos con correo registrado. Devuelve el registro o None si no debe nada."""
    p = pendientes(matricula, hoy)
    if not p:
        return None
    correos = sorted({
        v.acudiente.email for v in Vinculo.objects.filter(estudiante=matricula.estudiante, activo=True).select_related("acudiente")
        if v.acudiente.email
    })
    meses_txt = ", ".join(nombres(p))
    if correos:
        from academico.models import ConfiguracionColegio
        colegio = ConfiguracionColegio.obtener().nombre
        send_mail(
            f"Recordatorio de pago de pensión · {colegio}",
            (f"Hola.\n\nTe recordamos que la pensión de {matricula.estudiante.nombres} tiene pendiente: {meses_txt}.\n"
             "Si ya realizaste el pago, por favor envía el soporte a la secretaría para registrarlo.\n\n"
             f"Puedes consultar el estado en la plataforma del colegio.\n\n{colegio}"),
            settings.DEFAULT_FROM_EMAIL, correos, fail_silently=True,
        )
    return RecordatorioPago.objects.create(matricula=matricula, meses=meses_txt, enviado_a=", ".join(correos), enviado_por=usuario)
