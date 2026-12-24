"""Correo de bienvenida: usuario, contraseña inicial y enlace. Solo se envía al crear la cuenta en Admin."""
import logging

from django.conf import settings
from django.core.mail import send_mail
from django.template.loader import render_to_string
from django.urls import reverse

from .backends import normalizar_documento

logger = logging.getLogger("django.cuentas")


def enviar_bienvenida(request, usuario, clave):
    """Devuelve True si el correo salió. Un fallo del correo nunca impide crear la cuenta."""
    from academico.models import ConfiguracionColegio
    colegio = ConfiguracionColegio.obtener().nombre
    cuerpo = render_to_string("registration/bienvenida_email.html", {
        "usuario": usuario,
        "clave": clave,
        "clave_es_documento": bool(usuario.documento) and normalizar_documento(clave) == usuario.documento,
        "colegio": colegio,
        "enlace_ingreso": request.build_absolute_uri(reverse("login")),
        "enlace_cambio": request.build_absolute_uri(reverse("password_reset")),
    })
    try:
        return bool(send_mail(f"Bienvenida a la plataforma · {colegio}", cuerpo,
                              settings.DEFAULT_FROM_EMAIL, [usuario.email]))
    except Exception:  # el proveedor de correo puede fallar de muchas formas; la cuenta ya quedó creada
        logger.exception("No se pudo enviar la bienvenida al usuario %s", usuario.pk)
        return False
