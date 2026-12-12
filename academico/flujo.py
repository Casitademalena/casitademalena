"""
Flujo del boletín por estudiante y periodo:
BORRADOR (los docentes diligencian) → el director de grupo firma y envía → ENVIADO
→ la rectoría/administración aprueba y firma → APROBADO (lo ven las familias).
Desde ENVIADO o APROBADO se puede DEVOLVER al docente con un motivo.
"""
from django.conf import settings
from django.core.mail import EmailMessage
from django.utils import timezone

from .acceso import es_admin
from .models import AsignacionDocente, CalificacionEvidencia, EvidenciaAprendizaje, InformePeriodo, Nota, Vinculo

E = InformePeriodo.Estado


def puede_firmar_docente(user, curso):
    """Firma como docente el director de grupo (o la administración si el curso no tiene director)."""
    return curso.director_id == user.pk or es_admin(user)


def puede_aprobar(user):
    return es_admin(user)


def editable_por(user, informe):
    if es_admin(user):
        return True
    return (not informe.periodo.cerrado) and informe.estado in (E.BORRADOR, E.DEVUELTO)


def faltantes(informe):
    """
    Lo que falta calificar para poder enviar el boletín: los propósitos (con docente) que tienen evidencias de
    aprendizaje sin calificar en el periodo. En un boletín del formato anterior, las dimensiones sin valoración.
    """
    from .boletin import es_formato_anterior

    curso = informe.matricula.curso
    asignadas = AsignacionDocente.objects.filter(curso=curso).values_list("materia_id", flat=True)
    if es_formato_anterior(informe.matricula, informe.periodo):
        nombres = set(AsignacionDocente.objects.filter(curso=curso).values_list("materia__nombre", flat=True))
        hechas = set(Nota.objects.filter(matricula=informe.matricula, periodo=informe.periodo).values_list("materia__nombre", flat=True))
        return sorted(nombres - hechas)
    evidencias = list(EvidenciaAprendizaje.objects.filter(curso=curso, materia_id__in=asignadas).select_related("materia")
                      .order_by("materia__orden", "materia__nombre"))
    if not evidencias:
        return ["el curso aún no tiene evidencias de aprendizaje"]
    hechas = set(CalificacionEvidencia.objects.filter(matricula=informe.matricula, periodo=informe.periodo)
                 .values_list("evidencia_id", flat=True))
    pendientes = {}
    for ev in evidencias:
        if ev.pk not in hechas:
            pendientes[ev.materia.nombre] = pendientes.get(ev.materia.nombre, 0) + 1
    return [f"{nombre} ({n} evidencia{'s' if n > 1 else ''})" for nombre, n in pendientes.items()]


def _cambiar(informe, desde, **cambios):
    """
    Cambio de estado atómico: solo se aplica si el boletín sigue en uno de los estados esperados.
    Si dos personas pulsan a la vez (p. ej. dos aprobaciones), solo una gana y nadie pisa a nadie.
    """
    cambios["actualizado"] = timezone.now()
    hecho = InformePeriodo.objects.filter(pk=informe.pk, estado__in=desde).update(**cambios)
    informe.refresh_from_db()
    return bool(hecho)


def enviar(informe, user):
    if informe.estado not in (E.BORRADOR, E.DEVUELTO) or faltantes(informe):
        return False
    return _cambiar(informe, (E.BORRADOR, E.DEVUELTO), estado=E.ENVIADO, enviado_por=user,
                    enviado_en=timezone.now(), nota_devolucion="")


def aprobar(informe, user):
    if informe.estado != E.ENVIADO:
        return False
    if _cambiar(informe, (E.ENVIADO,), estado=E.APROBADO, aprobado_por=user, aprobado_en=timezone.now()):
        _avisar_familia(informe)
        return True
    return False


def devolver(informe, user, motivo):
    if informe.estado not in (E.ENVIADO, E.APROBADO):
        return False
    return _cambiar(informe, (E.ENVIADO, E.APROBADO), estado=E.DEVUELTO, nota_devolucion=motivo,
                    aprobado_por=None, aprobado_en=None)


def _avisar_familia(informe):
    est = informe.matricula.estudiante
    correos = sorted({v.acudiente.email for v in Vinculo.objects.filter(estudiante=est, activo=True, puede_ver_notas=True, acudiente__is_active=True)
                      .select_related("acudiente") if v.acudiente.email})
    if not correos:
        return
    from .models import ConfiguracionColegio
    colegio = ConfiguracionColegio.obtener().nombre
    EmailMessage(
        f"Boletín disponible · {colegio}",
        f"Hola.\n\nYa puedes consultar el boletín de {est.nombres} del {informe.periodo.nombre.lower()} en la plataforma del colegio.\n\n{colegio}",
        settings.DEFAULT_FROM_EMAIL, [settings.DEFAULT_FROM_EMAIL], bcc=correos,  # «Para» = el colegio; familias en copia oculta
    ).send(fail_silently=True)
