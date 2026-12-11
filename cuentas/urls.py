from django.contrib.auth import views as auth_views
from django.urls import path

from . import views

urlpatterns = [
    path("ingresar/", views.IngresoView.as_view(), name="login"),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("sesion/estado/", views.estado_sesion, name="sesion_estado"),
    path("sesion/seguir/", views.seguir_conectado, name="sesion_seguir"),
    path("consentimiento/", views.consentimiento, name="consentimiento"),
    # Recuperar contraseña (solo funciona con el correo registrado por el colegio)
    path("recuperar/", views.RecuperarClaveView.as_view(), name="password_reset"),
    path("recuperar/enviado/", auth_views.PasswordResetDoneView.as_view(), name="password_reset_done"),
    path("recuperar/<uidb64>/<token>/", auth_views.PasswordResetConfirmView.as_view(), name="password_reset_confirm"),
    path("recuperar/listo/", auth_views.PasswordResetCompleteView.as_view(), name="password_reset_complete"),
]
