from unittest import mock

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase

VARS = {"DJANGO_SUPERUSER_USERNAME": "direccion", "DJANGO_SUPERUSER_PASSWORD": "Clave-Larga-Prueba-2026", "DJANGO_SUPERUSER_EMAIL": "d@colegio.co"}


class PrepararServidorTests(TestCase):
    def test_crea_superusuario_una_sola_vez(self):
        with mock.patch.dict("os.environ", VARS):
            call_command("preparar_servidor", stdout=mock.MagicMock())
            u = get_user_model().objects.get(username="direccion")
            self.assertTrue(u.is_superuser and u.check_password(VARS["DJANGO_SUPERUSER_PASSWORD"]))
            u.set_password("Otra-Clave-Cambiada-99"); u.save()
            call_command("preparar_servidor", stdout=mock.MagicMock())
        u.refresh_from_db()
        self.assertTrue(u.check_password("Otra-Clave-Cambiada-99"))  # no se pisa la clave cambiada

    def test_no_crea_superusuario_llamado_admin(self):
        with mock.patch.dict("os.environ", {**VARS, "DJANGO_SUPERUSER_USERNAME": "admin"}):
            call_command("preparar_servidor", stdout=mock.MagicMock(), stderr=mock.MagicMock())
        self.assertFalse(get_user_model().objects.filter(username="admin").exists())

    def test_sin_variables_no_hace_nada(self):
        with mock.patch.dict("os.environ", {}, clear=False):
            for k in [*VARS, "CARGAR_DEMO"]:
                __import__("os").environ.pop(k, None)
            call_command("preparar_servidor", stdout=mock.MagicMock())
        self.assertEqual(get_user_model().objects.count(), 0)


class CorreoResendTests(TestCase):
    """El envío por la API de Resend (HTTPS) arma bien el correo: Railway bloquea SMTP en Trial/Hobby."""

    def test_recuperar_clave_por_resend(self):
        from django.core import mail as dj_mail
        from django.test import override_settings

        respuesta = mock.MagicMock(status_code=200)
        respuesta.json.return_value = {"id": "abc"}
        with override_settings(EMAIL_BACKEND="anymail.backends.resend.EmailBackend",
                               ANYMAIL={"RESEND_API_KEY": "re_prueba"}, DEFAULT_FROM_EMAIL="avisos@colegio.co"), \
                mock.patch("requests.Session.request", return_value=respuesta) as peticion:
            enviados = dj_mail.EmailMessage("Asunto", "Cuerpo", None, ["avisos@colegio.co"], bcc=["papa@x.co"]).send()
        self.assertEqual(enviados, 1)
        llamada = str(peticion.call_args)
        self.assertIn("api.resend.com", llamada)
        self.assertIn("papa@x.co", llamada)
