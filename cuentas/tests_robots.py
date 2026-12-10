"""Robots en el ingreso y en «Olvidé mi contraseña»: se bloquea la conexión que ataca, nunca la cuenta."""
from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse

from . import proteccion
from .models import BloqueoRobot, IntentoIngreso, Usuario
from .pruebas import humano

CLAVE = "Clave-larga-123"


@override_settings(DETRAS_DE_PROXY=False)
class RobotsTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.papa = Usuario.objects.create_user("padre1", password=CLAVE, rol="ACUDIENTE", documento="91000001",
                                               email="papa@correo.co")
        cls.jefe = Usuario.objects.create_superuser("jefe", "jefe@colegio.co", CLAVE)

    def entrar(self, datos, ip="10.0.0.1"):
        return self.client.post(reverse("login"), datos, REMOTE_ADDR=ip)

    def test_el_formulario_trae_la_marca_y_la_casilla_invisible(self):
        r = self.client.get(reverse("login"))
        self.assertContains(r, f'name="{proteccion.CAMPO_MARCA}"')
        self.assertContains(r, f'name="{proteccion.CAMPO_TRAMPA}"')

    def test_persona_normal_entra(self):
        self.assertEqual(self.entrar(humano({"username": "91000001", "password": CLAVE})).status_code, 302)
        self.assertFalse(BloqueoRobot.objects.exists())

    def test_casilla_invisible_bloquea_la_conexion_no_la_cuenta(self):
        r = self.entrar(humano({"username": "91000001", "password": "x", proteccion.CAMPO_TRAMPA: "spam"}), "6.6.6.6")
        self.assertEqual(r.status_code, 429)
        self.assertTrue(BloqueoRobot.objects.filter(ip="6.6.6.6").exists())
        # El robot ya no puede ni con la clave correcta...
        self.assertEqual(self.entrar(humano({"username": "91000001", "password": CLAVE}), "6.6.6.6").status_code, 429)
        # ...pero la familia, desde su propia conexión, entra normal.
        self.assertEqual(self.entrar(humano({"username": "91000001", "password": CLAVE}), "10.0.0.9").status_code, 302)

    def test_envio_instantaneo_es_robot(self):
        r = self.entrar(humano({"username": "91000001", "password": "x"}, segundos=0), "6.6.6.7")
        self.assertEqual(r.status_code, 429)
        self.assertEqual(BloqueoRobot.objects.get().motivo, "Envió el formulario en menos de un segundo")

    def test_sin_marca_no_se_prueba_la_clave(self):
        r = self.entrar({"username": "91000001", "password": CLAVE}, "6.6.6.8")
        self.assertEqual(r.status_code, 400)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_rafaga_de_intentos_bloquea(self):
        for i in range(proteccion.RAFAGA_INTENTOS):
            self.entrar(humano({"username": f"9{i:07d}", "password": "x"}), "6.6.6.9")
        r = self.entrar(humano({"username": "91000001", "password": CLAVE}), "6.6.6.9")
        self.assertEqual(r.status_code, 429)
        self.assertTrue(BloqueoRobot.objects.filter(ip="6.6.6.9").exists())

    def test_avisa_por_correo_una_vez_cada_10_minutos(self):
        for ip in ("7.7.7.1", "7.7.7.2"):
            self.entrar(humano({"username": "91000001", "password": "x", proteccion.CAMPO_TRAMPA: "x"}), ip)
        avisos = [m for m in mail.outbox if "seguridad" in m.subject]
        self.assertEqual(len(avisos), 1)
        self.assertIn("jefe@colegio.co", avisos[0].to)
        self.assertIn("Ninguna cuenta quedó bloqueada", avisos[0].body)

    def test_desbloquear_desde_admin(self):
        self.entrar(humano({"username": "x", "password": "x", proteccion.CAMPO_TRAMPA: "x"}), "8.8.8.8")
        self.client.force_login(self.jefe)
        b = BloqueoRobot.objects.get()
        self.client.post(reverse("admin:cuentas_bloqueorobot_changelist"),
                         {"action": "desbloquear", "_selected_action": [b.pk]})
        self.client.logout()
        IntentoIngreso.objects.all().delete()
        self.assertEqual(self.entrar(humano({"username": "91000001", "password": CLAVE}), "8.8.8.8").status_code, 302)

    def test_robot_en_olvide_mi_contrasena(self):
        r = self.client.post(reverse("password_reset"),
                             humano({"email": "papa@correo.co", proteccion.CAMPO_TRAMPA: "x"}), REMOTE_ADDR="9.9.9.9")
        self.assertEqual(r.status_code, 429)
        self.assertFalse([m for m in mail.outbox if "papa@correo.co" in m.to])  # no se gastó el correo
        r = self.client.post(reverse("password_reset"), humano({"email": "papa@correo.co"}), REMOTE_ADDR="10.1.1.1")
        self.assertEqual(r.status_code, 302)
        self.assertTrue([m for m in mail.outbox if "papa@correo.co" in m.to])
