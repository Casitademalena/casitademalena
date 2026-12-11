"""Niños que salen del colegio: se cierran las cuentas de sus familias sin borrar nada, y se pueden reabrir."""
from datetime import date

from django.urls import reverse

from cuentas.models import Usuario
from cuentas.pruebas import humano
from mensajes.servicio import correos_familia

from .models import Estudiante, Matricula, Nota, Vinculo
from .tests_nuevos import Base


class EgresadosTest(Base):
    def ficha(self, est, accion):
        return self.client.post(reverse("g_ficha", args=[est.pk]), {"accion": accion})

    def recargar(self, *objs):
        for o in objs:
            o.refresh_from_db()

    def ingresar(self, usuario, clave="x"):
        self.client.logout()
        return self.client.post(reverse("login"), humano({"username": usuario, "password": clave}))

    def test_marcar_egresado_cierra_la_cuenta_sin_borrar_nada(self):
        Nota.objects.create(matricula=self.m_ana, materia=self.cog, periodo=self.p1, valor=95)
        self.entrar("sec")
        r = self.ficha(self.ana, "egresado")
        self.assertRedirects(r, reverse("g_ficha", args=[self.ana.pk]))
        self.recargar(self.ana, self.papa, self.mama)
        self.assertFalse(self.ana.activo)
        self.assertIsNotNone(self.ana.fecha_salida)
        self.assertFalse(self.papa.is_active)
        self.assertTrue(self.papa.desactivada_por_salida)
        self.assertTrue(self.mama.is_active)  # la mamá de otro niño no se toca
        # El historial sigue ahí.
        self.assertTrue(Matricula.objects.filter(pk=self.m_ana.pk).exists())
        self.assertEqual(Nota.objects.filter(matricula=self.m_ana).count(), 1)
        self.assertTrue(Vinculo.objects.filter(acudiente=self.papa, estudiante=self.ana, activo=True).exists())
        # La ficha lo muestra como egresado y con la cuenta cerrada.
        r = self.client.get(reverse("g_ficha", args=[self.ana.pk]))
        self.assertContains(r, "Egresado desde")
        self.assertContains(r, "cuenta cerrada")

    def test_la_familia_ya_no_entra_y_se_le_explica(self):
        self.entrar("sec")
        self.ficha(self.ana, "egresado")
        r = self.ingresar("papa")
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "terminó su paso por el colegio")
        r = self.ingresar("papa", "mala")  # con la clave errada no se revela nada
        self.assertContains(r, "Cédula o contraseña incorrectas")
        self.assertNotContains(r, "terminó su paso")

    def test_la_sesion_abierta_se_corta(self):
        self.entrar("papa")
        self.assertEqual(self.client.get(reverse("inicio")).status_code, 200)
        from .salida import marcar_egresados
        marcar_egresados([self.ana])
        r = self.client.get(reverse("inicio"))
        self.assertEqual(r.status_code, 302)
        self.assertIn(reverse("login"), r["Location"])

    def test_con_un_hermanito_en_el_colegio_la_cuenta_sigue_abierta(self):
        Vinculo.objects.create(acudiente=self.papa, estudiante=self.luis, parentesco="PADRE")
        self.entrar("sec")
        r = self.ficha(self.ana, "egresado")
        self.assertContains(self.client.get(r["Location"]), "sigue abierta porque tiene otro niño")
        self.recargar(self.papa)
        self.assertTrue(self.papa.is_active)
        self.ficha(self.luis, "egresado")  # sale el último: ahora sí se cierra
        self.recargar(self.papa, self.mama)
        self.assertFalse(self.papa.is_active)
        self.assertFalse(self.mama.is_active)

    def test_fin_de_anio_varios_a_la_vez_solo_de_ese_curso(self):
        otro = Estudiante.objects.create(documento="3", nombres="Eva", apellidos="Tres", fecha_nacimiento=date(2020, 1, 1))
        Matricula.objects.create(estudiante=otro, curso=self.otro_curso)
        self.entrar("sec")
        url = reverse("g_estudiantes_curso", args=[self.curso.pk])
        self.assertContains(self.client.get(url), "Fin de año: marcar egresados")
        r = self.client.post(url, {"accion": "egresados", "estudiante": [self.ana.pk, self.luis.pk, otro.pk, "x"]})
        self.assertRedirects(r, url)
        self.recargar(self.ana, self.luis, otro, self.papa, self.mama)
        self.assertFalse(self.ana.activo)
        self.assertFalse(self.luis.activo)
        self.assertTrue(otro.activo)  # no es de este curso: no se toca
        self.assertFalse(self.papa.is_active)
        self.assertFalse(self.mama.is_active)
        self.assertContains(self.client.get(url), "Egresado")

    def test_reactivar_desde_la_lista_de_egresados(self):
        self.entrar("sec")
        self.ficha(self.ana, "egresado")
        r = self.client.get(reverse("g_egresados"))
        self.assertContains(r, "Uno Ana")
        self.assertContains(r, "cuenta cerrada")
        r = self.client.post(reverse("g_egresados"), {"accion": "reactivar", "estudiante": self.ana.pk})
        self.assertRedirects(r, reverse("g_egresados"))
        self.recargar(self.ana, self.papa)
        self.assertTrue(self.ana.activo)
        self.assertIsNone(self.ana.fecha_salida)
        self.assertTrue(self.papa.is_active)
        self.assertFalse(self.papa.desactivada_por_salida)
        self.assertEqual(self.ingresar("papa").status_code, 302)  # entra con su misma clave

    def test_reactivar_no_abre_una_cuenta_que_el_colegio_cerro_a_mano(self):
        Usuario.objects.filter(pk=self.papa.pk).update(is_active=False)
        self.entrar("sec")
        self.ficha(self.ana, "egresado")
        self.ficha(self.ana, "reactivar")
        self.recargar(self.ana, self.papa)
        self.assertTrue(self.ana.activo)
        self.assertFalse(self.papa.is_active)

    def test_un_hermanito_nuevo_reabre_la_cuenta(self):
        self.entrar("sec")
        self.ficha(self.ana, "egresado")
        nuevo = Estudiante.objects.create(documento="9", nombres="Teo", apellidos="Uno", fecha_nacimiento=date(2022, 1, 1))
        Vinculo.objects.create(acudiente=self.papa, estudiante=nuevo, parentesco="PADRE")
        self.recargar(self.papa)
        self.assertTrue(self.papa.is_active)

    def test_solo_secretaria_marca_o_reactiva(self):
        self.entrar("prof")
        self.assertEqual(self.ficha(self.ana, "egresado").status_code, 403)
        self.assertNotContains(self.client.get(reverse("g_ficha", args=[self.ana.pk])), "Marcar como egresado")
        url = reverse("g_estudiantes_curso", args=[self.curso.pk])
        self.assertNotContains(self.client.get(url), "Fin de año")
        self.assertEqual(self.client.post(url, {"accion": "egresados", "estudiante": [self.ana.pk]}).status_code, 403)
        self.assertEqual(self.client.get(reverse("g_egresados")).status_code, 403)
        self.recargar(self.ana, self.papa)
        self.assertTrue(self.ana.activo)
        self.assertTrue(self.papa.is_active)

    def test_desmarcar_activo_en_el_admin_tambien_cierra_las_cuentas(self):
        sup = Usuario.objects.create_superuser("root", password="x")
        self.client.force_login(sup)
        url = reverse("admin:academico_estudiante_change", args=[self.ana.pk])
        datos = {"tipo_documento": "TI", "documento": "1", "nombres": "Ana", "apellidos": "Uno",
                 "fecha_nacimiento": "2020-01-01"}  # sin «activo»: la casilla queda desmarcada
        self.assertEqual(self.client.post(url, datos).status_code, 302)
        self.recargar(self.ana, self.papa)
        self.assertFalse(self.ana.activo)
        self.assertFalse(self.papa.is_active)
        self.assertEqual(self.client.post(url, {**datos, "activo": "on"}).status_code, 302)
        self.recargar(self.ana, self.papa)
        self.assertTrue(self.ana.activo)
        self.assertTrue(self.papa.is_active)

    def test_no_se_avisa_por_correo_a_cuentas_cerradas(self):
        self.assertEqual(correos_familia(self.ana), ["papa@x.co"])
        self.entrar("sec")
        self.ficha(self.ana, "egresado")
        self.assertEqual(correos_familia(self.ana), [])
