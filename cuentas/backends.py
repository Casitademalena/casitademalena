"""Ingreso con número de cédula (o documento). El nombre de usuario sigue funcionando como respaldo."""
import re

from django.contrib.auth import get_user_model
from django.contrib.auth.backends import ModelBackend


def normalizar_documento(valor):
    """'91.000.001' o '91 000 001' → '91000001'. Pasaportes: letras en mayúscula."""
    return re.sub(r"[\s.\-]", "", valor or "").upper()


def buscar_usuario(dato):
    """La cuenta que corresponde a lo que la persona escribió (cédula o, si no, usuario)."""
    Usuario = get_user_model()
    doc = normalizar_documento(dato)
    usuario = Usuario.objects.filter(documento=doc).first() if doc else None
    return usuario or Usuario.objects.filter(username=(dato or "").strip()).first()


class CedulaOUsuarioBackend(ModelBackend):
    def authenticate(self, request, username=None, password=None, **kwargs):
        if username is None or password is None:
            return None
        usuario = buscar_usuario(username)
        if usuario is None:
            get_user_model()().set_password(password)  # mismo tiempo de respuesta exista o no la cuenta
            return None
        if usuario.check_password(password) and self.user_can_authenticate(usuario):
            return usuario
        return None
