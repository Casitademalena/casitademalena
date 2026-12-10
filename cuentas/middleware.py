from django.shortcuts import redirect

RUTAS_LIBRES = ("/logo/", "/consentimiento/", "/logout/", "/static/", "/admin/", "/recuperar/", "/verificar/")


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
