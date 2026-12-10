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


def limpiar(usuario):
    IntentoIngreso.objects.filter(usuario=_normalizar(usuario)).delete()
