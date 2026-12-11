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
