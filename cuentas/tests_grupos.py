"""Los grupos «Secretaría» y «Docentes» son solo del superusuario: nadie más los ve, edita ni borra."""
from django.contrib.auth.models import Group, Permission
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from .models import Usuario


class GruposSoloSuperusuarioTest(TestCase):
    def setUp(self):
        call_command("crear_grupos", verbosity=0)
        self.jefa = Usuario.objects.create_superuser("jefa", password="Clave-larga-123")
        self.marta = Usuario.objects.create_user("marta", password="Clave-larga-123", rol="ADMIN", documento="63000001")
        self.lista = reverse("admin:auth_group_changelist")

    def url(self, accion, grupo):
        return reverse(f"admin:auth_group_{accion}", args=[grupo.pk])

    def test_administrativos_y_docentes_no_entran_ni_con_el_permiso_dado_a_mano(self):
        profe = Usuario.objects.create_user("profe", password="Clave-larga-123", rol="DOCENTE", documento="63000011")
        for u in (self.marta, profe):
            u.user_permissions.set(Permission.objects.filter(content_type__app_label="auth"))
            self.client.force_login(u)
            self.assertNotContains(self.client.get(reverse("admin:index")), self.lista)
            self.assertEqual(self.client.get(self.lista).status_code, 403)
            self.assertEqual(self.client.get(reverse("admin:auth_group_add")).status_code, 403)
            for g in Group.objects.all():
                for accion in ("change", "delete"):
                    self.assertEqual(self.client.get(self.url(accion, g)).status_code, 403)
                    self.assertEqual(self.client.post(self.url(accion, g), {"name": "X", "post": "yes"}).status_code, 403)
        self.assertEqual(set(Group.objects.values_list("name", flat=True)), {"Secretaría", "Docentes"})

    def test_un_administrativo_no_cambia_los_grupos_de_una_cuenta(self):
        profe = Usuario.objects.create_user("profe", password="Clave-larga-123", rol="DOCENTE", documento="63000011")
        self.client.force_login(self.marta)
        r = self.client.get(reverse("admin:cuentas_usuario_change", args=[profe.pk]))
        for campo in ("groups", "user_permissions", "is_superuser"):
            self.assertNotContains(r, f'name="{campo}"')

    def test_el_superusuario_si_los_maneja(self):
        self.client.force_login(self.jefa)
        doc = Group.objects.get(name="Docentes")
        self.assertEqual(self.client.get(self.lista).status_code, 200)
        self.assertEqual(self.client.post(self.url("change", doc), {"name": "Docentes 2"}).status_code, 302)
        self.assertEqual(self.client.post(self.url("delete", doc), {"post": "yes"}).status_code, 302)
