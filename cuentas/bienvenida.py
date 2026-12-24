"""Correo de bienvenida: usuario, contraseña inicial y enlace. A cada cuenta se le envía una sola vez.

Sale solo al crear la cuenta en Admin. Para las cuentas que ya existían, está la acción «Enviar correo de
bienvenida» en la lista de usuarios.
"""
import logging
import time

from django.conf import settings
from django.core.mail import send_mail
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone

from .backends import normalizar_documento

logger = logging.getLogger("django.cuentas")


# Envío a varias cuentas: se corta antes de los 60 s que el servidor le da a cada página; lo que falte queda pendiente.
SEGUNDOS_POR_TANDA = 25
FALLOS_SEGUIDOS = 3  # si el correo no responde (o se acabó el cupo del día), no se insiste con todos
PAUSA = 0.25  # segundos entre correos, para no pasar el límite por segundo del proveedor


def enviar_bienvenida(request, usuario, clave=None):
    """Devuelve True si el correo salió. Un fallo del correo nunca impide crear la cuenta.

    Sin «clave» (la persona ya la cambió) el correo no trae contraseña: recuerda cómo recuperarla.
    """
    from academico.models import ConfiguracionColegio

    from .models import Usuario
    # Se marca antes de enviar: dos clics seguidos no mandan dos correos.
    cuenta = Usuario.objects.filter(pk=usuario.pk)
    if not cuenta.filter(bienvenida_enviada=None).update(bienvenida_enviada=timezone.now()):
        return False
    try:
        colegio = ConfiguracionColegio.obtener().nombre
        cuerpo = render_to_string("registration/bienvenida_email.html", {
            "usuario": usuario,
            "clave": clave,
            "clave_es_documento": bool(clave and usuario.documento) and normalizar_documento(clave) == usuario.documento,
            "colegio": colegio,
            "enlace_ingreso": request.build_absolute_uri(reverse("login")),
            "enlace_cambio": request.build_absolute_uri(reverse("password_reset")),
        })
        enviado = bool(send_mail(f"Bienvenida a la plataforma · {colegio}", cuerpo,
                                 settings.DEFAULT_FROM_EMAIL, [usuario.email]))
    except Exception:  # el proveedor de correo puede fallar de muchas formas; la cuenta ya quedó creada
        logger.exception("No se pudo enviar la bienvenida al usuario %s", usuario.pk)
        enviado = False
    if not enviado:
        cuenta.update(bienvenida_enviada=None)  # queda pendiente para reintentar
    return enviado


def pendientes(usuarios):
    """Cuentas activas, con correo, a las que nunca se les ha enviado la bienvenida."""
    return usuarios.filter(is_active=True, bienvenida_enviada=None).exclude(email="")


def clave_inicial(usuario):
    """La contraseña inicial si la cuenta todavía la usa (la cédula, esté en «Documento» o como nombre de usuario), o None.

    La contraseña no se puede leer, pero sí comprobar si es la cédula, escrita con o sin puntos al crearla.
    """
    posibles = [usuario.documento, usuario.username, normalizar_documento(usuario.username)]
    documento = usuario.documento or normalizar_documento(usuario.username)
    if documento.isdigit():
        posibles.append(f"{int(documento):,}".replace(",", "."))  # 91.009.999
    for clave in dict.fromkeys(filter(None, posibles)):
        if usuario.check_password(clave):
            return clave
    return None


def enviar_a_existentes(request, usuarios):
    """Envía a las cuentas pendientes. Devuelve (enviados, faltan)."""
    inicio, enviados, fallos = time.monotonic(), 0, 0
    lista = list(pendientes(usuarios).order_by("pk"))
    for usuario in lista:
        if time.monotonic() - inicio > SEGUNDOS_POR_TANDA or fallos >= FALLOS_SEGUIDOS:
            break
        if enviar_bienvenida(request, usuario, clave_inicial(usuario)):
            enviados, fallos = enviados + 1, 0
        else:
            fallos += 1
        time.sleep(PAUSA)
    return enviados, len(lista) - enviados
