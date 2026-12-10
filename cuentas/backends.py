"""Ingreso con número de cédula (o documento). El nombre de usuario sigue funcionando como respaldo."""
import re

from django.contrib.auth import get_user_model
from django.contrib.auth.backends import ModelBackend


def normalizar_documento(valor):
    """'91.000.001' o '91 000 001' → '91000001'. Pasaportes: letras en mayúscula."""
    return re.sub(r"[\s.\-]", "", valor or "").upper()


class CedulaOUsuarioBackend(ModelBackend):
    def authenticate(self, request, username=None, password=None, **kwargs):
        if username is None or password is None:
            return None
        Usuario = get_user_model()
        doc = normalizar_documento(username)
        usuario = Usuario.objects.filter(documento=doc).first() if doc else None
        if usuario is None:
            usuario = Usuario.objects.filter(username=username.strip()).first()
        if usuario is None:
            Usuario().set_password(password)  # mismo tiempo de respuesta exista o no la cuenta
            return None
        if usuario.check_password(password) and self.user_can_authenticate(usuario):
            return usuario
        return None
