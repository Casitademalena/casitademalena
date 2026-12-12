import datetime
import gzip
import io
import json
import tempfile
from pathlib import Path
from unittest import mock

from django.contrib.auth import get_user_model
from django.core import mail, serializers
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase
from openpyxl import load_workbook

from academico.models import Estudiante, FotoEstudiante
from cuentas import respaldo
from documentos.models import Documento

VARS = {"RESPALDO_DRIVE_URL": "https://script.google.com/macros/s/abc/exec", "RESPALDO_CLAVE": "clave-de-prueba"}


class _Respuesta(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class RespaldoTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.u = get_user_model().objects.create_user("secretaria", password="Clave-Secreta-123", documento="63000001",
                                                    email="s@colegio.co", rol="ADMIN")
        cls.e = Estudiante.objects.create(documento="1001", nombres="=Sofía", apellidos="Pérez",
                                          fecha_nacimiento=datetime.date(2021, 3, 1))
        FotoEstudiante.objects.create(estudiante=cls.e, datos=b"x" * 5000)
        Documento.objects.create(titulo="Circular", nombre_archivo="c.pdf", tipo="application/pdf", datos=b"%PDF-1.4",
                                 subido_por=cls.u)

    def test_excel_tiene_los_datos_sin_contrasenas(self):
        wb = load_workbook(io.BytesIO(respaldo.generar_excel()))
        self.assertIn("Usuarios", wb.sheetnames)
        self.assertIn("Estudiantes", wb.sheetnames)
        texto = "\n".join(str(c) for ws in wb for fila in ws.iter_rows(values_only=True) for c in fila if c is not None)
        self.assertIn("63000001", texto)
        self.assertIn("Pérez", texto)
        self.assertIn("'=Sofía", texto)  # sin inyección de fórmulas
        self.assertIn("(archivo de 5 KB)", texto)  # la foto se indica, no se mete en Excel
        self.assertIn("Administrativo", texto)  # opciones con su nombre legible
        self.assertNotIn(self.u.password, texto)
        self.assertNotIn("pbkdf2", texto)
        encabezados = [c.value for c in wb["Usuarios"][1]]
        self.assertNotIn("password", [str(e).lower() for e in encabezados])
        self.assertNotIn("Sesiones", wb.sheetnames)

    def test_hojas_de_estudiantes_y_pensiones_van_primero(self):
        from academico.models import (
            AnioLectivo, CalificacionEvidencia, Curso, EvidenciaAprendizaje, Grado, Materia, Matricula, Periodo, Vinculo,
        )
        from pagos.models import Pago

        padre = get_user_model().objects.create_user("padre", first_name="Juan", last_name="Pérez",
                                                     documento="91000001", rol="ACUDIENTE")
        Vinculo.objects.create(acudiente=padre, estudiante=self.e, parentesco="PADRE", es_principal=True)
        materia = Materia.objects.create(nombre="Dimensión Cognitiva")
        grado = Grado.objects.create(nombre="Jardín", orden=3)
        filas = []
        for anio_n, valores in (("2025", (("LOGRADO", "EN_PROCESO"), ("LOGRADO", "LOGRADO"))), ("2026", (("EN_PROCESO",), None))):
            anio = AnioLectivo.objects.create(nombre=anio_n)
            curso = Curso.objects.create(anio=anio, nombre=f"Jardín {anio_n}", grado=grado)
            evs = [EvidenciaAprendizaje.objects.create(curso=curso, materia=materia, texto=f"Evidencia {i}") for i in (1, 2)]
            m = Matricula.objects.create(estudiante=self.e, curso=curso)
            for numero, periodo_valores in enumerate(valores, start=1):
                p = Periodo.objects.create(anio=anio, numero=numero, nombre=f"P{numero}")
                for ev, valor in zip(evs, periodo_valores or ()):
                    CalificacionEvidencia.objects.create(matricula=m, evidencia=ev, periodo=p, valor=valor)
            filas.append(m)
        Pago.objects.create(matricula=filas[1], mes=2)

        wb = load_workbook(io.BytesIO(respaldo.generar_excel()))
        self.assertEqual(wb.sheetnames[:3], ["Estudiantes por año", "Evidencias por estudiante", "Pensiones"])
        self.assertNotIn("Pagos de pensión", wb.sheetnames)
        self.assertNotIn("Recordatorios de pago", wb.sheetnames)

        filas_est = list(wb["Estudiantes por año"].iter_rows(values_only=True))
        enc = filas_est[0]
        datos = [dict(zip(enc, f)) for f in filas_est[1:]]
        self.assertEqual([d["Año"] for d in datos], ["2026", "2025"])  # el mismo niño, una fila por año
        self.assertEqual(datos[1]["Dimensión Cognitiva · P1 (logradas)"], "1 de 2")
        self.assertEqual(datos[1]["Dimensión Cognitiva · P2 (logradas)"], "2 de 2")
        self.assertEqual(datos[0]["Dimensión Cognitiva · P1 (logradas)"], "0 de 2")
        self.assertIsNone(datos[0]["Dimensión Cognitiva · P2 (logradas)"])
        self.assertEqual(datos[0]["Acudiente principal"], "Juan Pérez")
        self.assertEqual(datos[0]["Grado"], "Jardín")

        # Detalle de cada evidencia: cuál está lograda y cuál en proceso
        filas_ev = list(wb["Evidencias por estudiante"].iter_rows(values_only=True))
        ev = [dict(zip(filas_ev[0], f)) for f in filas_ev[1:]]
        self.assertEqual(len(ev), 4)  # 2 evidencias x 2 años
        e2025 = [d for d in ev if d["Año"] == "2025"]
        self.assertEqual([(d["N.º"], d["Evidencia de aprendizaje"]) for d in e2025], [(1, "Evidencia 1"), (2, "Evidencia 2")])
        self.assertEqual(e2025[0]["Propósito"], "Dimensión Cognitiva")
        self.assertEqual((e2025[0]["Periodo 1"], e2025[1]["Periodo 1"]), ("Logrado", "En proceso"))
        self.assertEqual((e2025[0]["Periodo 2"], e2025[1]["Periodo 2"]), ("Logrado", "Logrado"))
        e2026 = [d for d in ev if d["Año"] == "2026"]
        self.assertEqual((e2026[0]["Periodo 1"], e2026[1]["Periodo 1"]), ("En proceso", None))
        self.assertIsNone(e2026[0]["Periodo 2"])

        filas_pen = list(wb["Pensiones"].iter_rows(values_only=True))
        pen = [dict(zip(filas_pen[0], f)) for f in filas_pen[1:]]
        self.assertEqual(pen[0]["Febrero"], "Pagado")
        self.assertEqual(pen[0]["Marzo"], "No pagado")
        self.assertIsNone(pen[0]["Enero"])  # enero no se cobra
        self.assertEqual((pen[0]["Meses pagados"], pen[0]["Meses sin pagar"]), (1, 9))

        # En las demás hojas, nombres en vez de números
        mat = list(wb["Matrículas"].iter_rows(values_only=True))
        self.assertIn("Pérez =Sofía", mat[1][1])
        self.assertIn("Jardín 2025 (2025)", [f[2] for f in mat[1:]])
        usuarios = list(wb["Usuarios"].iter_rows(values_only=True))
        self.assertNotIn("Grupos (ids)", usuarios[0])

    def test_archivo_completo_se_puede_restaurar_y_no_lleva_contrasenas(self):
        datos = respaldo.generar_completo()
        texto = gzip.decompress(datos).decode()
        self.assertNotIn("pbkdf2", texto)
        self.assertNotIn('"password"', texto)
        objetos = list(serializers.deserialize("jsonl", texto))
        modelos = {o.object._meta.label_lower for o in objetos}
        self.assertTrue({"cuentas.usuario", "academico.estudiante", "academico.fotoestudiante", "documentos.documento"} <= modelos)
        foto = next(o.object for o in objetos if o.object._meta.label_lower == "academico.fotoestudiante")
        self.assertEqual(bytes(foto.datos), b"x" * 5000)

    def test_restaurar_en_base_vacia(self):
        datos = respaldo.generar_completo()
        pk_doc = Documento.objects.get().pk
        Documento.objects.all().delete(); FotoEstudiante.objects.all().delete(); Estudiante.objects.all().delete()
        with tempfile.TemporaryDirectory() as d:
            ruta = Path(d) / "copia.jsonl.gz"
            ruta.write_bytes(datos)
            call_command("loaddata", str(ruta), verbosity=0)
        self.assertEqual(Documento.objects.get(pk=pk_doc).subido_por, self.u)
        self.assertEqual(bytes(Estudiante.objects.get(documento="1001").foto.datos), b"x" * 5000)

    def test_comando_sube_los_dos_archivos(self):
        enviados = []

        def abrir(pedido, timeout):
            enviados.append(json.loads(pedido.data))
            return _Respuesta(b'{"ok": true, "id": "x"}')

        with mock.patch.dict("os.environ", VARS), mock.patch("urllib.request.urlopen", abrir):
            call_command("respaldo_drive", stdout=io.StringIO())
        self.assertEqual(len(enviados), 2)
        self.assertTrue(enviados[0]["nombre"].endswith(".xlsx"))
        self.assertTrue(enviados[1]["nombre"].endswith("_completa.jsonl.gz"))
        self.assertTrue(all(e["clave"] == "clave-de-prueba" for e in enviados))

    def test_clave_rechazada_falla_y_avisa_por_correo(self):
        abrir = mock.Mock(return_value=_Respuesta(b'{"ok": false, "error": "clave incorrecta"}'))
        with mock.patch.dict("os.environ", {**VARS, "RESPALDO_AVISO_CORREO": "rectoria@colegio.co"}), \
                mock.patch("urllib.request.urlopen", abrir):
            with self.assertRaisesRegex(CommandError, "clave incorrecta"):
                call_command("respaldo_drive", stdout=io.StringIO())
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("clave incorrecta", mail.outbox[0].body)

    def test_respuesta_html_da_pista(self):
        abrir = mock.Mock(return_value=_Respuesta(b"<html>Inicia sesion</html>"))
        with mock.patch.dict("os.environ", VARS), mock.patch("urllib.request.urlopen", abrir):
            with self.assertRaisesRegex(CommandError, "Cualquier persona"):
                call_command("respaldo_drive", stdout=io.StringIO())

    def test_sin_configurar(self):
        with mock.patch.dict("os.environ", {"RESPALDO_DRIVE_URL": "", "RESPALDO_CLAVE": ""}):
            with self.assertRaisesRegex(CommandError, "RESPALDO_DRIVE_URL"):
                call_command("respaldo_drive", stdout=io.StringIO())

    def test_guardar_en_carpeta(self):
        with tempfile.TemporaryDirectory() as d:
            call_command("respaldo_drive", carpeta=d, stdout=io.StringIO())
            self.assertEqual(len(list(Path(d).iterdir())), 2)
