"""Versión 5: ingreso con cédula, usuario de respaldo y recuperación de contraseña por correo."""
from django.core import mail
from django.test import TestCase
from django.urls import reverse

from .models import IntentoIngreso, Usuario
from .pruebas import humano


class IngresoConCedulaTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.papa = Usuario.objects.create_user("padre1", password="Clave-larga-123", rol="ACUDIENTE",
                                               documento="91.000.001", email="papa@correo.co")
        cls.profe = Usuario.objects.create_user("profe", password="Clave-larga-123", rol="DOCENTE")  # sin cédula

    def ingresar(self, dato, clave="Clave-larga-123"):
        return self.client.post(reverse("login"), humano({"username": dato, "password": clave}))

    def test_la_cedula_se_guarda_sin_puntos(self):
        self.assertEqual(Usuario.objects.get(pk=self.papa.pk).documento, "91000001")

    def test_entra_con_cedula_con_o_sin_puntos(self):
        for dato in ("91000001", "91.000.001", " 91 000 001 "):
            r = self.ingresar(dato)
            self.assertEqual(r.status_code, 302, dato)
            self.assertEqual(int(self.client.session["_auth_user_id"]), self.papa.pk)
            self.client.logout()

    def test_usuario_sigue_funcionando_de_respaldo(self):
        self.assertEqual(self.ingresar("profe").status_code, 302)
        self.client.logout()
        self.assertEqual(self.ingresar("padre1").status_code, 302)

    def test_clave_errada(self):
        r = self.ingresar("91000001", "mala")
        self.assertContains(r, "Cédula o contraseña incorrectas")

    def test_bloqueo_cuenta_junta_cedula_y_usuario(self):
        for dato in ("91000001", "padre1", "91.000.001", "padre1", "91000001"):
            self.ingresar(dato, "mala")
        self.assertEqual(IntentoIngreso.objects.filter(usuario="padre1").count(), 5)
        self.assertEqual(self.ingresar("padre1").status_code, 429)  # ni con la clave buena, por ningún camino
        self.assertEqual(self.ingresar("91000001").status_code, 429)

    def test_recupera_la_clave_con_el_correo(self):
        r = self.client.post(reverse("password_reset"), humano({"email": "papa@correo.co"}))
        self.assertEqual(r.status_code, 302)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("papa@correo.co", mail.outbox[0].to)
        self.client.post(reverse("password_reset"), humano({"email": "nadie@correo.co"}))
        self.assertEqual(len(mail.outbox), 1)  # a un correo desconocido no se envía nada (ni se revela si existe)
