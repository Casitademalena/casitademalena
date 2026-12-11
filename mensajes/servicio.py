from django.conf import settings
from django.core.mail import EmailMessage
from django.db.models import Exists, OuterRef
from django.utils import timezone

from academico.models import Vinculo

from .models import Hilo, Lectura, MensajeHilo


def hilos_de(usuario):
    """Conversaciones que una persona puede ver."""
    if usuario.es_acudiente:
        hijos = Vinculo.objects.filter(acudiente=usuario, activo=True).values_list("estudiante_id", flat=True)
        return Hilo.objects.filter(estudiante_id__in=list(hijos))
    return Hilo.objects.filter(remitente=usuario)


def puede_ver(usuario, hilo):
    if usuario.es_acudiente:
        return Vinculo.objects.filter(acudiente=usuario, estudiante=hilo.estudiante, activo=True).exists()
    return hilo.remitente_id == usuario.pk


def con_no_leidos(qs, usuario):
    """Marca cada hilo con .nuevo = True si tiene mensajes de otra persona sin leer."""
    # Ojo: la lectura se compara con la conversación DEL MENSAJE (OuterRef("hilo")), no con el id del mensaje.
    # (Antes usaba OuterRef("pk") y comparaba con el id equivocado: los mensajes seguían como «sin leer».)
    lectura = Lectura.objects.filter(hilo=OuterRef("hilo"), usuario=usuario, leido__gte=OuterRef("fecha"))
    nuevos = MensajeHilo.objects.filter(hilo=OuterRef("pk")).exclude(autor=usuario).filter(~Exists(lectura))
    return qs.annotate(nuevo=Exists(nuevos))


def no_leidos(usuario):
    return con_no_leidos(hilos_de(usuario), usuario).filter(nuevo=True).count()


def marcar_leido(hilo, usuario):
    Lectura.objects.update_or_create(hilo=hilo, usuario=usuario, defaults={"leido": timezone.now()})


def correos_familia(estudiante):
    return sorted({
        v.acudiente.email for v in Vinculo.objects.filter(estudiante=estudiante, activo=True, acudiente__is_active=True).select_related("acudiente")
        if v.acudiente.email
    })


def avisar(correos, asunto):
    """Aviso por correo SIN el contenido (puede tener datos de menores): solo invita a entrar. Va en copia oculta."""
    if not correos:
        return
    from academico.models import ConfiguracionColegio
    colegio = ConfiguracionColegio.obtener().nombre
    EmailMessage(
        f"Nuevo mensaje en la plataforma · {colegio}",
        f"Hola.\n\nTienes un nuevo mensaje: «{asunto}».\nEntra a la plataforma del colegio para leerlo y responder.\n\n{colegio}",
        settings.DEFAULT_FROM_EMAIL, [settings.DEFAULT_FROM_EMAIL], bcc=correos,  # «Para» = el colegio; familias en copia oculta
    ).send(fail_silently=True)
