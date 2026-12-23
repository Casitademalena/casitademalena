"""Pruebas de la versión 2: boletín descriptivo, navegación por curso, mensajería, pagos, documentos y certificados."""
from datetime import date

from django.conf import settings
from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse

from certificados.models import Certificado
from cuentas.models import AutorizacionDatos, Usuario
from documentos.models import Documento
from mensajes.models import Hilo, MensajeHilo
from pagos import servicio as pagos
from pagos.models import ConfiguracionPension, Pago

from .models import (
    AnioLectivo, AsignacionDocente, CalificacionEvidencia, Curso, Estudiante, EvidenciaAprendizaje, EvidenciaGrado,
    Grado, InformePeriodo, Materia, Matricula, Periodo, Prematricula, Vinculo,
)


def sin_filas(total=0, iniciales=0):
    """Datos de control del formulario de evidencias dentro del admin (curso o propósito)."""
    return {"evidencias-TOTAL_FORMS": total, "evidencias-INITIAL_FORMS": iniciales,
            "evidencias-MIN_NUM_FORMS": 0, "evidencias-MAX_NUM_FORMS": 1000}


def filas_grado(grado=None, materia=None):
    """Filas de evidencias del grado (inline de Grados o de Propósitos) tal como las manda el formulario."""
    evs = EvidenciaGrado.objects.filter(**({"grado": grado} if grado else {"materia": materia})).order_by("pk")
    datos = sin_filas(len(evs), len(evs))
    for i, e in enumerate(evs):
        datos.update({f"evidencias-{i}-id": e.pk, f"evidencias-{i}-materia": e.materia_id, f"evidencias-{i}-grado": e.grado_id,
                      f"evidencias-{i}-texto": e.texto, f"evidencias-{i}-orden": e.orden})
    return datos if grado else de_proposito(datos)


def de_proposito(datos):
    """En el formulario de Propósitos la tabla de evidencias se llama «evidencias_grado»."""
    return {k.replace("evidencias-", "evidencias_grado-", 1) if k.startswith("evidencias-") else k: v for k, v in datos.items()}


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.anio = AnioLectivo.objects.create(nombre="2026", activo=True)
        cls.grado = Grado.objects.create(nombre="Transición", orden=4)
        cls.prof = Usuario.objects.create_user("prof", password="x", rol="DOCENTE", first_name="Ana", email="prof@x.co")
        cls.prof2 = Usuario.objects.create_user("prof2", password="x", rol="DOCENTE", first_name="Bea")
        cls.sec = Usuario.objects.create_user("sec", password="x", rol="ADMIN")
        cls.curso = Curso.objects.create(anio=cls.anio, nombre="Transición A", grado=cls.grado, director=cls.prof)
        cls.otro_curso = Curso.objects.create(anio=cls.anio, nombre="Jardín A")
        cls.cog = Materia.objects.create(nombre="Dimensión Cognitiva", orden=1)
        cls.ing = Materia.objects.create(nombre="Lengua Inglesa", orden=2)
        AsignacionDocente.objects.create(docente=cls.prof, curso=cls.curso, materia=cls.cog)
        AsignacionDocente.objects.create(docente=cls.prof2, curso=cls.curso, materia=cls.ing)
        cls.p1 = Periodo.objects.create(anio=cls.anio, numero=1, nombre="Primer periodo", publicado=True, cerrado=True)
        cls.p2 = Periodo.objects.create(anio=cls.anio, numero=2, nombre="Segundo periodo")
        cls.papa = Usuario.objects.create_user("papa", password="x", rol="ACUDIENTE", email="papa@x.co")
        cls.mama = Usuario.objects.create_user("mama", password="x", rol="ACUDIENTE", email="mama@x.co")
        cls.ana = Estudiante.objects.create(documento="1", nombres="Ana", apellidos="Uno", fecha_nacimiento=date(2020, 1, 1))
        cls.luis = Estudiante.objects.create(documento="2", nombres="Luis", apellidos="Dos", fecha_nacimiento=date(2020, 1, 1))
        cls.m_ana = Matricula.objects.create(estudiante=cls.ana, curso=cls.curso)
        cls.m_luis = Matricula.objects.create(estudiante=cls.luis, curso=cls.curso)
        Vinculo.objects.create(acudiente=cls.papa, estudiante=cls.ana, parentesco="PADRE", es_principal=True)
        Vinculo.objects.create(acudiente=cls.mama, estudiante=cls.luis, parentesco="MADRE", es_principal=True)
        for u in (cls.papa, cls.mama):
            AutorizacionDatos.objects.create(usuario=u, version=settings.VERSION_AUTORIZACION)
        cls.e1 = EvidenciaAprendizaje.objects.create(curso=cls.curso, materia=cls.cog, texto="Cuenta hasta 100", orden=1)
        cls.e2 = EvidenciaAprendizaje.objects.create(curso=cls.curso, materia=cls.cog, texto="Escribe números", orden=2)
        cls.e3 = EvidenciaAprendizaje.objects.create(curso=cls.curso, materia=cls.ing, texto="Says hello and goodbye", orden=1)
        # Los propósitos y evidencias son del grado; las del curso son su copia.
        cls.grado.propositos.add(cls.cog, cls.ing)
        for ev in (cls.e1, cls.e2, cls.e3):
            ev.origen = EvidenciaGrado.objects.create(grado=cls.grado, materia=ev.materia, texto=ev.texto, orden=ev.orden)
            ev.save()

    def entrar(self, u):
        self.client.login(username=u, password="x")


