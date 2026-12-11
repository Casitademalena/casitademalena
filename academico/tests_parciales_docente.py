"""Pruebas de «Ver notas parciales»: año → curso → niño, y cada docente ve solo las notas que registró."""
from datetime import date
from decimal import Decimal

from django.urls import reverse

from cuentas.models import Usuario

from .models import AnioLectivo, Curso, Estudiante, Matricula, NotaParcial, Periodo
from .tests_nuevos import Base


class VerParcialesTest(Base):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        n = lambda m, mat, per, valor, por, titulo: NotaParcial.objects.create(  # noqa: E731
            matricula=m, materia=mat, periodo=per, valor=Decimal(valor), registrada_por=por, titulo=titulo,
            fecha=date(2026, 3, 1))
        n(cls.m_ana, cls.cog, cls.p1, "90", cls.prof, "Taller de números")
        n(cls.m_ana, cls.cog, cls.p2, "70", cls.prof, "Quiz de conteo")
        n(cls.m_ana, cls.ing, cls.p2, "80", cls.prof2, "Colors song")

    def url_nino(self, m=None):
        return reverse("g_parciales_estudiante", args=[self.curso.pk, (m or self.m_ana).pk])

    def test_aparece_en_el_panel_docente(self):
        self.entrar("prof")
        self.assertContains(self.client.get(reverse("panel")), reverse("g_parciales"))

    def test_docente_ve_sus_cursos_y_el_conteo_de_sus_notas(self):
        self.entrar("prof")
        r = self.client.get(reverse("g_parciales"))
        self.assertContains(r, "Transición A")
        self.assertContains(r, "2 notas parciales")
        self.assertNotContains(r, "Jardín A")  # no es su curso

    def test_lista_de_ninos_del_curso(self):
        self.entrar("prof")
        r = self.client.get(reverse("g_parciales_curso", args=[self.curso.pk]))
        self.assertContains(r, "Uno Ana")
        self.assertContains(r, "Dos Luis")
        self.assertContains(r, "2 notas")
        self.assertContains(r, self.url_nino())

    def test_docente_solo_ve_las_notas_que_el_registro_agrupadas_por_dimension(self):
        self.entrar("prof")
        r = self.client.get(self.url_nino())
        self.assertContains(r, "Dimensión Cognitiva")
        self.assertContains(r, "Taller de números")
        self.assertContains(r, "Quiz de conteo")
        self.assertContains(r, "Promedio 80")
        self.assertNotContains(r, "Colors song")  # la puso otra docente
        self.assertNotContains(r, "Lengua Inglesa")
        self.entrar("prof2")
        r = self.client.get(self.url_nino())
        self.assertContains(r, "Colors song")
        self.assertNotContains(r, "Taller de números")

    def test_filtro_por_periodo(self):
        self.entrar("prof")
        r = self.client.get(self.url_nino() + f"?periodo={self.p2.pk}")
        self.assertContains(r, "Quiz de conteo")
        self.assertNotContains(r, "Taller de números")

    def test_administracion_ve_todas_con_su_autor(self):
        self.entrar("sec")
        r = self.client.get(self.url_nino())
        for texto in ("Taller de números", "Colors song", "Lengua Inglesa", "por Ana"):
            self.assertContains(r, texto)

    def test_docente_no_entra_a_cursos_ajenos(self):
        intruso = Usuario.objects.create_user("intruso", password="x", rol="DOCENTE", is_staff=True)
        self.client.force_login(intruso)
        self.assertEqual(self.client.get(reverse("g_parciales_curso", args=[self.curso.pk])).status_code, 404)
        self.assertEqual(self.client.get(self.url_nino()).status_code, 404)

    def test_matricula_de_otro_curso_por_la_url(self):
        otra = Matricula.objects.create(
            estudiante=Estudiante.objects.create(documento="9", nombres="Eva", apellidos="Tres", fecha_nacimiento=date(2020, 1, 1)),
            curso=self.otro_curso)
        self.entrar("prof")
        self.assertEqual(self.client.get(self.url_nino(otra)).status_code, 404)

    def test_acudiente_no_entra(self):
        self.entrar("papa")
        self.assertEqual(self.client.get(self.url_nino()).status_code, 302)

    def test_anios_anteriores_donde_dejo_notas_sin_asignacion(self):
        viejo = AnioLectivo.objects.create(nombre="2025")
        c = Curso.objects.create(anio=viejo, nombre="Jardín B")
        per = Periodo.objects.create(anio=viejo, numero=1, nombre="Primer periodo")
        m = Matricula.objects.create(estudiante=self.luis, curso=c, estado=Matricula.Estado.ACTIVA)
        NotaParcial.objects.create(matricula=m, materia=self.cog, periodo=per, valor=60, registrada_por=self.prof, titulo="Viejo")
        self.entrar("prof")
        self.assertContains(self.client.get(reverse("g_parciales") + f"?anio={viejo.pk}"), "Jardín B")
        self.assertContains(self.client.get(reverse("g_parciales_estudiante", args=[c.pk, m.pk])), "Viejo")
