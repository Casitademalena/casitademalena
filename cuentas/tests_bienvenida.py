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


@mock.patch("cuentas.bienvenida.PAUSA", 0)
class BienvenidaExistentesTest(TestCase):
    def setUp(self):
        self.client.force_login(Usuario.objects.create_superuser("jefa", password="Clave-larga-123"))
        self.con_cedula = self.cuenta("91000001", "91000001")
        self.con_clave_propia = self.cuenta("91000002", "Sol-y-Luna-74")
        self.sin_correo = self.cuenta("91000003", "91000003", email="")
        self.inactivo = self.cuenta("91000004", "91000004", is_active=False)

    def cuenta(self, cedula, clave, **extra):
        return Usuario.objects.create_user(cedula, password=clave, documento=cedula, first_name=f"P{cedula}",
                                           **{"email": f"{cedula}@correo.co", **extra})

    def accion(self, **extra):
        ids = Usuario.objects.exclude(username="jefa").values_list("pk", flat=True)
        return self.client.post(reverse("admin:cuentas_usuario_changelist"), {
            "action": "enviar_correo_bienvenida", "_selected_action": list(ids), **extra}, follow=True)

    def test_primero_pide_confirmar(self):
        r = self.accion()
        self.assertContains(r, "91000001@correo.co")
        self.assertNotContains(r, "91000004@correo.co")
        self.assertEqual(mail.outbox, [])

    def test_envia_una_sola_vez_y_la_cedula_solo_a_quien_no_la_cambio(self):
        self.accion(confirmar="1")
        cuerpos = {m.to[0]: m.body for m in mail.outbox}
        self.assertEqual(set(cuerpos), {"91000001@correo.co", "91000002@correo.co"})
        self.assertIn("Contraseña inicial (tu mismo número de documento): 91000001", cuerpos["91000001@correo.co"])
        self.assertIn("la que tienes actualmente", cuerpos["91000002@correo.co"])
        self.assertNotIn("Contraseña inicial", cuerpos["91000002@correo.co"])
        self.accion(confirmar="1")
        self.assertEqual(len(mail.outbox), 2)

    def test_reconoce_la_cedula_como_usuario_o_con_puntos(self):
        Usuario.objects.create_user("91000005", password="91000005", email="cinco@correo.co")  # sin «Documento»
        self.cuenta("91000006", "91.000.006")
        self.accion(confirmar="1")
        cuerpos = {m.to[0]: m.body for m in mail.outbox}
        self.assertIn("Contraseña inicial: 91000005", cuerpos["cinco@correo.co"])
        self.assertIn("91.000.006", cuerpos["91000006@correo.co"])

    def test_si_falla_queda_pendiente(self):
        with mock.patch("cuentas.bienvenida.send_mail", side_effect=OSError("cupo")), \
                self.assertLogs("django.cuentas", "ERROR"):
            self.assertContains(self.accion(confirmar="1"), "Quedaron 2 por enviar")
        self.accion(confirmar="1")
        self.assertEqual(len(mail.outbox), 2)

    def test_docente_no_puede_enviar(self):
        self.client.force_login(Usuario.objects.create_user("profe", password="x", rol="DOCENTE"))
        self.assertEqual(self.accion(confirmar="1").status_code, 403)
        self.assertEqual(mail.outbox, [])
