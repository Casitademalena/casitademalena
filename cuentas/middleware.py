import time

from django.conf import settings
from django.contrib.auth import logout
from django.http import JsonResponse
from django.shortcuts import redirect
from django.urls import reverse
from django.utils.http import urlencode

RUTAS_LIBRES = ("/logo/", "/consentimiento/", "/logout/", "/sesion/", "/static/", "/admin/", "/recuperar/", "/verificar/")


class ConsentimientoMiddleware:
    """Obliga a cada acudiente a aceptar la autorización de datos vigente antes de ver nada."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        u = request.user
        if (
            u.is_authenticated
            and u.es_acudiente
            and not request.path.startswith(RUTAS_LIBRES)
            and not u.ha_aceptado_datos()
        ):
            return redirect("consentimiento")
        return self.get_response(request)


# Política de contenido: el portal solo carga recursos propios; nadie puede meterlo en un marco (iframe).
CSP = "; ".join([
    "default-src 'self'",
    "img-src 'self' data:",
    "style-src 'self' 'unsafe-inline'",
    "script-src 'self' 'unsafe-inline'",
    "object-src 'none'",
    "base-uri 'self'",
    "form-action 'self'",
    "frame-ancestors 'none'",
])


class CabecerasSeguridadMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        respuesta = self.get_response(request)
        respuesta.headers.setdefault("Content-Security-Policy", CSP)
        respuesta.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=(), payment=()")
        respuesta.headers.setdefault("Cross-Origin-Opener-Policy", "same-origin")
        if request.user.is_authenticated and "Cache-Control" not in respuesta.headers:
            respuesta.headers["Cache-Control"] = "private, no-cache"  # datos de menores: que no queden en cachés compartidas
        return respuesta


# --- Cierre de sesión por inactividad ----------------------------------------
CLAVE_ACTIVIDAD = "ultima_actividad"
RUTA_ESTADO = "/sesion/estado/"  # la consulta automática de la página no cuenta como actividad


def limite_inactividad():
    return int(settings.SESION_INACTIVIDAD_MINUTOS * 60)


def segundos_restantes(request):
    ultima = request.session.get(CLAVE_ACTIVIDAD)
    if ultima is None:
        return limite_inactividad()
    return int(ultima + limite_inactividad() - time.time())


class InactividadMiddleware:
    """Cierra la sesión de quien lleva más de SESION_INACTIVIDAD_MINUTOS sin usar el portal.

    Cada clic o página nueva reinicia el conteo. Al volver después del tiempo, la persona llega al ingreso
    con un aviso amable en vez de seguir viendo datos (de menores) en una pantalla olvidada."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.user.is_authenticated:
            es_consulta = request.path == RUTA_ESTADO
            if segundos_restantes(request) <= 0:
                logout(request)
                if es_consulta:
                    return JsonResponse({"activa": False, "restante": 0})
                destino = {"inactividad": "1"}
                if request.method == "GET":
                    destino["next"] = request.get_full_path()
                return self._a_ingreso(destino)
            if not es_consulta:
                request.session[CLAVE_ACTIVIDAD] = int(time.time())
        return self.get_response(request)

    @staticmethod
    def _a_ingreso(parametros):
        return redirect(f"{reverse('login')}?{urlencode(parametros)}")
