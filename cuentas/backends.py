"""Ingreso con número de cédula (o documento). El nombre de usuario sigue funcionando como respaldo."""
import re

from django.contrib.auth import get_user_model
from django.contrib.auth.backends import ModelBackend

from config.sin_tildes import SinTildes, sin_tildes


def normalizar_documento(valor):
    """'91.000.001' o '91 000 001' → '91000001'. Pasaportes: letras en mayúscula."""
    return re.sub(r"[\s.\-]", "", valor or "").upper()


def buscar_cuenta(texto):
    """La cuenta que corresponde a lo escrito en «Documento o usuario», o None.

    Primero la cédula; luego el usuario tal cual; y por último el usuario sin importar tildes ni
    mayúsculas («Andres» entra como «andrés»), solo si hay una única cuenta que coincida.
    """
    Usuario = get_user_model()
    texto = (texto or "").strip()
    if not texto:
        return None
    doc = normalizar_documento(texto)
    cuenta = Usuario.objects.filter(documento=doc).first() if doc else None
    if cuenta is None:
        cuenta = Usuario.objects.filter(username=texto).first()
    if cuenta is None:
        parecidas = list(Usuario.objects.alias(_u=SinTildes("username")).filter(_u=sin_tildes(texto))[:2])
        cuenta = parecidas[0] if len(parecidas) == 1 else None
    return cuenta


class CedulaOUsuarioBackend(ModelBackend):
    def authenticate(self, request, username=None, password=None, **kwargs):
        if username is None or password is None:
            return None
        Usuario = get_user_model()
        usuario = buscar_cuenta(username)  # la contraseña sí distingue mayúsculas: eso no cambia
        if usuario is None:
            Usuario().set_password(password)  # mismo tiempo de respuesta exista o no la cuenta
            return None
        if usuario.check_password(password) and self.user_can_authenticate(usuario):
            return usuario
        return None
