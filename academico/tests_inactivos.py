"""Desmarcar «Activo» en los datos del estudiante cierra las cuentas de sus acudientes; marcarlo las reabre."""
from datetime import date

from django.core.management import call_command
from django.urls import reverse

from cuentas.models import Usuario
from cuentas.pruebas import humano
from mensajes.servicio import correos_familia

from .models import CalificacionEvidencia, Estudiante, Matricula, Vinculo
from .tests_nuevos import Base

DATOS_ANA = {"tipo_documento": "TI", "documento": "1", "nombres": "Ana", "apellidos": "Uno", "fecha_nacimiento": "2020-01-01"}


class EstudianteInactivoTest(Base):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        call_command("crear_grupos", verbosity=0)  # la secretaría/rectora edita estudiantes con estos permisos

    def setUp(self):
        self.client.force_login(Usuario.objects.get(username="sec"))

    def guardar_ana(self, activo):
        url = reverse("admin:academico_estudiante_change", args=[self.ana.pk])
        datos = {**DATOS_ANA, **({"activo": "on"} if activo else {})}  # casilla desmarcada = no se envía
        r = self.client.post(url, datos, follow=True)
        self.assertEqual(r.status_code, 200)
        return r

    def recargar(self, *objs):
        for o in objs:
            o.refresh_from_db()

    def test_desmarcar_activo_cierra_la_cuenta_sin_borrar_nada(self):
        CalificacionEvidencia.objects.create(matricula=self.m_ana, evidencia=self.e1, periodo=self.p1, valor="LOGRADO")
        r = self.guardar_ana(activo=False)
        self.assertContains(r, "Se cerraron 1 cuenta(s) de acudientes")
        self.recargar(self.ana, self.papa, self.mama)
        self.assertFalse(self.ana.activo)
        self.assertFalse(self.papa.is_active)
        self.assertTrue(self.papa.desactivada_por_salida)
        self.assertTrue(self.mama.is_active)  # la mamá de otro niño no se toca
        self.assertTrue(Matricula.objects.filter(pk=self.m_ana.pk).exists())
        self.assertEqual(CalificacionEvidencia.objects.filter(matricula=self.m_ana).count(), 1)
        self.assertTrue(Vinculo.objects.filter(acudiente=self.papa, estudiante=self.ana, activo=True).exists())

    def test_el_papa_ya_no_puede_entrar(self):
        self.guardar_ana(activo=False)
        self.client.logout()
        r = self.client.post(reverse("login"), humano({"username": "papa", "password": "x"}))
        self.assertEqual(r.status_code, 200)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_la_sesion_abierta_del_papa_se_corta(self):
        papa = self.client_class()
        papa.force_login(self.papa)
        self.assertEqual(papa.get(reverse("inicio")).status_code, 200)
        self.guardar_ana(activo=False)
        r = papa.get(reverse("inicio"))
        self.assertEqual(r.status_code, 302)
        self.assertIn(reverse("login"), r["Location"])

    def test_marcar_activo_otra_vez_reabre_la_cuenta(self):
        self.guardar_ana(activo=False)
        r = self.guardar_ana(activo=True)
        self.assertContains(r, "Se reabrieron 1 cuenta(s)")
        self.recargar(self.papa)
        self.assertTrue(self.papa.is_active)
        self.assertFalse(self.papa.desactivada_por_salida)
        self.client.logout()
        r = self.client.post(reverse("login"), humano({"username": "papa", "password": "x"}))
        self.assertEqual(r.status_code, 302)  # entra con su misma clave

    def test_con_otro_hijo_activo_la_cuenta_sigue_abierta(self):
        Vinculo.objects.create(acudiente=self.papa, estudiante=self.luis, parentesco="PADRE")
        r = self.guardar_ana(activo=False)
        self.assertContains(r, "porque tiene(n) otro niño activo")
        self.recargar(self.papa)
        self.assertTrue(self.papa.is_active)

    def test_no_reabre_una_cuenta_que_el_colegio_cerro_a_mano(self):
        Usuario.objects.filter(pk=self.papa.pk).update(is_active=False)
        self.guardar_ana(activo=False)
        self.guardar_ana(activo=True)
        self.recargar(self.papa)
        self.assertFalse(self.papa.is_active)

    def test_editar_otros_datos_no_toca_las_cuentas(self):
        self.guardar_ana(activo=True)  # sin cambiar la casilla
        self.recargar(self.papa)
        self.assertTrue(self.papa.is_active)

    def test_un_hermanito_nuevo_reabre_la_cuenta(self):
        self.guardar_ana(activo=False)
        nuevo = Estudiante.objects.create(documento="9", nombres="Teo", apellidos="Uno", fecha_nacimiento=date(2022, 1, 1))
        Vinculo.objects.create(acudiente=self.papa, estudiante=nuevo, parentesco="PADRE")
        self.recargar(self.papa)
        self.assertTrue(self.papa.is_active)

    def test_no_se_avisa_por_correo_a_cuentas_cerradas(self):
        self.assertEqual(correos_familia(self.ana), ["papa@x.co"])
        self.guardar_ana(activo=False)
        self.assertEqual(correos_familia(self.ana), [])
