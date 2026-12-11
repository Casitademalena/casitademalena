"""La sesión se cierra sola tras SESION_INACTIVIDAD_MINUTOS sin actividad; cada clic reinicia el conteo."""
from unittest import mock

from django.test import TestCase, override_settings
from django.urls import reverse

from .middleware import CLAVE_ACTIVIDAD
from .models import Usuario

CLAVE = "Clave-larga-123"
INICIO = 1_000_000


def pagina():
    return reverse("panel")


@override_settings(SESION_INACTIVIDAD_MINUTOS=15)
class InactividadTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.jefe = Usuario.objects.create_superuser("jefe", "jefe@colegio.co", CLAVE)

    def setUp(self):
        self.reloj = mock.patch("cuentas.middleware.time.time", return_value=INICIO)
        self.ahora = self.reloj.start()
        self.addCleanup(self.reloj.stop)
        self.client.force_login(self.jefe)
        self.client.get(pagina())  # primera actividad

    def pasar(self, minutos):
        self.ahora.return_value += minutos * 60

    def sigue_adentro(self):
        return "_auth_user_id" in self.client.session

    def test_a_los_14_minutos_sigue_adentro(self):
        self.pasar(14)
        r = self.client.get(pagina())
        self.assertEqual(r.status_code, 200)
        self.assertTrue(self.sigue_adentro())

    def test_a_los_16_minutos_se_cierra_y_avisa(self):
        self.pasar(16)
        r = self.client.get(pagina())
        self.assertEqual(r.status_code, 302)
        self.assertIn("inactividad=1", r.url)
        self.assertFalse(self.sigue_adentro())
        r = self.client.get(r.url)
        self.assertContains(r, "sin actividad")

    def test_cada_clic_reinicia_el_conteo(self):
        for _ in range(4):  # 40 minutos en total, pero nunca más de 10 seguidos sin usarlo
            self.pasar(10)
            self.assertEqual(self.client.get(pagina()).status_code, 200)
        self.assertTrue(self.sigue_adentro())

    def test_al_volver_tras_el_cierre_regresa_a_la_misma_pagina(self):
        self.pasar(20)
        r = self.client.get(pagina())
        self.assertIn("next=", r.url)

    def test_la_consulta_automatica_no_cuenta_como_actividad(self):
        self.pasar(10)
        r = self.client.get(reverse("sesion_estado"))
        self.assertEqual(r.json(), {"activa": True, "restante": 5 * 60})
        self.assertEqual(self.client.session[CLAVE_ACTIVIDAD], INICIO)
        self.pasar(6)
        r = self.client.get(reverse("sesion_estado"))
        self.assertEqual(r.json(), {"activa": False, "restante": 0})
        self.assertFalse(self.sigue_adentro())

    def test_seguir_conectado_reinicia_el_conteo(self):
        self.pasar(14)
        r = self.client.post(reverse("sesion_seguir"))
        self.assertEqual(r.json(), {"activa": True, "restante": 15 * 60})
        self.pasar(14)
        self.assertEqual(self.client.get(pagina()).status_code, 200)

    def test_la_pagina_trae_el_aviso_con_el_limite(self):
        r = self.client.get(pagina())
        self.assertContains(r, 'data-limite="900"')
        self.assertContains(r, "js/sesion.js")

    def test_el_ingreso_sin_cierre_no_muestra_el_aviso(self):
        self.client.logout()
        self.assertNotContains(self.client.get(reverse("login")), "sin actividad")
