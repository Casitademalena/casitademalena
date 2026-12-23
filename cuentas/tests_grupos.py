"""El grupo de permisos sigue al rol: al cambiar de rol no se conservan los permisos del anterior."""
from django.contrib.auth.models import Group
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from .models import Usuario


class GrupoSegunRolTest(TestCase):
    def setUp(self):
        call_command("crear_grupos", verbosity=0)
        self.jefa = Usuario.objects.create_superuser("jefa", password="Clave-larga-123")
        self.u = Usuario.objects.create_user("marta", password="Clave-larga-123", rol="ADMIN", documento="63000001")

    def grupos(self, u=None):
        return sorted((u or self.u).groups.values_list("name", flat=True))

    def test_cambiar_rol_cambia_el_grupo(self):
        self.assertEqual(self.grupos(), ["Secretaría"])
        for rol, esperado in (("DOCENTE", ["Docentes"]), ("ADMIN", ["Secretaría"]), ("ACUDIENTE", [])):
            self.u.rol = rol
            self.u.save()
            self.assertEqual(self.grupos(), esperado)

    def test_desde_la_pantalla_de_usuarios(self):
        """El superusuario ve los grupos marcados y los vuelve a enviar: igual manda el rol."""
        self.client.force_login(self.jefa)
        url = reverse("admin:cuentas_usuario_change", args=[self.u.pk])
        extra = Group.objects.create(name="Otro")
        r = self.client.post(url, {
            "username": "marta", "is_active": "on", "is_staff": "on", "rol": "DOCENTE", "tipo_documento": "CC",
            "documento": "63000001", "groups": [Group.objects.get(name="Secretaría").pk, extra.pk],
            "date_joined_0": "2026-01-01", "date_joined_1": "08:00:00",
            "autorizados-TOTAL_FORMS": "0", "autorizados-INITIAL_FORMS": "0",
        })
        self.assertEqual(r.status_code, 302)
        self.assertEqual(self.grupos(), ["Docentes", "Otro"])
        self.assertFalse(Usuario.objects.get(pk=self.u.pk).has_perm("cuentas.add_usuario"))

    def test_al_desplegar_se_arreglan_los_que_quedaron_mal(self):
        profe = Usuario.objects.create_user("profe", password="Clave-larga-123", rol="DOCENTE")
        profe.groups.add(Group.objects.get(name="Secretaría"))
        call_command("crear_grupos", verbosity=0)
        self.assertEqual(self.grupos(profe), ["Docentes"])
        self.assertEqual(self.grupos(), ["Secretaría"])
