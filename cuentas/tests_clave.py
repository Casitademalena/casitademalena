"""Reglas de contraseña: mínimo 6 caracteres y puede ser el número de cédula."""
import re

from django.contrib.auth.password_validation import validate_password
from django.core import mail
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse

from .models import Usuario
from .pruebas import humano


class ReglasDeClaveTest(TestCase):
    def setUp(self):
        self.rectora = Usuario.objects.create_superuser("jefa", password="Clave-larga-123")

    def crear(self, clave, cedula="91009999"):
        self.client.force_login(self.rectora)
        return self.client.post(reverse("admin:cuentas_usuario_add"), {
            "username": cedula, "usable_password": "true", "password1": clave, "password2": clave,
            "first_name": "Laura", "last_name": "Pedraza", "email": f"{cedula}@correo.co", "rol": "ACUDIENTE",
            "tipo_documento": "CC", "documento": cedula,
            "autorizados-TOTAL_FORMS": "0", "autorizados-INITIAL_FORMS": "0",
        })

    def test_se_crea_la_cuenta_con_la_cedula_como_clave_y_se_ingresa(self):
        self.assertEqual(self.crear("91009999").status_code, 302)
        self.client.logout()
        r = self.client.post(reverse("login"), humano({"username": "91009999", "password": "91009999"}))
        self.assertEqual(r.status_code, 302)

    def test_minimo_seis(self):
        self.assertEqual(self.crear("sol74").status_code, 200)
        self.assertFalse(Usuario.objects.filter(username="91009999").exists())
        self.assertEqual(self.crear("sol748").status_code, 302)

    def test_se_rechazan_las_comunes_y_el_apellido(self):
        u = Usuario(username="91009999", first_name="Laura", last_name="Pedraza")
        for clave in ("123456", "pedraza"):
            with self.assertRaises(ValidationError, msg=clave):
                validate_password(clave, u)

    def test_recuperar_clave_acepta_la_cedula(self):
        u = Usuario.objects.create_user("91008888", password="Clave-larga-123", rol="ACUDIENTE",
                                        documento="91008888", email="p@correo.co")
        self.client.post(reverse("password_reset"), humano({"email": "p@correo.co"}))
        enlace = re.search(r"https?://[^/]+(/\S+)", mail.outbox[0].body).group(1)
        r = self.client.get(enlace, follow=True)
        r = self.client.post(r.redirect_chain[-1][0], {"new_password1": "91008888", "new_password2": "91008888"})
        self.assertEqual(r.status_code, 302)
        u.refresh_from_db()
        self.assertTrue(u.check_password("91008888"))
