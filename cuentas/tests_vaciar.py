import os
from io import StringIO
from unittest import mock

from django.apps import apps
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from academico.models import AnioLectivo, ConfiguracionColegio, Estudiante, Grado, Materia
from cuentas.management.commands.vaciar_plataforma import A_BORRAR, SE_CONSERVA
from cuentas.models import Usuario
from pagos.models import Pago

SUPER = {"DJANGO_SUPERUSER_USERNAME": "direccion", "DJANGO_SUPERUSER_PASSWORD": "Clave-Larga-Prueba-2026",
         "DJANGO_SUPERUSER_EMAIL": "d@colegio.co"}


def salida():
    return StringIO()


class VaciarPlataformaTests(TestCase):
    def setUp(self):
        with mock.patch.dict(os.environ, {**SUPER, "CARGAR_DEMO": "1"}):
            call_command("preparar_servidor", stdout=salida())
        cfg = ConfiguracionColegio.objects.get()
        self.nit = cfg.nit

    def test_ninguna_tabla_queda_sin_decidir(self):
        decididas = {m for _, m in A_BORRAR} | set(SE_CONSERVA)
        propias = {m for app in ("cuentas", "academico", "mensajes", "documentos", "pagos", "certificados")
                   for m in apps.get_app_config(app).get_models()}
        self.assertEqual(propias - decididas, set())

    def test_sin_confirmar_no_borra(self):
        antes = Usuario.objects.count()
        with self.assertRaises(CommandError):
            call_command("vaciar_plataforma", stdout=salida())
        self.assertEqual(Usuario.objects.count(), antes)
        self.assertTrue(Estudiante.objects.exists())

    def test_vacia_y_deja_solo_el_superusuario(self):
        self.assertTrue(Pago.objects.exists() and Estudiante.objects.exists())
        call_command("vaciar_plataforma", confirmar=True, stdout=salida())
        self.assertEqual(list(Usuario.objects.values_list("username", flat=True)), ["direccion"])
        self.assertTrue(Usuario.objects.get().check_password(SUPER["DJANGO_SUPERUSER_PASSWORD"]))
        for _, modelo in A_BORRAR:
            self.assertFalse(modelo.objects.exists(), modelo.__name__)
        self.assertEqual(ConfiguracionColegio.objects.get().nit, self.nit)  # datos del colegio intactos
        self.assertTrue(Grado.objects.exists())

    def test_sin_superusuario_propio_no_borra(self):
        Usuario.objects.filter(username="direccion").delete()
        with self.assertRaises(CommandError):
            call_command("vaciar_plataforma", confirmar=True, stdout=salida())
        self.assertTrue(Estudiante.objects.exists())

    def test_variable_en_railway_corre_una_sola_vez_y_bloquea_la_demo(self):
        variables = {**SUPER, "VACIAR_PLATAFORMA": "1", "CARGAR_DEMO": "1", "REINICIAR_BOLETINES": "1"}
        with mock.patch.dict(os.environ, variables):
            call_command("preparar_servidor", stdout=salida())
        self.assertEqual(Usuario.objects.count(), 1)
        self.assertFalse(Materia.objects.exists())  # ni la demo ni reiniciar_boletines vuelven a crear nada
        # Ya con datos reales, un nuevo despliegue con las variables puestas no borra ni carga nada.
        AnioLectivo.objects.create(nombre="2027", activo=True)
        Usuario.objects.create_user("63999999", password="Una-Clave-Real-2027", rol="DOCENTE")
        with mock.patch.dict(os.environ, variables):
            call_command("preparar_servidor", stdout=salida())
        self.assertTrue(AnioLectivo.objects.filter(nombre="2027").exists())
        self.assertEqual(Usuario.objects.count(), 2)
        self.assertFalse(Usuario.objects.filter(username="padre1").exists())
