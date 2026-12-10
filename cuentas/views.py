from django.conf import settings
from django.contrib.auth import views as auth_views
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.views.decorators.debug import sensitive_post_parameters

from . import proteccion
from .models import AutorizacionDatos

MENSAJE_BLOQUEO = ("Demasiados intentos fallidos. Por seguridad el ingreso quedó bloqueado unos minutos. "
                   "Espera 15 minutos o usa «Olvidé mi contraseña».")


def _ip(request):
    return proteccion.ip_cliente(request)


class IngresoView(auth_views.LoginView):
    """Ingreso con freno a la fuerza bruta: 5 fallos seguidos por usuario (o 30 por IP) bloquean 15 minutos."""

    @classmethod
    def as_view(cls, **kwargs):
        return sensitive_post_parameters("password")(super().as_view(**kwargs))

    def post(self, request, *args, **kwargs):
        usuario = request.POST.get("username", "")
        if proteccion.bloqueado(request, usuario):
            form = self.get_form_class()(request)  # formulario vacío: ni siquiera se prueba la clave
            return self.render_to_response(self.get_context_data(form=form, bloqueo=MENSAJE_BLOQUEO), status=429)
        return super().post(request, *args, **kwargs)

    def form_invalid(self, form):
        proteccion.registrar_fallo(self.request, self.request.POST.get("username", ""))
        return super().form_invalid(form)

    def form_valid(self, form):
        proteccion.limpiar(form.get_user().get_username())
        return super().form_valid(form)


@login_required
def consentimiento(request):
    if request.user.ha_aceptado_datos():
        return redirect("inicio")
    if request.method == "POST" and request.POST.get("acepto") == "on":
        AutorizacionDatos.objects.create(
            usuario=request.user, version=settings.VERSION_AUTORIZACION, ip=_ip(request)
        )
        return redirect("inicio")
    return render(
        request,
        "cuentas/consentimiento.html",
        {"error": request.method == "POST", "version": settings.VERSION_AUTORIZACION},
    )
