"""Correo de bienvenida: sale una sola vez, al crear la cuenta, y nunca al editarla."""
from unittest import mock

from django.contrib.messages import get_messages
from django.core import mail
from django.test import TestCase
from django.urls import reverse

from .models import Usuario

SIN_AUTORIZADOS = {"autorizados-TOTAL_FORMS": "0", "autorizados-INITIAL_FORMS": "0"}


class BienvenidaTest(TestCase):
    def setUp(self):
        self.client.force_login(Usuario.objects.create_superuser("jefa", password="Clave-larga-123"))

    def crear(self, **cambios):
        datos = {
            "username": "91009999", "usable_password": "true", "password1": "91009999", "password2": "91009999",
            "first_name": "Laura", "last_name": "Pedraza", "email": "laura@correo.co", "rol": "ACUDIENTE",
            "tipo_documento": "CC", "documento": "91.009.999", **SIN_AUTORIZADOS, **cambios,
        }
        with self.captureOnCommitCallbacks(execute=True):
            return self.client.post(reverse("admin:cuentas_usuario_add"), datos)

    def avisos(self, respuesta):
        return " ".join(str(m) for m in get_messages(respuesta.wsgi_request))

    def test_al_crear_llega_usuario_clave_y_enlace(self):
        r = self.crear()
        self.assertEqual(r.status_code, 302)
        self.assertEqual(len(mail.outbox), 1)
        correo = mail.outbox[0]
        self.assertEqual(correo.to, ["laura@correo.co"])
        self.assertIn("Usuario (tu número de documento): 91009999", correo.body)
        self.assertIn("Contraseña inicial (tu mismo número de documento): 91009999", correo.body)
        self.assertIn("http://testserver/ingresar/", correo.body)
        self.assertIn("http://testserver/recuperar/", correo.body)
        self.assertIn("laura@correo.co", self.avisos(r))

    def test_al_editar_no_se_envia_nada(self):
        self.crear()
        mail.outbox.clear()
        u = Usuario.objects.get(username="91009999")
        with self.captureOnCommitCallbacks(execute=True):
            r = self.client.post(reverse("admin:cuentas_usuario_change", args=[u.pk]), {
                "username": u.username, "first_name": "Laura María", "last_name": "Pedraza", "email": "otra@correo.co",
                "is_active": "on", "rol": "ACUDIENTE", "tipo_documento": "CC", "documento": "91009999",
                "date_joined_0": "2026-01-01", "date_joined_1": "08:00:00", **SIN_AUTORIZADOS,
            })
        self.assertEqual(r.status_code, 302)
        u.refresh_from_db()
        self.assertEqual((u.first_name, u.email), ("Laura María", "otra@correo.co"))
        self.assertEqual(mail.outbox, [])

    def test_si_el_formulario_tiene_errores_no_se_envia(self):
        self.assertEqual(self.crear(password2="otra-cosa").status_code, 200)
        self.assertEqual(mail.outbox, [])

    def test_sin_correo_se_crea_y_avisa(self):
        r = self.crear(email="")
        self.assertTrue(Usuario.objects.filter(username="91009999").exists())
        self.assertEqual(mail.outbox, [])
        self.assertIn("no tiene correo", self.avisos(r))

    def test_sin_documento_y_con_otra_clave(self):
        self.crear(username="laura.p", documento="", password1="Sol-y-Luna-74", password2="Sol-y-Luna-74")
        self.assertIn("Usuario: laura.p", mail.outbox[0].body)
        self.assertIn("Contraseña inicial: Sol-y-Luna-74", mail.outbox[0].body)

    def test_si_falla_el_correo_la_cuenta_queda_creada(self):
        with mock.patch("cuentas.bienvenida.send_mail", side_effect=OSError("sin red")), \
                self.assertLogs("django.cuentas", "ERROR"):
            r = self.crear()
        self.assertEqual(r.status_code, 302)
        self.assertTrue(Usuario.objects.filter(username="91009999").exists())
        self.assertIn("no se pudo enviar", self.avisos(r))
