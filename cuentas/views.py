from django.conf import settings
from django.contrib.auth import views as auth_views
from django.contrib.auth.forms import AuthenticationForm
from django.core.exceptions import ValidationError
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.views.decorators.debug import sensitive_post_parameters

from . import proteccion
from .backends import buscar_usuario
from .models import AutorizacionDatos

MENSAJE_BLOQUEO = ("Demasiados intentos fallidos. Por seguridad el ingreso quedó bloqueado unos minutos. "
                   "Espera 15 minutos o usa «Olvidé mi contraseña».")


MENSAJE_ROBOT = ("Por seguridad, el ingreso desde esta conexión quedó bloqueado. "
                 "Si crees que es un error, comunícate con el colegio.")
MENSAJE_VENCIDO = "La página estuvo abierta mucho tiempo. Vuelve a escribir tus datos e inténtalo de nuevo."


def _ip(request):
    return proteccion.ip_cliente(request)


class AntiRobotMixin:
    """Detecta robots (casilla invisible, envío instantáneo, ráfaga de intentos) y bloquea su conexión."""

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["marca_formulario"] = proteccion.marca_formulario()
        ctx["campo_marca"] = proteccion.CAMPO_MARCA
        ctx["campo_trampa"] = proteccion.CAMPO_TRAMPA
        return ctx

    def revisar_robot(self, request, usuario):
        """Devuelve una respuesta si hay que detener el envío; None si sigue normal."""
        if proteccion.ip_bloqueada(request):
            return self.detener(request, MENSAJE_ROBOT, 429)
        es_robot, motivo, vencido = proteccion.revisar_formulario(request)
        if not es_robot and proteccion.rafaga(request):
            es_robot, motivo = True, f"{proteccion.RAFAGA_INTENTOS} o más intentos fallidos en un minuto"
        if es_robot:
            proteccion.bloquear_robot(request, motivo, usuario)
            return self.detener(request, MENSAJE_ROBOT, 429)
        if vencido:
            proteccion.registrar_fallo(request, usuario)  # cuenta para los límites de la conexión
            return self.detener(request, MENSAJE_VENCIDO, 400)
        return None

    def detener(self, request, mensaje, estado):
        form = self.get_form_class()(**({"request": request} if self.pide_request else {}))
        return self.render_to_response(self.get_context_data(form=form, bloqueo=mensaje), status=estado)


class FormularioIngreso(AuthenticationForm):
    """Si la familia ya salió del colegio (y la clave es la correcta) se le explica por qué no puede entrar."""

    cuenta_cerrada = False

    def clean(self):
        try:
            return super().clean()
        except ValidationError:
            u = buscar_usuario(self.cleaned_data.get("username"))
            if u and u.desactivada_por_salida and not u.is_active and u.check_password(self.cleaned_data.get("password") or ""):
                self.cuenta_cerrada = True
            raise


class IngresoView(AntiRobotMixin, auth_views.LoginView):
    """Ingreso con freno a la fuerza bruta: 5 fallos seguidos por usuario (o 30 por IP) bloquean 15 minutos,
    y un robot detectado deja bloqueada su conexión 24 horas."""

    pide_request = True
    authentication_form = FormularioIngreso

    @classmethod
    def as_view(cls, **kwargs):
        return sensitive_post_parameters("password")(super().as_view(**kwargs))

    def post(self, request, *args, **kwargs):
        usuario = request.POST.get("username", "")
        detenido = self.revisar_robot(request, usuario)
        if detenido:
            return detenido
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


class RecuperarClaveView(AntiRobotMixin, auth_views.PasswordResetView):
    """«Olvidé mi contraseña» con la misma protección: los robots no pueden gastar los correos del colegio."""

    template_name = "registration/password_reset_form.html"
    pide_request = False

    def post(self, request, *args, **kwargs):
        detenido = self.revisar_robot(request, "")
        if detenido:
            return detenido
        if proteccion.bloqueado(request, ""):
            return self.detener(request, MENSAJE_BLOQUEO, 429)
        proteccion.registrar_pedido_clave(request)
        return super().post(request, *args, **kwargs)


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
