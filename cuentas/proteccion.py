"""Freno a la adivinación de contraseñas: tras varios intentos fallidos se bloquea el ingreso un rato."""
from datetime import timedelta

from django.conf import settings
from django.utils import timezone

from .models import IntentoIngreso

MAX_POR_USUARIO = getattr(settings, "INGRESO_MAX_INTENTOS_USUARIO", 5)
MAX_POR_IP = getattr(settings, "INGRESO_MAX_INTENTOS_IP", 30)
VENTANA = timedelta(minutes=getattr(settings, "INGRESO_BLOQUEO_MINUTOS", 15))


def ip_cliente(request):
    """IP real. Solo se cree en X-Forwarded-For si el servidor está detrás de un proxy de confianza."""
    if getattr(settings, "DETRAS_DE_PROXY", False):
        adelantada = request.META.get("HTTP_X_FORWARDED_FOR", "")
        if adelantada:
            return adelantada.split(",")[-1].strip() or None
    return request.META.get("REMOTE_ADDR") or None


def _normalizar(usuario):
    """Clave del bloqueo: la CUENTA (no lo que se escribió), así cédula y usuario cuentan juntos los intentos."""
    from .backends import normalizar_documento
    from .models import Usuario
    texto = (usuario or "").strip()
    doc = normalizar_documento(texto)
    cuenta = (Usuario.objects.filter(documento=doc).values_list("username", flat=True).first() if doc else None) \
        or Usuario.objects.filter(username=texto).values_list("username", flat=True).first()
    return (cuenta or texto).lower()[:150]


def bloqueado(request, usuario):
    if ip_bloqueada(request):
        return True
    desde = timezone.now() - VENTANA
    recientes = IntentoIngreso.objects.filter(fecha__gte=desde)
    if usuario and recientes.filter(usuario=_normalizar(usuario)).count() >= MAX_POR_USUARIO:
        return True
    ip = ip_cliente(request)
    return bool(ip) and recientes.filter(ip=ip).count() >= MAX_POR_IP


def registrar_fallo(request, usuario):
    IntentoIngreso.objects.create(usuario=_normalizar(usuario), ip=ip_cliente(request))
    # limpieza: los intentos viejos no sirven para nada
    IntentoIngreso.objects.filter(fecha__lt=timezone.now() - timedelta(days=30)).delete()


def registrar_pedido_clave(request):
    """Cada pedido de «Olvidé mi contraseña» cuenta para los límites de la conexión (no de una cuenta)."""
    IntentoIngreso.objects.create(usuario="(recuperar clave)", ip=ip_cliente(request))


def limpiar(usuario):
    IntentoIngreso.objects.filter(usuario=_normalizar(usuario)).delete()


# --- Robots -------------------------------------------------------------------------------------------
# Señales que una persona no deja: llenar una casilla invisible, enviar el formulario casi al instante de
# abrirlo, o muchos intentos fallidos en un minuto. Al detectarlas se bloquea la CONEXIÓN que ataca (no la
# cuenta atacada) por BLOQUEO_ROBOT_HORAS, se registra en Admin y se avisa por correo a los superusuarios.
from django.core import signing  # noqa: E402
from django.core.mail import send_mail  # noqa: E402

BLOQUEO_ROBOT = timedelta(hours=getattr(settings, "BLOQUEO_ROBOT_HORAS", 24))
SEGUNDOS_MINIMOS = getattr(settings, "INGRESO_SEGUNDOS_MINIMOS", 1.0)
RAFAGA_INTENTOS = getattr(settings, "INGRESO_RAFAGA_INTENTOS", 10)  # fallos desde una conexión...
RAFAGA_VENTANA = timedelta(seconds=60)                              # ...en este tiempo
VIGENCIA_FORMULARIO = 12 * 60 * 60  # un formulario abierto sirve 12 horas
CAMPO_TRAMPA = "campo_extra"  # casilla invisible: las personas no la ven ni la llenan
CAMPO_MARCA = "marca_formulario"
_SAL = "cuentas.antirobot"


def marca_formulario():
    """Marca firmada con la hora en que se abrió el formulario (no se puede falsificar)."""
    return signing.TimestampSigner(salt=_SAL).sign("f")


def revisar_formulario(request):
    """Devuelve (es_robot, motivo, formulario_vencido)."""
    if request.POST.get(CAMPO_TRAMPA, "").strip():
        return True, "Llenó la casilla invisible", False
    marca = request.POST.get(CAMPO_MARCA, "")
    firmador = signing.TimestampSigner(salt=_SAL)
    try:
        firmador.unsign(marca, max_age=VIGENCIA_FORMULARIO)
    except signing.SignatureExpired:
        return False, "", True
    except signing.BadSignature:
        # Sin marca: no abrió el formulario (un programa que envía directo). No se prueba la clave.
        return False, "", True
    try:
        firmador.unsign(marca, max_age=SEGUNDOS_MINIMOS)
        return True, "Envió el formulario en menos de un segundo", False
    except signing.SignatureExpired:
        return False, "", False


def rafaga(request):
    ip = ip_cliente(request)
    if not ip:
        return False
    desde = timezone.now() - RAFAGA_VENTANA
    return IntentoIngreso.objects.filter(ip=ip, fecha__gte=desde).count() >= RAFAGA_INTENTOS


def ip_bloqueada(request):
    from .models import BloqueoRobot
    ip = ip_cliente(request)
    return bool(ip) and BloqueoRobot.objects.filter(ip=ip, hasta__gt=timezone.now()).exists()


def bloquear_robot(request, motivo, usuario=""):
    """Bloquea la conexión, la deja en Admin y avisa por correo (máximo un aviso cada 10 minutos)."""
    import logging

    from .models import BloqueoRobot, Usuario
    ip = ip_cliente(request)
    if not ip:
        return
    ahora = timezone.now()
    aviso_reciente = BloqueoRobot.objects.filter(fecha__gte=ahora - timedelta(minutes=10)).exists()
    BloqueoRobot.objects.create(ip=ip, motivo=motivo[:200], usuario_intentado=(usuario or "")[:150],
                                hasta=ahora + BLOQUEO_ROBOT)
    logging.getLogger("django.security").warning("Robot bloqueado: %s (%s) intentó «%s»", ip, motivo, usuario)
    if aviso_reciente:
        return
    correos = list(Usuario.objects.filter(is_superuser=True, is_active=True).exclude(email="")
                   .values_list("email", flat=True))
    if correos:
        horas = int(BLOQUEO_ROBOT.total_seconds() // 3600)
        send_mail(
            "Aviso de seguridad: se bloqueó un intento automático de ingreso",
            (f"Hola.\n\nLa plataforma detectó un robot intentando entrar y bloqueó su conexión por {horas} horas.\n\n"
             f"Motivo: {motivo}\nCédula o usuario que intentó: {usuario or '(ninguno)'}\nConexión (IP): {ip}\n\n"
             "Ninguna cuenta quedó bloqueada: las familias y el personal pueden seguir entrando normalmente.\n"
             "Si fue una persona del colegio, puedes desbloquearla en Admin → Conexiones bloqueadas (robots)."),
            settings.DEFAULT_FROM_EMAIL, correos, fail_silently=True,
        )