class BoletinDescriptivoTest(Base):
    def url(self, mat=None):
        return reverse("g_calificar_estudiante", args=[self.curso.pk, (mat or self.m_ana).pk]) + f"?periodo={self.p2.pk}"

    def test_docente_califica_las_evidencias_de_sus_propositos(self):
        self.entrar("prof")
        r = self.client.get(self.url())
        self.assertContains(r, "Cuenta hasta 100")
        self.assertNotContains(r, f'name="e_{self.e3.pk}"')  # la califica otra docente: no la puede calificar
        self.assertContains(r, "Falta calificar: Dimensión Cognitiva (2 evidencias), Lengua Inglesa (1 evidencia)")
        r = self.client.post(self.url(), {"periodo": self.p2.pk, f"e_{self.e1.pk}": "LOGRADO", f"e_{self.e2.pk}": "EN_PROCESO",
                                          f"e_{self.e3.pk}": "LOGRADO"})  # la de inglés no es suya: se ignora
        self.assertEqual(r.status_code, 302)
        valores = dict(CalificacionEvidencia.objects.filter(matricula=self.m_ana, periodo=self.p2).values_list("evidencia_id", "valor"))
        self.assertEqual(valores, {self.e1.pk: "LOGRADO", self.e2.pk: "EN_PROCESO"})
        # «Sin calificar» borra la calificación
        self.client.post(self.url(), {"periodo": self.p2.pk, f"e_{self.e1.pk}": "", f"e_{self.e2.pk}": "EN_PROCESO"})
        self.assertFalse(CalificacionEvidencia.objects.filter(evidencia=self.e1).exists())

    def test_valor_invalido_no_guarda_nada(self):
        self.entrar("prof")
        r = self.client.post(self.url(), {"periodo": self.p2.pk, f"e_{self.e1.pk}": "95", f"e_{self.e2.pk}": "LOGRADO"})
        self.assertContains(r, "Elige «Logrado» o «En proceso»")
        self.assertFalse(CalificacionEvidencia.objects.exists())

    def test_periodo_cerrado_bloquea_al_docente(self):
        self.entrar("prof")
        url = reverse("g_calificar_estudiante", args=[self.curso.pk, self.m_ana.pk]) + f"?periodo={self.p1.pk}"
        self.assertEqual(self.client.post(url, {"periodo": self.p1.pk}).status_code, 403)

    def test_docente_no_entra_a_curso_ajeno(self):
        self.entrar("prof")
        self.assertEqual(self.client.get(reverse("g_boletines_curso", args=[self.otro_curso.pk])).status_code, 404)

    def calificar_todo(self, mat=None):
        mat = mat or self.m_ana
        self.entrar("prof")
        self.client.post(self.url(mat), {"periodo": self.p2.pk, f"e_{self.e1.pk}": "LOGRADO", f"e_{self.e2.pk}": "LOGRADO",
                                         "observaciones": "Promovida al grado Primero."})
        self.entrar("prof2")
        self.client.post(self.url(mat), {"periodo": self.p2.pk, f"e_{self.e3.pk}": "EN_PROCESO"})

    def test_directora_ve_todo_el_boletin_antes_de_enviarlo(self):
        """La directora ve las evidencias de otros docentes (calificadas o no), pero solo califica las suyas."""
        self.entrar("prof")
        r = self.client.get(self.url())
        self.assertContains(r, "Says hello")  # evidencia de inglés: no es suya
        self.assertContains(r, "solo consulta")
        self.assertContains(r, "Sin calificar")
        self.entrar("prof2")
        self.client.post(self.url(), {"periodo": self.p2.pk, f"e_{self.e3.pk}": "EN_PROCESO"})
        self.entrar("prof")
        r = self.client.get(self.url())
        self.assertContains(r, '<span class="estado-evidencia EN_PROCESO">En proceso</span>', html=True)
        # En la lista del curso cuenta todas las evidencias, no solo las suyas
        r = self.client.get(reverse("g_boletines_curso", args=[self.curso.pk]) + f"?periodo={self.p2.pk}")
        self.assertContains(r, "1 de 3 evidencias")
        # Una docente que no dirige el curso no ve las evidencias de las demás
        self.entrar("prof2")
        r = self.client.get(self.url())
        self.assertNotContains(r, "Cuenta hasta 100")
        self.assertContains(r, "Says hello")

    def test_flujo_docente_firma_admin_aprueba_y_luego_lo_ve_la_familia(self):
        self.calificar_todo()
        inf = InformePeriodo.objects.get(matricula=self.m_ana, periodo=self.p2)
        self.assertEqual(inf.observaciones, "Promovida al grado Primero.")
        # Solo el director de grupo firma y envía (la de inglés no)
        self.entrar("prof2")
        self.assertEqual(self.client.post(self.url(), {"accion": "enviar", "periodo": self.p2.pk}).status_code, 403)
        self.entrar("prof")
        self.client.post(self.url(), {"accion": "enviar", "periodo": self.p2.pk})
        inf.refresh_from_db()
        self.assertEqual((inf.estado, inf.enviado_por), ("ENVIADO", self.prof))
        # Ya firmado: el docente no puede cambiar calificaciones ni el docente aprueba
        self.assertEqual(self.client.post(self.url(), {"periodo": self.p2.pk, f"e_{self.e1.pk}": "EN_PROCESO"}).status_code, 403)
        self.assertEqual(self.client.post(self.url(), {"accion": "aprobar", "periodo": self.p2.pk}).status_code, 403)
        # La familia aún no lo ve
        self.entrar("papa")
        self.assertNotContains(self.client.get(reverse("boletines", args=[self.ana.pk])), "Promovida")
        # La administración aprueba y firma
        self.entrar("sec")
        self.client.post(self.url(), {"accion": "aprobar", "periodo": self.p2.pk})
        inf.refresh_from_db()
        self.assertEqual((inf.estado, inf.aprobado_por), ("APROBADO", self.sec))
        self.assertTrue(any("papa@x.co" in m.bcc for m in mail.outbox))
        self.entrar("papa")
        r = self.client.get(reverse("boletines", args=[self.ana.pk]) + f"?periodo={self.p2.pk}")
        self.assertContains(r, "Promovida al grado Primero.")
        self.assertContains(r, "Propósito: Dimensión Cognitiva")
        self.assertContains(r, "Cuenta hasta 100")
        self.assertContains(r, "Resolución No. 1679 de 2026")
        self.assertNotContains(r, "Decreto 1411")
        self.assertNotContains(r, "Escala de valores")  # sin notas numéricas
        self.assertNotContains(r, "BORRADOR")
        self.client.logout()
        r = self.client.get(reverse("verificar_boletin", args=[inf.codigo]))
        self.assertContains(r, "auténtico")
        self.assertNotContains(r, "Ana Uno")  # solo iniciales

    def test_no_se_envia_incompleto(self):
        self.entrar("prof")
        self.client.post(self.url(), {"periodo": self.p2.pk, f"e_{self.e1.pk}": "LOGRADO"})
        self.client.post(self.url(), {"accion": "enviar", "periodo": self.p2.pk})
        self.assertEqual(InformePeriodo.objects.get(matricula=self.m_ana, periodo=self.p2).estado, "BORRADOR")

    def test_devolver_con_motivo_y_reenviar(self):
        self.calificar_todo()
        self.entrar("prof")
        self.client.post(self.url(), {"accion": "enviar", "periodo": self.p2.pk})
        self.entrar("sec")
        self.client.post(self.url(), {"accion": "devolver", "periodo": self.p2.pk, "motivo": "Revisar inglés"})
        inf = InformePeriodo.objects.get(matricula=self.m_ana, periodo=self.p2)
        self.assertEqual((inf.estado, inf.nota_devolucion), ("DEVUELTO", "Revisar inglés"))
        self.entrar("prof")
        self.assertContains(self.client.get(reverse("panel")), "1 devuelto")
        self.assertEqual(self.client.post(self.url(), {"periodo": self.p2.pk, f"e_{self.e1.pk}": "EN_PROCESO", f"e_{self.e2.pk}": "LOGRADO"}).status_code, 302)

    def test_aprobar_y_enviar_en_bloque(self):
        self.calificar_todo(self.m_ana)
        self.calificar_todo(self.m_luis)
        url = reverse("g_boletines_curso", args=[self.curso.pk])
        self.entrar("prof")
        self.client.post(url, {"accion": "enviar_todos", "periodo": self.p2.pk})
        self.assertEqual(InformePeriodo.objects.filter(periodo=self.p2, estado="ENVIADO").count(), 2)
        self.assertEqual(self.client.post(url, {"accion": "aprobar_todos", "periodo": self.p2.pk}).status_code, 403)
        self.entrar("sec")
        self.client.post(url, {"accion": "aprobar_todos", "periodo": self.p2.pk})
        self.assertEqual(InformePeriodo.objects.filter(periodo=self.p2, estado="APROBADO").count(), 2)

    def test_firma_en_imagen_sale_en_el_boletin(self):
        from io import BytesIO
        from PIL import Image
        buf = BytesIO()
        Image.new("RGB", (300, 100), "white").save(buf, "PNG")
        img = Image.open(BytesIO(buf.getvalue())).copy()
        for x in range(50, 250):
            img.putpixel((x, 50), (0, 0, 0))
        buf = BytesIO(); img.save(buf, "PNG")
        self.entrar("prof")
        self.client.post(reverse("g_mi_firma"), {"cargo": "Directora", "imagen": SimpleUploadedFile("f.png", buf.getvalue(), content_type="image/png")})
        self.prof.refresh_from_db()
        self.assertTrue(self.prof.tiene_firma)
        self.assertEqual(self.prof.cargo, "Directora")
        firma = Image.open(BytesIO(bytes(self.prof.firma)))
        self.assertEqual(firma.mode, "RGBA")
        self.assertLess(firma.size[1], 10)  # recortada a la línea; el fondo blanco se quitó
        self.calificar_todo()
        self.entrar("prof")
        self.client.post(self.url(), {"accion": "enviar", "periodo": self.p2.pk})
        r = self.client.get(reverse("g_imprimir_boletines", args=[self.curso.pk]) + f"?periodo={self.p2.pk}&matricula={self.m_ana.pk}")
        self.assertContains(r, "data:image/png;base64,")
        self.assertContains(r, "BORRADOR")  # aún no aprobado

    def test_propositos_y_evidencias_llevan_al_grado(self):
        url = reverse("g_evidencias", args=[self.curso.pk])
        self.entrar("prof")
        self.assertEqual(self.client.get(url).status_code, 403)
        self.entrar("sec")
        self.assertRedirects(self.client.get(url), reverse("admin:academico_grado_change", args=[self.grado.pk]),
                             fetch_redirect_response=False)

    def test_evidencia_calificada_no_se_borra(self):
        self.calificar_todo()
        self.client.force_login(Usuario.objects.create_superuser("root", password="x"))
        datos = {"nombre": self.grado.nombre, "orden": self.grado.orden, "propositos": [self.cog.pk, self.ing.pk],
                 **filas_grado(self.grado)}
        indice = next(k for k, v in datos.items() if k.endswith("-id") and v == self.e1.origen_id).split("-")[1]
        datos[f"evidencias-{indice}-DELETE"] = "on"
        r = self.client.post(reverse("admin:academico_grado_change", args=[self.grado.pk]), datos)
        self.assertEqual(r.status_code, 200)
        self.assertTrue(EvidenciaAprendizaje.objects.filter(pk=self.e1.pk).exists())
        self.assertTrue(EvidenciaGrado.objects.filter(pk=self.e1.origen_id).exists())

    def test_mismas_evidencias_en_todos_los_periodos(self):
        self.entrar("prof")
        for p in (self.p2, Periodo.objects.create(anio=self.anio, numero=3, nombre="Tercer periodo")):
            r = self.client.get(reverse("g_calificar_estudiante", args=[self.curso.pk, self.m_ana.pk]) + f"?periodo={p.pk}")
            self.assertContains(r, "Cuenta hasta 100")

    def test_curso_nuevo_del_grado_hereda_propositos_y_evidencias(self):
        self.entrar("sec")
        self.client.post(reverse("g_curso_nuevo") + f"?anio={self.anio.pk}", {
            "nombre": "Transición B", "grado": self.grado.pk, "jornada": "MANANA", "sede": "Principal", "director": self.prof2.pk})
        b = Curso.objects.get(nombre="Transición B")
        self.assertEqual(sorted(EvidenciaAprendizaje.objects.filter(curso=b).values_list("texto", flat=True)),
                         ["Cuenta hasta 100", "Escribe números", "Says hello and goodbye"])
        self.assertEqual(set(AsignacionDocente.objects.filter(curso=b).values_list("materia_id", "docente_id")),
                         {(self.cog.pk, self.prof2.pk), (self.ing.pk, self.prof2.pk)})

    def test_imprimir_curso(self):
        self.entrar("sec")
        r = self.client.get(reverse("g_imprimir_boletines", args=[self.curso.pk]) + f"?periodo={self.p2.pk}")
        self.assertContains(r, "Boletín descriptivo", count=2)


