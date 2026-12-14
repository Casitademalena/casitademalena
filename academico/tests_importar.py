"""Importar propósitos y evidencias desde Excel (Propósitos → «Importar desde Excel»)."""
from io import BytesIO

from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from openpyxl import Workbook, load_workbook

from .models import AsignacionDocente, EvidenciaAprendizaje, EvidenciaGrado, Materia
from .tests_nuevos import Base

URL = reverse("admin:academico_materia_importar")


def excel(filas, encabezado=("Grado", "Propósito", "Evidencia de aprendizaje")):
    wb = Workbook()
    ws = wb.active
    ws.title = "Propósitos y evidencias"
    ws.append(list(encabezado))
    for f in filas:
        ws.append(list(f))
    b = BytesIO()
    wb.save(b)
    return SimpleUploadedFile("propositos.xlsx", b.getvalue())


class ImportarPropositosTest(Base):
    def setUp(self):
        from django.core.management import call_command
        call_command("crear_grupos", verbosity=0)  # la secretaría entra con los permisos reales
        self.entrar("sec")

    def subir(self, filas, **kw):
        return self.client.post(URL, {"archivo": excel(filas, **kw)})

    def test_plantilla_y_boton(self):
        r = self.client.get(reverse("admin:academico_materia_changelist"))
        self.assertContains(r, URL)
        self.assertContains(r, reverse("admin:academico_materia_plantilla"))
        r = self.client.get(reverse("admin:academico_materia_plantilla"))
        ws = load_workbook(BytesIO(r.content)).active
        self.assertEqual([c.value for c in ws[1]], ["Grado", "Propósito", "Evidencia de aprendizaje"])

    def test_archivo_viejo_con_columna_de_docente_se_lee_igual(self):
        r = self.client.post(URL, {"archivo": excel([("Transición", "Nuevo", "Uno", "63000011")],
                                                    encabezado=("Grado", "Propósito", "Evidencia de aprendizaje", "Docente"))})
        self.assertContains(r, "1 evidencia nueva")
        self.assertNotContains(r, "63000011")

    def test_vista_previa_no_guarda_y_confirmar_si(self):
        filas = [("Transición", "Disfrutan aprender", "Explora con curiosidad"),
                 ("transición", "disfrutan aprender", "Hace preguntas"),
                 ("Transición", "Dimensión Cognitiva", "Cuenta hasta 100")]  # ya existe
        r = self.subir(filas)
        self.assertContains(r, "Vista previa")
        self.assertContains(r, "2 evidencias nuevas")
        self.assertContains(r, "Confirmar e importar")
        self.assertFalse(Materia.objects.filter(nombre="Disfrutan aprender").exists())
        r = self.client.post(URL, {"accion": "confirmar"})
        self.assertRedirects(r, reverse("admin:academico_grado_changelist"), fetch_redirect_response=False)
        m = Materia.objects.get(nombre="Disfrutan aprender")
        self.assertEqual(list(self.grado.propositos.filter(pk=m.pk)), [m])
        self.assertEqual(list(EvidenciaAprendizaje.objects.filter(curso=self.curso, materia=m).order_by("orden")
                              .values_list("texto", flat=True)), ["Explora con curiosidad", "Hace preguntas"])
        # Sin docente en el archivo: califica el director(a) de grupo; se cambia a mano en Panel → Docentes.
        self.assertEqual(AsignacionDocente.objects.get(curso=self.curso, materia=m).docente, self.prof)
        self.assertEqual(EvidenciaGrado.objects.filter(grado=self.grado, materia=self.cog).count(), 2)

        # Reimportar el mismo archivo no duplica nada.
        antes = (EvidenciaGrado.objects.count(), EvidenciaAprendizaje.objects.count(), Materia.objects.count())
        r = self.subir(filas)
        self.assertContains(r, "0 evidencias nuevas")
        self.assertNotContains(r, "Confirmar e importar")
        self.client.post(URL, {"accion": "confirmar"})
        self.assertEqual((EvidenciaGrado.objects.count(), EvidenciaAprendizaje.objects.count(), Materia.objects.count()), antes)

    def test_con_errores_no_se_puede_confirmar(self):
        r = self.subir([("Quinto", "Disfrutan aprender", "Explora"), ("Transición", "", "Algo"),
                        ("Transición", "Disfrutan aprender", "")])
        self.assertContains(r, "3 con errores")
        self.assertContains(r, "El grado «Quinto» no existe")
        self.assertContains(r, "Falta el propósito")
        self.assertContains(r, "Falta la evidencia de aprendizaje")
        self.assertNotContains(r, "Confirmar e importar")
        self.client.post(URL, {"accion": "confirmar"})
        self.assertFalse(Materia.objects.filter(nombre="Disfrutan aprender").exists())

    def test_archivo_sin_titulos_o_que_no_es_excel(self):
        self.assertContains(self.subir([("Transición", "X", "Y")], encabezado=("a", "b", "c")), "La primera fila debe tener")
        r = self.client.post(URL, {"archivo": SimpleUploadedFile("x.xlsx", b"no es excel")})
        self.assertContains(r, "No se pudo abrir el archivo")

    def test_filas_repetidas_en_el_archivo_se_cargan_una_vez(self):
        self.subir([("Transición", "Nuevo", "Uno"), ("Transición", "Nuevo", " uno ")])
        self.client.post(URL, {"accion": "confirmar"})
        self.assertEqual(EvidenciaGrado.objects.filter(materia__nombre="Nuevo").count(), 1)

    def test_docente_no_importa(self):
        self.entrar("prof")
        self.assertNotEqual(self.client.get(URL).status_code, 200)
        self.assertNotEqual(self.client.post(URL, {"archivo": excel([("Transición", "X", "Y")])}).status_code, 200)
        self.assertFalse(Materia.objects.filter(nombre="X").exists())