class CursosModuloTest(Base):
    """Módulo «Cursos» del panel: por año, crear el curso y agregar o quitar niños. Sin propósitos: son del grado."""

    def test_solo_administracion(self):
        self.entrar("prof")
        self.assertEqual(self.client.get(reverse("g_cursos")).status_code, 403)
        self.assertEqual(self.client.get(reverse("g_curso", args=[self.curso.pk])).status_code, 403)

    def test_panel_ya_no_muestra_cursos_y_periodos_ni_copiar(self):
        self.entrar("sec")
        r = self.client.get(reverse("panel"))
        self.assertNotContains(r, "Cursos y periodos")
        self.assertContains(r, reverse("g_cursos"))
        self.assertNotContains(self.client.get(reverse("g_boletines")), "a otro año")
        self.assertContains(self.client.get(reverse("g_cursos")), "Nuevo curso en 2026")

    def test_sede_por_defecto_es_principal(self):
        self.entrar("sec")
        r = self.client.get(reverse("g_curso_nuevo") + f"?anio={self.anio.pk}")
        self.assertContains(r, 'value="Principal"')
        self.assertNotContains(r, "Sede A")
        self.assertEqual(Curso._meta.get_field("sede").default, "Principal")

    def test_crear_curso_y_agregar_niños(self):
        self.entrar("sec")
        r = self.client.post(reverse("g_curso_nuevo") + f"?anio={self.anio.pk}", {
            "nombre": "Párvulos A", "grado": self.grado.pk, "jornada": "MANANA", "sede": "Principal", "director": self.prof2.pk})
        c = Curso.objects.get(nombre="Párvulos A")
        self.assertRedirects(r, reverse("g_curso", args=[c.pk]))
        self.assertEqual(c.anio, self.anio)
        self.assertNotContains(self.client.get(reverse("g_curso", args=[c.pk])), "ropósito")
        nuevo = Estudiante.objects.create(documento="9", nombres="Leo", apellidos="Nuevo", fecha_nacimiento=date(2022, 1, 1))
        r = self.client.get(reverse("g_curso", args=[c.pk]))
        self.assertContains(r, "Leo")
        self.assertNotContains(r, 'name="estudiantes" value="%d"' % self.ana.pk)  # Ana ya tiene curso este año
        self.client.post(reverse("g_curso", args=[c.pk]), {"accion": "agregar", "estudiantes": [nuevo.pk, self.ana.pk]})
        self.assertEqual(list(Matricula.objects.filter(curso=c).values_list("estudiante_id", flat=True)), [nuevo.pk])
        m = Matricula.objects.get(curso=c)
        self.client.post(reverse("g_curso", args=[c.pk]), {"accion": "quitar", "matricula": m.pk})
        self.assertFalse(Matricula.objects.filter(pk=m.pk).exists())  # sin historial: se quita del todo

    def test_quitar_niño_con_calificaciones_lo_deja_retirado(self):
        CalificacionEvidencia.objects.create(matricula=self.m_ana, evidencia=self.e1, periodo=self.p2, valor="LOGRADO")
        self.entrar("sec")
        self.client.post(reverse("g_curso", args=[self.curso.pk]), {"accion": "quitar", "matricula": self.m_ana.pk})
        self.m_ana.refresh_from_db()
        self.assertEqual(self.m_ana.estado, "RETIRADA")
        self.assertTrue(CalificacionEvidencia.objects.filter(matricula=self.m_ana).exists())

    def test_nombre_repetido_en_el_mismo_año(self):
        self.entrar("sec")
        r = self.client.post(reverse("g_curso_nuevo") + f"?anio={self.anio.pk}", {
            "nombre": "transición a", "jornada": "MANANA", "sede": "Principal"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(Curso.objects.filter(anio=self.anio).count(), 2)

    def test_cambiar_de_grado_cambia_sus_propositos(self):
        jardin = Grado.objects.create(nombre="Jardín", orden=3)
        jardin.propositos.add(self.cog)
        EvidenciaGrado.objects.create(grado=jardin, materia=self.cog, texto="Cuenta hasta 20", orden=1)
        self.entrar("sec")
        self.client.post(reverse("g_curso", args=[self.curso.pk]), {
            "nombre": "Transición A", "grado": jardin.pk, "jornada": "MANANA", "sede": "Principal", "director": self.prof.pk})
        self.assertEqual(list(EvidenciaAprendizaje.objects.filter(curso=self.curso).values_list("texto", flat=True)), ["Cuenta hasta 20"])
        self.assertFalse(AsignacionDocente.objects.filter(curso=self.curso, materia=self.ing).exists())


class AutorizadosTest(Base):
    def test_docente_ve_autorizados_y_emergencia_de_su_curso(self):
        from cuentas.models import PersonaAutorizada
        self.papa.emergencia_nombre, self.papa.emergencia_telefono = "Tía Rosa", "3001112233"
        self.papa.save()
        PersonaAutorizada.objects.create(acudiente=self.papa, nombre="Abuela Marta", parentesco="Abuela", telefono="3110000000")
        self.entrar("prof")
        self.assertContains(self.client.get(reverse("g_autorizados")), "Transición A")
        r = self.client.get(reverse("g_autorizados_curso", args=[self.curso.pk]))
        self.assertContains(r, "Abuela Marta")
        self.assertContains(r, "Tía Rosa")
        self.assertEqual(self.client.get(reverse("g_autorizados_curso", args=[self.otro_curso.pk])).status_code, 404)

    def test_acudiente_no_entra(self):
        self.entrar("papa")
        self.assertEqual(self.client.get(reverse("g_autorizados")).status_code, 302)

    def test_crear_acudiente_con_direccion_y_autorizados(self):
        from cuentas.models import PersonaAutorizada
        self.client.force_login(Usuario.objects.create_superuser("root", password="x"))
        r = self.client.post(reverse("admin:cuentas_usuario_add"), {
            "username": "nueva", "password1": "Clave-larga-123", "password2": "Clave-larga-123", "usepassword": "true",
            "first_name": "Nueva", "last_name": "Mamá", "rol": "ACUDIENTE", "tipo_documento": "CC", "documento": "52000001",
            "direccion": "Cra 1 # 2-3", "emergencia_nombre": "Tío Juan", "emergencia_telefono": "300",
            "autorizados-TOTAL_FORMS": 1, "autorizados-INITIAL_FORMS": 0, "autorizados-MIN_NUM_FORMS": 0,
            "autorizados-MAX_NUM_FORMS": 1000, "autorizados-0-nombre": "Vecina Ana", "autorizados-0-parentesco": "Vecina"})
        self.assertEqual(r.status_code, 302, getattr(r, "context", None) and r.context["adminform"].form.errors)
        u = Usuario.objects.get(username="nueva")
        self.assertEqual((u.direccion, u.emergencia_nombre), ("Cra 1 # 2-3", "Tío Juan"))
        self.assertEqual(PersonaAutorizada.objects.get(acudiente=u).nombre, "Vecina Ana")


class BoletinFotoYNormaTest(Base):
    def test_foto_y_secretaria_en_un_renglon(self):
        from .models import FotoEstudiante
        FotoEstudiante.objects.create(estudiante=self.ana, datos=b"\xff\xd8\xff")
        InformePeriodo.objects.create(matricula=self.m_ana, periodo=self.p1, estado="APROBADO", aprobado_por=self.sec)
        self.entrar("papa")
        r = self.client.get(reverse("boletines", args=[self.ana.pk]) + f"?periodo={self.p1.pk}")
        self.assertContains(r, 'class="bol-foto" src="data:image/jpeg;base64,')
        self.assertContains(r, '<span class="sin-corte">Secretaría de Educación de Floridablanca</span>')


class PrematriculaTransicionTest(Base):
    def test_transicion_es_el_ultimo_grado(self):
        Grado.objects.create(nombre="Jardín", orden=3)
        AnioLectivo.objects.create(nombre="2027", prematricula_abierta=True)
        self.entrar("papa")
        r = self.client.get(reverse("estudiante", args=[self.ana.pk]))
        self.assertNotContains(r, "mod-prematricula")
        r = self.client.get(reverse("prematricula", args=[self.ana.pk]))
        self.assertContains(r, "el último grado del colegio")
        self.client.post(reverse("prematricula", args=[self.ana.pk]), {"decision": "CONTINUA", "grado": self.grado.pk})
        self.assertFalse(Prematricula.objects.exists())

    def test_jardin_si_tiene_prematricula(self):
        jardin = Grado.objects.create(nombre="Jardín", orden=3)
        Curso.objects.filter(pk=self.curso.pk).update(grado=jardin)
        AnioLectivo.objects.create(nombre="2027", prematricula_abierta=True)
        self.entrar("papa")
        self.assertContains(self.client.get(reverse("estudiante", args=[self.ana.pk])), "mod-prematricula")
        self.client.post(reverse("prematricula", args=[self.ana.pk]), {"decision": "CONTINUA", "grado": self.grado.pk})
        self.assertEqual(Prematricula.objects.get().grado, self.grado)


class AniosTest(Base):
    def test_anio_nuevo_trae_4_periodos(self):
        self.client.force_login(Usuario.objects.create_superuser("root", password="x"))
        self.client.post(reverse("admin:academico_aniolectivo_add"), {"nombre": "2030"})
        self.assertEqual(list(Periodo.objects.filter(anio__nombre="2030").values_list("numero", flat=True)), [1, 2, 3, 4])


class DocentesTest(Base):
    def test_asignar_varias_dimensiones_y_direccion(self):
        self.entrar("sec")
        url = reverse("g_docente", args=[self.prof2.pk])
        self.client.post(url, {"anio": self.anio.pk, "asig": [f"{self.curso.pk}-{self.cog.pk}", f"{self.otro_curso.pk}-{self.ing.pk}"],
                               "director": [self.otro_curso.pk]})
        self.assertEqual(AsignacionDocente.objects.get(curso=self.curso, materia=self.cog).docente, self.prof2)  # reasignada
        self.assertFalse(AsignacionDocente.objects.filter(curso=self.curso, materia=self.ing).exists())  # desmarcada
        self.otro_curso.refresh_from_db()
        self.assertEqual(self.otro_curso.director, self.prof2)

    def test_solo_administrativos(self):
        self.entrar("prof")
        self.assertEqual(self.client.get(reverse("g_docentes")).status_code, 403)


class MensajesTest(Base):
    def test_envio_a_curso_crea_conversaciones_privadas(self):
        self.entrar("prof")
        r = self.client.post(reverse("mensajes_nuevo"), {"curso": self.curso.pk, "alcance": "todo", "asunto": "Salida", "cuerpo": "Hola familias"})
        self.assertEqual(Hilo.objects.count(), 2)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(sorted(mail.outbox[0].bcc), ["mama@x.co", "papa@x.co"])  # copia oculta
        self.assertEqual(mail.outbox[0].to, [settings.DEFAULT_FROM_EMAIL])  # «Para» el colegio (Resend exige destinatario)
        self.assertNotIn("Hola familias", mail.outbox[0].body)  # el correo no lleva el contenido
        h_ana = Hilo.objects.get(estudiante=self.ana)
        # El papá responde: solo él y la docente lo ven
        self.entrar("papa")
        self.client.post(reverse("mensajes_hilo", args=[h_ana.pk]), {"cuerpo": "Gracias profe"})
        self.assertEqual(MensajeHilo.objects.filter(autor=self.papa).count(), 1)
        self.entrar("mama")
        self.assertEqual(self.client.get(reverse("mensajes_hilo", args=[h_ana.pk])).status_code, 404)
        self.assertNotContains(self.client.get(reverse("mensajes")), "Gracias profe")
        self.entrar("prof2")
        self.assertEqual(self.client.get(reverse("mensajes_hilo", args=[h_ana.pk])).status_code, 404)
        self.entrar("prof")
        self.assertContains(self.client.get(reverse("panel")), "1 sin leer")
        self.assertContains(self.client.get(reverse("mensajes_hilo", args=[h_ana.pk])), "Gracias profe")

    def test_envio_individual(self):
        self.entrar("prof")
        self.client.post(reverse("mensajes_nuevo"), {"curso": self.curso.pk, "alcance": "algunos", "estudiantes": [self.m_luis.pk],
                                                     "asunto": "Cita", "cuerpo": "Te espero"})
        self.assertEqual(list(Hilo.objects.values_list("estudiante", flat=True)), [self.luis.pk])

    def test_docente_no_escribe_a_curso_ajeno(self):
        self.entrar("prof")
        self.assertEqual(self.client.get(reverse("mensajes_nuevo") + f"?curso={self.otro_curso.pk}").status_code, 404)
        self.assertEqual(self.client.get(reverse("mensajes_nuevo") + "?curso=todos").status_code, 404)


class PagosTest(Base):
    def test_solo_meses_actual_y_anteriores_cuentan(self):
        ConfiguracionPension.objects.create(anio=self.anio, mes_inicio=2, mes_fin=11)
        Pago.objects.create(matricula=self.m_ana, mes=2)
        self.assertEqual(pagos.pendientes(self.m_ana, hoy=date(2026, 4, 10)), [3, 4])  # mayo en adelante no cuenta
        self.assertEqual(pagos.pendientes(self.m_ana, hoy=date(2026, 1, 15)), [])
        self.assertEqual(pagos.pendientes(self.m_ana, hoy=date(2025, 12, 1)), [])
        self.assertEqual(len(pagos.pendientes(self.m_ana, hoy=date(2027, 3, 1))), 9)  # año terminado: todo lo no pagado
        self.m_ana.exento_pension = True
        self.assertEqual(pagos.pendientes(self.m_ana, hoy=date(2026, 6, 1)), [])

    def test_marcar_con_un_clic(self):
        self.entrar("sec")
        url = reverse("pagos_marcar", args=[self.curso.pk])
        r = self.client.post(url, {"celda": f"{self.m_ana.pk}-3"}, HTTP_X_REQUESTED_WITH="fetch")
        self.assertEqual(r.json()["estado"], "pagado")
        self.assertTrue(Pago.objects.filter(matricula=self.m_ana, mes=3).exists())
        self.client.post(url, {"celda": f"{self.m_ana.pk}-3"})
        self.assertFalse(Pago.objects.filter(matricula=self.m_ana, mes=3).exists())

    def test_docentes_y_padres_no_gestionan_pagos(self):
        self.entrar("prof")
        self.assertEqual(self.client.get(reverse("pagos")).status_code, 403)
        self.entrar("papa")
        self.assertNotEqual(self.client.post(reverse("pagos_marcar", args=[self.curso.pk]), {"celda": f"{self.m_ana.pk}-3"}).status_code, 200)
        self.assertFalse(Pago.objects.exists())

    def test_aviso_y_recordatorio(self):
        hoy = date.today()
        anio = AnioLectivo.objects.create(nombre=str(hoy.year + 10))  # aún no empieza
        self.assertEqual(pagos.meses_exigibles(anio), [])
        self.anio.nombre = str(hoy.year)
        self.anio.save()
        if hoy.month >= 2:
            self.entrar("papa")
            self.assertContains(self.client.get(reverse("inicio")), "Recordatorio de pago de pensión")
            self.entrar("sec")
            self.client.post(reverse("pagos_recordar", args=[self.curso.pk]))
            self.assertTrue(any("papa@x.co" in m.to for m in mail.outbox))


class DocumentosTest(Base):
    def subir(self, **extra):
        datos = {"accion": "subir", "titulo": "Manual", "categoria": "MANUAL", "publico": "TODOS", "publicado": "on",
                 "archivo": SimpleUploadedFile("manual.pdf", b"%PDF-1.4 prueba", content_type="application/pdf")}
        datos.update(extra)
        return self.client.post(reverse("documentos"), datos)

    def test_admin_sube_y_familias_ven(self):
        self.entrar("sec")
        self.subir()
        doc = Documento.objects.get()
        self.entrar("papa")
        self.assertContains(self.client.get(reverse("documentos")), "Manual")
        r = self.client.get(reverse("documento", args=[doc.pk]))
        self.assertEqual(r.content, b"%PDF-1.4 prueba")
        self.assertEqual(r["X-Content-Type-Options"], "nosniff")

    def test_rechaza_formatos_peligrosos(self):
        self.entrar("sec")
        self.subir(archivo=SimpleUploadedFile("virus.html", b"<script>", content_type="text/html"))
        self.assertFalse(Documento.objects.exists())

    def test_publico_y_curso(self):
        self.entrar("sec")
        self.subir(titulo="Solo docentes", publico="DOCENTES")
        self.subir(titulo="Solo Jardín", curso=self.otro_curso.pk)
        d1, d2 = Documento.objects.get(titulo="Solo docentes"), Documento.objects.get(titulo="Solo Jardín")
        self.entrar("papa")
        self.assertEqual(self.client.get(reverse("documento", args=[d1.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("documento", args=[d2.pk])).status_code, 404)
        self.entrar("prof")
        self.assertEqual(self.client.get(reverse("documento", args=[d1.pk])).status_code, 200)
        self.assertEqual(self.client.post(reverse("documento_cambiar", args=[d1.pk]), {"accion": "borrar"}).status_code, 404)


class CertificadosTest(Base):
    def previa(self, **datos):
        return self.client.post(reverse("certificado_emitir", args=[self.ana.pk]), {"tipo": "ACTIVO", **datos})

    def autorizar(self, **datos):
        """Pasa por la vista previa y pulsa «Autorizar», como en pantalla."""
        cert = self.previa(**datos).context["cert"]
        return self.previa(**datos, accion="autorizar", codigo=str(cert.codigo), texto_visto=cert.texto)

    def test_la_vista_previa_no_llega_a_la_familia(self):
        self.entrar("sec")
        r = self.previa()
        self.assertContains(r, "VISTA PREVIA")
        self.assertContains(r, "ACTIVO(A)")
        self.assertFalse(Certificado.objects.exists())
        self.entrar("papa")
        self.assertContains(self.client.get(reverse("certificados_estudiante", args=[self.ana.pk])), "No hay certificados emitidos")
        self.entrar("sec")
        self.autorizar()
        self.entrar("papa")
        self.assertContains(self.client.get(reverse("certificados_estudiante", args=[self.ana.pk])), "Certificado N° 1")

    def test_autorizar_dos_veces_no_duplica(self):
        self.entrar("sec")
        cert = self.previa().context["cert"]
        for _ in range(2):
            r = self.previa(accion="autorizar", codigo=str(cert.codigo), texto_visto=cert.texto)
            self.assertEqual(r.status_code, 302)
        self.assertEqual(Certificado.objects.count(), 1)

    def test_si_cambian_los_datos_se_revisa_de_nuevo(self):
        self.entrar("sec")
        cert = self.previa().context["cert"]
        self.ana.nombres = "Ana Lucía"
        self.ana.save()
        r = self.previa(accion="autorizar", codigo=str(cert.codigo), texto_visto=cert.texto)
        self.assertContains(r, "cambiaron")
        self.assertContains(r, "ANA LUCÍA")
        self.assertFalse(Certificado.objects.exists())

    def test_eliminar_solo_los_anulados(self):
        self.entrar("sec")
        self.autorizar()
        cert = Certificado.objects.get()
        url = reverse("certificado_eliminar", args=[cert.pk])
        self.client.post(url)
        self.assertTrue(Certificado.objects.exists())
        self.assertNotContains(self.client.get(reverse("certificados")), url)
        self.client.post(reverse("certificado_anular", args=[cert.pk]))
        self.assertContains(self.client.get(reverse("certificados")), url)
        self.entrar("prof")
        self.assertEqual(self.client.post(url).status_code, 403)
        self.entrar("sec")
        self.assertEqual(self.client.get(url).status_code, 405)
        self.client.post(url)
        self.assertFalse(Certificado.objects.exists())

    def test_corregir_conserva_lo_escrito(self):
        self.entrar("sec")
        r = self.previa(tipo="HISTORICO", matriculas=[self.m_ana.pk],
                        **{f"hasta_{self.m_ana.pk}": self.p1.pk}, accion="corregir")
        self.assertContains(r, f'<option value="{self.p1.pk}" selected>')
        self.assertFalse(Certificado.objects.exists())

    def test_certificado_activo(self):
        self.entrar("sec")
        self.assertNotContains(self.client.get(reverse("certificado_emitir", args=[self.ana.pk])), "irigido a")
        r = self.autorizar()
        cert = Certificado.objects.get()
        self.assertRedirects(r, reverse("certificado", args=[cert.pk]))
        self.assertNotContains(self.client.get(reverse("certificado", args=[cert.pk])), "A QUIEN INTERESE")
        self.assertIn(") de educación básica preescolar, jornada", cert.texto)
        self.assertIn("ACTIVO(A)", cert.texto)
        self.assertIn("TRANSICIÓN", cert.texto)
        self.assertEqual(cert.numero, 1)

    def test_certificado_historico_con_periodos(self):
        self.m_ana.estado = Matricula.Estado.RETIRADA
        self.m_ana.save()
        self.entrar("sec")
        self.autorizar(tipo="HISTORICO", matriculas=[self.m_ana.pk], **{f"hasta_{self.m_ana.pk}": self.p1.pk})
        cert = Certificado.objects.get()
        self.assertIn("cursó", cert.texto)
        self.assertIn("TRANSICIÓN de educación básica preescolar en el año", cert.texto)
        self.assertIn("primer periodo", cert.texto)
        self.assertIn("retirado(a)", cert.texto)

    def test_acceso_y_verificacion(self):
        self.entrar("sec")
        self.autorizar()
        cert = Certificado.objects.get()
        self.entrar("papa")
        self.assertEqual(self.client.get(reverse("certificado", args=[cert.pk])).status_code, 200)
        self.entrar("mama")
        self.assertEqual(self.client.get(reverse("certificado", args=[cert.pk])).status_code, 404)
        self.entrar("prof")
        self.assertEqual(self.client.get(reverse("certificados")).status_code, 403)
        self.client.logout()
        self.assertContains(self.client.get(reverse("verificar_certificado", args=[cert.codigo])), "auténtico")
        cert.anulado = True
        cert.save()
        self.assertContains(self.client.get(reverse("verificar_certificado", args=[cert.codigo])), "anulado")


class CursoAdminSinPropositosTest(Base):
    def test_formulario_del_curso_no_tiene_propositos(self):
        self.client.force_login(Usuario.objects.create_superuser("root", password="x"))
        r = self.client.get(reverse("admin:academico_curso_change", args=[self.curso.pk]))
        for texto in ('name="propositos"', "Propósitos nuevos", "Docente que los califica", "Evidencias de aprendizaje del curso",
                      "evidencias-TOTAL_FORMS"):
            self.assertNotContains(r, texto)

    def test_curso_creado_en_el_admin_hereda_su_grado(self):
        self.client.force_login(Usuario.objects.create_superuser("root", password="x"))
        r = self.client.post(reverse("admin:academico_curso_add"), {
            "anio": self.anio.pk, "nombre": "Transición C", "grado": self.grado.pk, "jornada": "MANANA", "sede": "Principal",
            "director": self.prof.pk})
        self.assertEqual(r.status_code, 302)
        c = Curso.objects.get(nombre="Transición C")
        self.assertEqual(EvidenciaAprendizaje.objects.filter(curso=c).count(), 3)
        self.assertEqual(AsignacionDocente.objects.filter(curso=c).count(), 2)


class GradoPropositosTest(Base):
    """En Grados se ve y se edita qué propósitos y evidencias tiene cada grado; sus cursos los heredan."""

    def setUp(self):
        self.client.force_login(Usuario.objects.create_superuser("root", password="x"))
        self.b = Curso.objects.create(anio=self.anio, nombre="Transición B", grado=self.grado, director=self.prof2)

    def test_lista_de_grados_muestra_sus_propositos(self):
        r = self.client.get(reverse("admin:academico_grado_changelist"))
        self.assertContains(r, "Dimensión Cognitiva")
        self.assertContains(r, "Lengua Inglesa")

    def test_editar_evidencia_del_grado_llega_a_todos_sus_cursos(self):
        datos = {"nombre": self.grado.nombre, "orden": self.grado.orden, "propositos": [self.cog.pk, self.ing.pk],
                 **filas_grado(self.grado)}
        indice = next(k for k, v in datos.items() if k.endswith("-id") and v == self.e2.origen_id).split("-")[1]
        datos[f"evidencias-{indice}-texto"] = "Escribe números hasta 50"
        n = int(datos["evidencias-TOTAL_FORMS"])
        datos.update({"evidencias-TOTAL_FORMS": n + 1, f"evidencias-{n}-materia": self.ing.pk,
                      f"evidencias-{n}-texto": "Counts to ten", f"evidencias-{n}-orden": 2})
        r = self.client.post(reverse("admin:academico_grado_change", args=[self.grado.pk]), datos)
        self.assertEqual(r.status_code, 302, getattr(r, "context", None) and r.context["adminform"].form.errors)
        self.e2.refresh_from_db()
        self.assertEqual(self.e2.texto, "Escribe números hasta 50")
        for c in (self.curso, self.b):
            self.assertEqual(sorted(EvidenciaAprendizaje.objects.filter(curso=c).values_list("texto", flat=True)),
                             ["Counts to ten", "Cuenta hasta 100", "Escribe números hasta 50", "Says hello and goodbye"])
        self.assertEqual(AsignacionDocente.objects.get(curso=self.b, materia=self.cog).docente, self.prof2)

    def test_quitar_proposito_del_grado_lo_quita_de_sus_cursos_si_no_esta_calificado(self):
        CalificacionEvidencia.objects.create(matricula=self.m_ana, evidencia=self.e3, periodo=self.p2, valor="LOGRADO")
        datos = {"nombre": self.grado.nombre, "orden": self.grado.orden, "propositos": [self.cog.pk], **filas_grado(self.grado)}
        for k, v in list(datos.items()):
            if k.endswith("-materia") and v == self.ing.pk:
                datos[k.replace("-materia", "-DELETE")] = "on"
        r = self.client.post(reverse("admin:academico_grado_change", args=[self.grado.pk]), datos)
        # La evidencia de inglés ya está calificada en Transición A: no se deja borrar.
        self.assertEqual(r.status_code, 200)
        CalificacionEvidencia.objects.all().delete()
        r = self.client.post(reverse("admin:academico_grado_change", args=[self.grado.pk]), datos)
        self.assertEqual(r.status_code, 302)
        for c in (self.curso, self.b):
            self.assertFalse(EvidenciaAprendizaje.objects.filter(curso=c, materia=self.ing).exists())
            self.assertFalse(AsignacionDocente.objects.filter(curso=c, materia=self.ing).exists())

    def test_años_anteriores_no_cambian(self):
        viejo = AnioLectivo.objects.create(nombre="2025")
        c = Curso.objects.create(anio=viejo, nombre="Transición A", grado=self.grado, director=self.prof)
        ev = EvidenciaAprendizaje.objects.create(curso=c, materia=self.cog, texto="Texto de 2025", orden=1)
        datos = {"nombre": self.grado.nombre, "orden": self.grado.orden, "propositos": [self.cog.pk, self.ing.pk],
                 **filas_grado(self.grado)}
        self.client.post(reverse("admin:academico_grado_change", args=[self.grado.pk]), datos)
        self.assertEqual(list(EvidenciaAprendizaje.objects.filter(curso=c).values_list("pk", "texto")), [(ev.pk, "Texto de 2025")])


class PropositoConEvidenciasTest(Base):
    """El propósito se crea en «Propósitos» con sus evidencias y se asigna a grados."""

    def test_crear_proposito_por_grado(self):
        """El propósito va a todos los cursos del grado, con sus evidencias; los de otros grados no lo llevan."""
        b = Curso.objects.create(anio=self.anio, nombre="Transición B", grado=self.grado, director=self.prof2)
        self.client.force_login(Usuario.objects.create_superuser("root", password="x"))
        r = self.client.post(reverse("admin:academico_materia_add"), {
            "nombre": "Disfrutan aprender", "orden": 5, "activa": "on", "grados": [self.grado.pk],
            **de_proposito({**sin_filas(total=1), "evidencias-0-grado": self.grado.pk,
                            "evidencias-0-texto": "Explora con curiosidad", "evidencias-0-orden": 1})})
        self.assertEqual(r.status_code, 302, getattr(r, "context", None) and r.context["adminform"].form.errors)
        m = Materia.objects.get(nombre="Disfrutan aprender")
        self.assertEqual(list(self.grado.propositos.filter(pk=m.pk)), [m])
        for c, docente in ((self.curso, self.prof), (b, self.prof2)):  # sin docente elegido: el director(a) de grupo
            self.assertEqual(list(EvidenciaAprendizaje.objects.filter(curso=c, materia=m).values_list("texto", flat=True)),
                             ["Explora con curiosidad"])
            self.assertEqual(AsignacionDocente.objects.get(curso=c, materia=m).docente, docente)
        self.assertFalse(AsignacionDocente.objects.filter(curso=self.otro_curso, materia=m).exists())

    def test_formulario_del_proposito_muestra_sus_evidencias(self):
        self.client.force_login(Usuario.objects.create_superuser("root", password="x"))
        r = self.client.get(reverse("admin:academico_materia_change", args=[self.cog.pk]))
        self.assertContains(r, "Cuenta hasta 100")
        self.assertContains(r, "Grados donde se evalúa")
        self.assertNotContains(r, "Evidencias de aprendizaje nuevas")
        self.assertNotContains(r, "Agregar a los cursos")

    def test_evidencia_calificada_no_se_borra_desde_el_proposito(self):
        CalificacionEvidencia.objects.create(matricula=self.m_ana, evidencia=self.e1, periodo=self.p2, valor="LOGRADO")
        self.client.force_login(Usuario.objects.create_superuser("root", password="x"))
        datos = {"nombre": self.cog.nombre, "orden": 1, "activa": "on", "grados": [self.grado.pk], **filas_grado(materia=self.cog)}
        indice = next(k for k, v in datos.items() if k.endswith("-id") and v == self.e1.origen_id).split("-")[1]
        datos[f"evidencias_grado-{indice}-DELETE"] = "on"
        r = self.client.post(reverse("admin:academico_materia_change", args=[self.cog.pk]), datos)
        self.assertEqual(r.status_code, 200)
        self.assertTrue(EvidenciaAprendizaje.objects.filter(pk=self.e1.pk).exists())

    def test_docente_no_crea_propositos(self):
        from django.core.management import call_command
        call_command("crear_grupos", verbosity=0)
        self.entrar("prof")
        self.assertEqual(self.client.get(reverse("admin:academico_materia_add")).status_code, 403)


class ExportarEvidenciasTest(Base):
    def test_excel_con_una_columna_por_evidencia(self):
        from io import BytesIO
        from openpyxl import load_workbook
        CalificacionEvidencia.objects.create(matricula=self.m_ana, evidencia=self.e1, periodo=self.p2, valor="LOGRADO")
        CalificacionEvidencia.objects.create(matricula=self.m_ana, evidencia=self.e2, periodo=self.p2, valor="EN_PROCESO")
        self.entrar("sec")
        r = self.client.post(reverse("exportar"), {"tipo": "evidencias", "alcance": f"p:{self.p2.pk}", "curso": self.curso.pk})
        hoja = load_workbook(BytesIO(r.content)).active
        filas = list(hoja.values)
        self.assertIn("Dimensión Cognitiva · Cuenta hasta 100", filas[0])
        ana = next(f for f in filas if f[2] == "Ana")
        self.assertEqual(ana[4:], ("Logrado", "En proceso", None, 1, 1))
