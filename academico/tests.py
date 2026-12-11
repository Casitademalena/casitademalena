from datetime import date
from decimal import Decimal

from django.conf import settings
from django.test import TestCase
from django.urls import reverse

from cuentas.models import AutorizacionDatos, Usuario

from .models import (
    InformePeriodo, AnioLectivo, Curso, Estudiante, ExportacionLog, HistorialNota, Materia, Matricula, Nota, Periodo, Vinculo,
)


class BaseTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.anio = AnioLectivo.objects.create(nombre="2026", activo=True)
        cls.curso = Curso.objects.create(anio=cls.anio, nombre="Quinto A")
        cls.mate = Materia.objects.create(nombre="Matemáticas")
        cls.p1 = Periodo.objects.create(anio=cls.anio, numero=1, nombre="Primero", publicado=True)
        cls.p2 = Periodo.objects.create(anio=cls.anio, numero=2, nombre="Segundo", publicado=False)

        cls.papa = Usuario.objects.create_user("papa", password="x", rol="ACUDIENTE", first_name="Papa")
        cls.otro = Usuario.objects.create_user("otro", password="x", rol="ACUDIENTE")
        cls.hijo = cls._estudiante("1", "Ana")
        cls.ajeno = cls._estudiante("2", "Luis")
        for e in (cls.hijo, cls.ajeno):
            m = Matricula.objects.create(estudiante=e, curso=cls.curso)
            Nota.objects.create(matricula=m, materia=cls.mate, periodo=cls.p1, valor=Decimal("90"))
            Nota.objects.create(matricula=m, materia=cls.mate, periodo=cls.p2, valor=Decimal("40"))
            # El boletín del periodo 1 ya fue aprobado por la rectoría (las familias lo ven); el 2 no.
            InformePeriodo.objects.create(matricula=m, periodo=cls.p1, estado="APROBADO")
        cls.vinculo = Vinculo.objects.create(acudiente=cls.papa, estudiante=cls.hijo, parentesco="PADRE")
        Vinculo.objects.create(acudiente=cls.otro, estudiante=cls.ajeno, parentesco="MADRE")
        for u in (cls.papa, cls.otro):
            AutorizacionDatos.objects.create(usuario=u, version=settings.VERSION_AUTORIZACION)

    @staticmethod
    def _estudiante(doc, nombre):
        return Estudiante.objects.create(documento=doc, nombres=nombre, apellidos="Prueba", fecha_nacimiento=date(2015, 1, 1))

    def entrar(self, usuario="papa"):
        self.client.login(username=usuario, password="x")


class AccesoAcudientesTest(BaseTest):
    def test_requiere_login(self):
        r = self.client.get(reverse("inicio"))
        self.assertEqual(r.status_code, 302)
        self.assertIn("/ingresar/", r["Location"])

    def test_ve_solo_sus_hijos(self):
        self.entrar()
        r = self.client.get(reverse("inicio"))
        self.assertContains(r, "Ana Prueba")
        self.assertNotContains(r, "Luis Prueba")

    def test_no_puede_ver_hijo_ajeno(self):
        self.entrar()
        self.assertEqual(self.client.get(reverse("estudiante", args=[self.ajeno.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("boletines", args=[self.ajeno.pk])).status_code, 404)

    def test_cuenta_sin_vinculos_ve_mensaje_de_espera(self):
        Usuario.objects.create_user("nuevo", password="x", rol="ACUDIENTE")
        AutorizacionDatos.objects.create(usuario=Usuario.objects.get(username="nuevo"), version=settings.VERSION_AUTORIZACION)
        self.entrar("nuevo")
        self.assertContains(self.client.get(reverse("inicio")), "aún no tiene estudiantes asignados")

    def test_vinculo_desactivado_bloquea_acceso(self):
        self.vinculo.activo = False
        self.vinculo.save()
        self.assertIsNotNone(self.vinculo.fecha_fin)
        self.entrar()
        self.assertEqual(self.client.get(reverse("boletines", args=[self.hijo.pk])).status_code, 404)

    def test_sin_permiso_de_notas(self):
        self.vinculo.puede_ver_notas = False
        self.vinculo.save()
        self.entrar()
        self.assertEqual(self.client.get(reverse("boletines", args=[self.hijo.pk])).status_code, 403)
        self.assertEqual(self.client.get(reverse("estudiante", args=[self.hijo.pk])).status_code, 200)


class NotasTest(BaseTest):
    def test_solo_periodos_publicados(self):
        self.entrar()
        r = self.client.get(reverse("boletines", args=[self.hijo.pk]))
        self.assertContains(r, "Primero")
        self.assertNotContains(r, "Segundo")
        self.assertContains(r, "90 <span class=\"letra\">(A)</span>")  # nota del periodo publicado
        # Intentar forzar el periodo no publicado no lo revela
        r = self.client.get(reverse("boletines", args=[self.hijo.pk]) + f"?periodo={self.p2.pk}")
        self.assertNotContains(r, ">40")

    def test_desempeno(self):
        from .models import desempeno
        # Escala del boletín del colegio
        self.assertEqual(desempeno("100"), "Excelente")
        self.assertEqual(desempeno("97"), "Excelente")
        self.assertEqual(desempeno("96.99"), "Sobresaliente")
        self.assertEqual(desempeno("90"), "Sobresaliente")
        self.assertEqual(desempeno("80"), "Bueno")
        self.assertEqual(desempeno("79.99"), "Aceptable")
        self.assertEqual(desempeno("65"), "Aceptable")
        self.assertEqual(desempeno("64.99"), "Deficiente")
        from .models import letra
        self.assertEqual([letra(v) for v in ("98", "94", "85", "70", "10")], ["A+", "A", "B", "C", "D"])

    def test_historial_registra_cambios(self):
        n = Nota.objects.get(matricula__estudiante=self.hijo, periodo=self.p1)
        self.assertEqual(n.historial.count(), 1)  # creación
        n.valor = Decimal("60")
        n._usuario = self.papa
        n.save()
        h = n.historial.first()
        self.assertEqual((h.valor_anterior, h.valor_nuevo, h.usuario), (Decimal("90"), Decimal("60"), self.papa))
        n.save()  # sin cambio de valor: no crea otra entrada
        self.assertEqual(n.historial.count(), 2)


class ConsentimientoTest(BaseTest):
    def test_debe_aceptar_antes_de_ver_datos(self):
        nuevo = Usuario.objects.create_user("sin_acuerdo", password="x", rol="ACUDIENTE")
        self.entrar("sin_acuerdo")
        self.assertRedirects(self.client.get(reverse("inicio")), reverse("consentimiento"))
        # Sin marcar la casilla no avanza
        self.client.post(reverse("consentimiento"), {})
        self.assertFalse(nuevo.ha_aceptado_datos())
        # Marcándola, queda la evidencia
        self.client.post(reverse("consentimiento"), {"acepto": "on"})
        self.assertTrue(nuevo.ha_aceptado_datos())
        self.assertEqual(self.client.get(reverse("inicio")).status_code, 200)

    def test_nueva_version_exige_reaceptar(self):
        with self.settings(VERSION_AUTORIZACION="2099-1"):
            self.entrar()
            self.assertRedirects(self.client.get(reverse("inicio")), reverse("consentimiento"))


class RolesTest(BaseTest):
    def test_acudiente_no_entra_al_panel(self):
        self.entrar()
        r = self.client.get("/admin/")
        self.assertEqual(r.status_code, 302)
        self.assertIn("/admin/login/", r["Location"])

    def test_administrativo_va_al_panel(self):
        Usuario.objects.create_user("sec", password="x", rol="ADMIN")
        self.entrar("sec")
        self.assertRedirects(self.client.get(reverse("inicio")), reverse("panel"), fetch_redirect_response=False)

    def test_vinculo_rechaza_usuarios_que_no_son_acudientes(self):
        from django.core.exceptions import ValidationError
        doc = Usuario.objects.create_user("prof", password="x", rol="DOCENTE")
        with self.assertRaises(ValidationError):
            Vinculo(acudiente=doc, estudiante=self.hijo, parentesco="PADRE").full_clean()


class DocenteAdminTest(BaseTest):
    def test_docente_solo_ve_sus_notas_en_admin(self):
        from django.core.management import call_command
        from .models import AsignacionDocente
        call_command("crear_grupos", verbosity=0)
        otra_materia = Materia.objects.create(nombre="Inglés")
        doc = Usuario.objects.create_user("prof", password="x", rol="DOCENTE")
        AsignacionDocente.objects.create(docente=doc, curso=self.curso, materia=self.mate)
        m = Matricula.objects.get(estudiante=self.hijo)
        Nota.objects.create(matricula=m, materia=otra_materia, periodo=self.p1, valor=Decimal("60"))
        self.client.force_login(doc)
        r = self.client.get("/admin/academico/nota/")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.context["cl"].result_count, 4)  # 2 estudiantes x 2 periodos, solo Matemáticas


class ExportarTest(BaseTest):
    def _post(self, **extra):
        datos = {"tipo": "listado", "alcance": f"p:{self.p1.pk}", "curso": ""}
        datos.update(extra)
        return self.client.post(reverse("exportar"), datos)

    def test_solo_administrativos(self):
        from django.core.management import call_command
        call_command("crear_grupos", verbosity=0)
        Usuario.objects.create_user("prof", password="x", rol="DOCENTE")
        self.entrar("prof")
        self.assertEqual(self.client.get(reverse("exportar")).status_code, 403)
        self.assertEqual(self._post().status_code, 403)
        self.client.logout()
        self.entrar("papa")  # acudiente: ni siquiera pasa al panel
        self.assertEqual(self.client.get(reverse("exportar")).status_code, 302)
        self.assertEqual(self._post().status_code, 302)
        self.assertEqual(ExportacionLog.objects.count(), 0)

    def _abrir(self, respuesta):
        from io import BytesIO
        from openpyxl import load_workbook
        return list(load_workbook(BytesIO(respuesta.content)).active.values)

    def test_listado_y_registro(self):
        Usuario.objects.create_user("sec", password="x", rol="ADMIN")
        self.entrar("sec")
        r = self._post()
        self.assertEqual(r.status_code, 200)
        self.assertIn("spreadsheetml", r["Content-Type"])
        filas = self._abrir(r)
        self.assertEqual(len(filas), 3)  # encabezado + 2 estudiantes
        ana = next(f for f in filas if f[2] == "Ana")
        self.assertEqual(ana[6], "Papa")  # acudiente principal
        log = ExportacionLog.objects.get()
        self.assertEqual((log.tipo, log.filas, log.usuario.username), ("listado", 2, "sec"))

    def test_notas_del_periodo(self):
        Usuario.objects.create_user("sec", password="x", rol="ADMIN")
        self.entrar("sec")
        filas = self._abrir(self._post(tipo="notas"))
        self.assertEqual(filas[0][-2:], ("Matemáticas", "Promedio"))
        self.assertEqual(filas[1][-2:], (90.0, 90.0))  # periodo 1 de cada niño

    def test_curso_de_otro_anio_se_rechaza(self):
        otro = AnioLectivo.objects.create(nombre="2025")
        c = Curso.objects.create(anio=otro, nombre="Cuarto A")
        Usuario.objects.create_user("sec", password="x", rol="ADMIN")
        self.entrar("sec")
        r = self._post(curso=c.pk)
        self.assertEqual(r.status_code, 200)  # vuelve al formulario con error
        self.assertEqual(ExportacionLog.objects.count(), 0)


# ======================================================================
#  Cambios nuevos: identidad, fotos, módulos del portal y panel del personal
# ======================================================================
from datetime import timedelta
from io import BytesIO

from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.utils import timezone
from PIL import Image

from .models import (
    Asistencia, AsignacionDocente, ConfiguracionColegio, FotoEstudiante, Grado, NotaParcial, Observacion,
    Prematricula, Tarea,
)


def png_bytes(color=(200, 30, 30), tam=(300, 200)):
    buf = BytesIO()
    Image.new("RGB", tam, color).save(buf, "PNG")
    return buf.getvalue()


class IdentidadTest(BaseTest):
    def test_nombre_por_defecto_en_el_login(self):
        self.assertContains(self.client.get(reverse("login")), "COLEGIO LA CASITA DE MALENA")

    def test_logo_publico_y_ausente(self):
        self.assertEqual(self.client.get(reverse("logo")).status_code, 404)
        cfg = ConfiguracionColegio.obtener()
        from .imagenes import procesar_logo
        cfg = ConfiguracionColegio.objects.get(pk=cfg.pk)
        cfg.logo_datos, cfg.logo_actualizado = procesar_logo(BytesIO(png_bytes())), timezone.now()
        cfg.save()
        r = self.client.get(reverse("logo"))  # sin iniciar sesión
        self.assertEqual((r.status_code, r["Content-Type"]), (200, "image/png"))
        self.assertContains(self.client.get(reverse("login")), "/logo/?v=")

    def test_iconos_para_favoritos_y_celular(self):
        self.assertEqual(self.client.get(reverse("icono", args=[180])).status_code, 404)  # aún sin logo
        self.assertNotContains(self.client.get(reverse("login")), "apple-touch-icon")
        from .imagenes import procesar_logo
        cfg = ConfiguracionColegio.objects.get(pk=ConfiguracionColegio.obtener().pk)
        cfg.logo_datos, cfg.logo_actualizado = procesar_logo(BytesIO(png_bytes(tam=(600, 200)))), timezone.now()
        cfg.save()
        for lado in (32, 180, 192, 512):  # sin iniciar sesión
            r = self.client.get(reverse("icono", args=[lado]))
            self.assertEqual((r.status_code, r["Content-Type"]), (200, "image/png"))
            self.assertEqual(Image.open(BytesIO(r.content)).size, (lado, lado))  # cuadrado, aunque el logo es alargado
        self.assertEqual(self.client.get(reverse("icono", args=[999])).status_code, 404)
        r = self.client.get("/favicon.ico")
        self.assertEqual((r.status_code, Image.open(BytesIO(r.content)).format), (200, "ICO"))
        manifiesto = self.client.get(reverse("manifiesto")).json()
        self.assertEqual([i["sizes"] for i in manifiesto["icons"]], ["192x192", "512x512"])
        pagina = self.client.get(reverse("login"))
        self.assertContains(pagina, 'rel="apple-touch-icon"')
        self.assertContains(pagina, "/logo/icono-32.png?v=")

    def test_admin_sube_logo_desde_el_panel(self):
        Usuario.objects.create_superuser("root", password="x")
        self.client.force_login(Usuario.objects.get(username="root"))
        url = reverse("admin:academico_configuracioncolegio_change", args=[ConfiguracionColegio.obtener().pk])
        r = self.client.post(url, {"nombre": "OTRO NOMBRE", "logo": SimpleUploadedFile("l.png", png_bytes(), "image/png")})
        self.assertEqual(r.status_code, 302)
        cfg = ConfiguracionColegio.obtener()
        self.assertEqual(cfg.nombre, "OTRO NOMBRE")
        self.assertTrue(cfg.tiene_logo)
        self.assertEqual(self.client.get(reverse("logo")).status_code, 200)

    def test_docente_no_edita_la_configuracion(self):
        call_command("crear_grupos", verbosity=0)
        doc = Usuario.objects.create_user("prof", password="x", rol="DOCENTE")
        self.client.force_login(doc)
        url = reverse("admin:academico_configuracioncolegio_change", args=[ConfiguracionColegio.obtener().pk])
        self.assertEqual(self.client.get(url).status_code, 403)


class FotoTest(BaseTest):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        from .imagenes import procesar_foto
        FotoEstudiante.objects.create(estudiante=cls.hijo, datos=procesar_foto(BytesIO(png_bytes())))
        cls.hijo.foto_actualizada = timezone.now()
        cls.hijo.save()

    def test_el_padre_ve_la_foto_de_su_hijo(self):
        self.entrar()
        r = self.client.get(reverse("foto", args=[self.hijo.pk]))
        self.assertEqual((r.status_code, r["Content-Type"]), (200, "image/jpeg"))
        self.assertIn("private", r["Cache-Control"])
        img = Image.open(BytesIO(r.content))
        self.assertEqual(img.size, (400, 400))  # normalizada

    def test_la_foto_aparece_en_el_circulo_de_perfil(self):
        self.entrar()
        self.assertContains(self.client.get(reverse("inicio")), f"/foto/{self.hijo.pk}/?v=")
        self.assertContains(self.client.get(reverse("estudiante", args=[self.hijo.pk])), 'class="avatar avatar-lg"')

    def test_foto_de_otro_nino_no_se_ve(self):
        self.entrar("otro")
        self.assertEqual(self.client.get(reverse("foto", args=[self.hijo.pk])).status_code, 404)

    def test_anonimo_no_ve_fotos(self):
        r = self.client.get(reverse("foto", args=[self.hijo.pk]))
        self.assertEqual(r.status_code, 302)

    def test_docente_solo_ve_fotos_de_sus_estudiantes(self):
        doc = Usuario.objects.create_user("prof", password="x", rol="DOCENTE")
        self.client.force_login(doc)
        self.assertEqual(self.client.get(reverse("foto", args=[self.hijo.pk])).status_code, 404)
        AsignacionDocente.objects.create(docente=doc, curso=self.curso, materia=self.mate)
        self.assertEqual(self.client.get(reverse("foto", args=[self.hijo.pk])).status_code, 200)

    def test_subir_foto_desde_el_admin_y_sin_foto_muestra_iniciales(self):
        Usuario.objects.create_superuser("root", password="x")
        self.client.force_login(Usuario.objects.get(username="root"))
        r = self.client.post(reverse("admin:academico_estudiante_change", args=[self.ajeno.pk]), {
            "tipo_documento": "TI", "documento": self.ajeno.documento, "nombres": "Luis", "apellidos": "Prueba",
            "fecha_nacimiento": "2015-01-01", "activo": "on", "foto": SimpleUploadedFile("f.png", png_bytes(), "image/png"),
        })
        self.assertEqual(r.status_code, 302)
        self.ajeno.refresh_from_db()
        self.assertTrue(self.ajeno.tiene_foto)
        self.client.logout()
        self.entrar()
        self.assertContains(self.client.get(reverse("datos", args=[self.hijo.pk])), "Ana")


class ModulosPadresTest(BaseTest):
    def test_hub_muestra_los_modulos_con_su_clase_de_color(self):
        self.entrar()
        r = self.client.get(reverse("estudiante", args=[self.hijo.pk]))
        for clave in ["boletines", "parciales", "tareas", "observador", "asistencia", "prematricula", "datos"]:
            self.assertContains(r, f"mod-{clave}")

    def test_hub_sin_permiso_de_notas_oculta_boletines_y_parciales(self):
        self.vinculo.puede_ver_notas = False
        self.vinculo.save()
        self.entrar()
        r = self.client.get(reverse("estudiante", args=[self.hijo.pk]))
        self.assertNotContains(r, "mod-boletines")
        self.assertNotContains(r, "mod-parciales")
        self.assertEqual(self.client.get(reverse("parciales", args=[self.hijo.pk])).status_code, 403)

    def test_resumen_del_ano_en_boletines(self):
        self.entrar()
        # El boletín trae columnas por periodo publicado + promedio del año (como el boletín impreso)
        r = self.client.get(reverse("boletines", args=[self.hijo.pk]))
        self.assertContains(r, "Promedio")
        self.assertContains(r, "PROMEDIO")
        self.assertNotContains(r, "Segundo")

    def test_parciales_propias_y_agrupadas(self):
        m = Matricula.objects.get(estudiante=self.hijo)
        o = Matricula.objects.get(estudiante=self.ajeno)
        NotaParcial.objects.create(matricula=m, materia=self.mate, periodo=self.p1, tipo="QUIZ", titulo="Quiz A", valor=Decimal("80"))
        NotaParcial.objects.create(matricula=m, materia=self.mate, periodo=self.p1, tipo="TALLER", titulo="Taller B", valor=Decimal("100"))
        NotaParcial.objects.create(matricula=o, materia=self.mate, periodo=self.p1, tipo="QUIZ", titulo="Quiz del otro", valor=Decimal("40"))
        self.entrar()
        r = self.client.get(reverse("parciales", args=[self.hijo.pk]))
        self.assertContains(r, "Quiz A")
        self.assertContains(r, "Taller B")
        self.assertContains(r, "Promedio 90")
        self.assertNotContains(r, "Quiz del otro")
        self.assertEqual(self.client.get(reverse("parciales", args=[self.ajeno.pk])).status_code, 404)

    def test_calendario_de_tareas_solo_del_curso_del_estudiante(self):
        hoy = timezone.localdate()
        otro_curso = Curso.objects.create(anio=self.anio, nombre="Sexto B")
        Tarea.objects.create(curso=self.curso, materia=self.mate, titulo="Tarea de mi curso", fecha_entrega=hoy)
        Tarea.objects.create(curso=otro_curso, materia=self.mate, titulo="Tarea de otro curso", fecha_entrega=hoy)
        self.entrar()
        r = self.client.get(reverse("tareas", args=[self.hijo.pk]))
        self.assertContains(r, "Tarea de mi curso")
        self.assertNotContains(r, "Tarea de otro curso")
        # navegar a otro mes y mes inválido no rompen la página
        self.assertEqual(self.client.get(reverse("tareas", args=[self.hijo.pk]) + "?mes=2026-01").status_code, 200)
        self.assertEqual(self.client.get(reverse("tareas", args=[self.hijo.pk]) + "?mes=basura").status_code, 200)

    def test_observador_visibilidad_y_enterado(self):
        visible = Observacion.objects.create(estudiante=self.hijo, descripcion="Visible para padres")
        Observacion.objects.create(estudiante=self.hijo, descripcion="Interna", visible_acudiente=False)
        ajena = Observacion.objects.create(estudiante=self.ajeno, descripcion="De otro niño")
        self.entrar()
        r = self.client.get(reverse("observador", args=[self.hijo.pk]))
        self.assertContains(r, "Visible para padres")
        self.assertNotContains(r, "Interna")
        self.assertNotContains(r, "De otro niño")
        # no puede marcar como enterada una observación ajena
        self.assertEqual(self.client.post(reverse("observacion_enterado", args=[self.hijo.pk, ajena.pk])).status_code, 404)
        self.client.post(reverse("observacion_enterado", args=[self.hijo.pk, visible.pk]))
        visible.refresh_from_db()
        self.assertEqual(visible.enterado_por, self.papa)
        self.assertIsNotNone(visible.enterado_en)
        self.assertEqual(self.client.get(reverse("observacion_enterado", args=[self.hijo.pk, visible.pk])).status_code, 405)

    def test_asistencia_resumen(self):
        m = Matricula.objects.get(estudiante=self.hijo)
        hoy = timezone.localdate()
        Asistencia.objects.create(matricula=m, fecha=hoy, estado="AUSENTE")
        Asistencia.objects.create(matricula=m, fecha=hoy - timedelta(days=1), estado="EXCUSA")
        Asistencia.objects.create(matricula=Matricula.objects.get(estudiante=self.ajeno), fecha=hoy, estado="AUSENTE")
        self.entrar()
        r = self.client.get(reverse("asistencia", args=[self.hijo.pk]))
        self.assertEqual(r.context["conteo"], {"ausente": 1, "excusa": 1, "retardo": 0})
        self.assertEqual(self.client.get(reverse("asistencia", args=[self.ajeno.pk])).status_code, 404)


class PrematriculaTest(BaseTest):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.g5 = Grado.objects.create(nombre="Quinto", orden=5)
        cls.g6 = Grado.objects.create(nombre="Sexto", orden=6)
        cls.curso.grado = cls.g5
        cls.curso.save()
        cls.sig = AnioLectivo.objects.create(nombre="2027", prematricula_abierta=True)
        cls.vinculo.es_principal = True
        cls.vinculo.save()

    def url(self, e=None):
        return reverse("prematricula", args=[(e or self.hijo).pk])

    def test_cerrada(self):
        self.sig.prematricula_abierta = False
        self.sig.save()
        self.entrar()
        self.assertContains(self.client.get(self.url()), "aún no está abierta")

    def test_sugiere_el_grado_siguiente(self):
        self.entrar()
        r = self.client.get(self.url())
        self.assertEqual(r.context["form"].initial["grado"], self.g6.pk)

    def test_enviar_modificar_y_cancelar(self):
        self.entrar()
        r = self.client.post(self.url(), {"decision": "CONTINUA", "grado": self.g6.pk, "comentarios": "ok"})
        self.assertRedirects(r, self.url())
        p = Prematricula.objects.get()
        self.assertEqual((p.anio, p.grado, p.estado, p.solicitada_por), (self.sig, self.g6, "SOLICITADA", self.papa))
        self.client.post(self.url(), {"decision": "NO_CONTINUA", "comentarios": "Nos mudamos"})
        p.refresh_from_db()
        self.assertEqual((p.decision, p.grado), ("NO_CONTINUA", None))
        self.assertEqual(Prematricula.objects.count(), 1)
        self.client.post(self.url(), {"accion": "cancelar"})
        self.assertEqual(Prematricula.objects.count(), 0)

    def test_si_continua_exige_grado(self):
        self.entrar()
        r = self.client.post(self.url(), {"decision": "CONTINUA"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(Prematricula.objects.count(), 0)

    def test_solo_el_acudiente_principal(self):
        self.vinculo.es_principal = False
        self.vinculo.save()
        self.entrar()
        r = self.client.post(self.url(), {"decision": "CONTINUA", "grado": self.g6.pk})
        self.assertContains(r, "acudiente principal")
        self.assertEqual(Prematricula.objects.count(), 0)

    def test_no_puede_prematricular_hijo_ajeno(self):
        self.entrar()
        self.assertEqual(self.client.post(self.url(self.ajeno), {"decision": "CONTINUA", "grado": self.g6.pk}).status_code, 404)

    def test_ya_revisada_no_se_modifica(self):
        Prematricula.objects.create(estudiante=self.hijo, anio=self.sig, decision="CONTINUA", grado=self.g6, estado="APROBADA", respuesta="Bienvenido")
        self.entrar()
        r = self.client.post(self.url(), {"decision": "NO_CONTINUA"})
        self.assertContains(r, "Bienvenido")
        self.assertEqual(Prematricula.objects.get().decision, "CONTINUA")

    def test_aprobar_con_curso_crea_matricula_pendiente(self):
        from django.contrib.admin.sites import site
        from .admin import PrematriculaAdmin
        nuevo = Curso.objects.create(anio=self.sig, nombre="Sexto A", grado=self.g6)
        p = Prematricula.objects.create(estudiante=self.hijo, anio=self.sig, decision="CONTINUA", grado=self.g6, curso_asignado=nuevo, estado="APROBADA")
        class R: user = Usuario.objects.create_superuser("root", password="x")
        PrematriculaAdmin(Prematricula, site)._aplicar(R, p)
        m = Matricula.objects.get(estudiante=self.hijo, curso=nuevo)
        self.assertEqual(m.estado, "PENDIENTE")


class PanelPersonalTest(BaseTest):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        call_command("crear_grupos", verbosity=0)
        cls.prof = Usuario.objects.create_user("prof", password="x", rol="DOCENTE")
        cls.asig = AsignacionDocente.objects.create(docente=cls.prof, curso=cls.curso, materia=cls.mate)
        cls.sec = Usuario.objects.create_user("sec", password="x", rol="ADMIN")
        cls.p3 = Periodo.objects.create(anio=cls.anio, numero=3, nombre="Tercero")

    def test_cada_rol_ve_su_panel(self):
        self.entrar("prof")
        r = self.client.get(reverse("panel"))
        self.assertContains(r, "Calificar un curso")
        self.assertContains(r, "Tomar asistencia")
        self.assertNotContains(r, "Exportar a Excel")
        self.assertNotContains(r, "Datos del colegio")
        self.client.logout()
        self.entrar("sec")
        r = self.client.get(reverse("panel"))
        for texto in ["Exportar a Excel", "Datos del colegio", "Familias y vínculos", "Prematrícula"]:
            self.assertContains(r, texto)
        self.client.logout()
        self.entrar("papa")  # un acudiente no entra al panel
        self.assertRedirects(self.client.get(reverse("panel")), reverse("inicio"), fetch_redirect_response=False)

    def test_calificar_curso_completo(self):
        self.entrar("prof")
        base = {"asignacion": self.asig.pk, "periodo": self.p3.pk}
        r = self.client.get(reverse("calificar"), base)
        self.assertContains(r, "Prueba Ana")
        datos = dict(base, tipo="QUIZ", titulo="Quiz 1", fecha=timezone.localdate().isoformat())
        m_ana = Matricula.objects.get(estudiante=self.hijo)
        datos[f"v_{m_ana.pk}"] = "92,5"  # acepta coma decimal
        r = self.client.post(reverse("calificar"), datos)
        self.assertEqual(r.status_code, 302)
        n = NotaParcial.objects.get(tipo="QUIZ")
        self.assertEqual((n.matricula, n.valor, n.materia, n.registrada_por), (m_ana, Decimal("92.5"), self.mate, self.prof))
        self.assertEqual(NotaParcial.objects.filter(tipo="QUIZ").count(), 1)  # los vacíos no se guardan

    def test_calificar_rechaza_valores_invalidos_sin_guardar_nada(self):
        self.entrar("prof")
        m_ana = Matricula.objects.get(estudiante=self.hijo)
        m_luis = Matricula.objects.get(estudiante=self.ajeno)
        datos = {"asignacion": self.asig.pk, "periodo": self.p3.pk, "tipo": "QUIZ", "fecha": timezone.localdate().isoformat(),
                 f"v_{m_ana.pk}": "80", f"v_{m_luis.pk}": "101"}
        r = self.client.post(reverse("calificar"), datos)
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "Debe estar entre 0 y 100")
        self.assertEqual(NotaParcial.objects.count(), 0)

    def test_docente_no_califica_cursos_ajenos_ni_periodos_cerrados(self):
        otro = Curso.objects.create(anio=self.anio, nombre="Sexto B")
        ajena = AsignacionDocente.objects.create(docente=Usuario.objects.create_user("otro_prof", password="x", rol="DOCENTE"), curso=otro, materia=self.mate)
        cerrado = Periodo.objects.create(anio=self.anio, numero=4, nombre="Cuarto", cerrado=True)
        self.entrar("prof")
        r = self.client.get(reverse("calificar"), {"asignacion": ajena.pk, "periodo": self.p3.pk})
        self.assertIsNone(r.context["asignacion"])
        r = self.client.get(reverse("calificar"), {"asignacion": self.asig.pk, "periodo": cerrado.pk})
        self.assertNotEqual(r.context["periodo"], cerrado)

    def test_tomar_asistencia(self):
        self.entrar("prof")
        m_ana = Matricula.objects.get(estudiante=self.hijo)
        m_luis = Matricula.objects.get(estudiante=self.ajeno)
        hoy = timezone.localdate().isoformat()
        r = self.client.post(reverse("tomar_asistencia"), {
            "curso": self.curso.pk, "fecha": hoy, f"e_{m_ana.pk}": "AUSENTE", f"n_{m_ana.pk}": "Enferma", f"e_{m_luis.pk}": "P",
        })
        self.assertEqual(r.status_code, 302)
        a = Asistencia.objects.get()
        self.assertEqual((a.matricula, a.estado, a.observacion, a.registrada_por), (m_ana, "AUSENTE", "Enferma", self.prof))
        # al corregirla como presente, la novedad desaparece
        self.client.post(reverse("tomar_asistencia"), {"curso": self.curso.pk, "fecha": hoy, f"e_{m_ana.pk}": "P"})
        self.assertEqual(Asistencia.objects.count(), 0)

    def test_asistencia_no_acepta_fechas_futuras_ni_cursos_ajenos(self):
        otro = Curso.objects.create(anio=self.anio, nombre="Sexto B")
        self.entrar("prof")
        futuro = (timezone.localdate() + timedelta(days=5)).isoformat()
        r = self.client.get(reverse("tomar_asistencia"), {"curso": self.curso.pk, "fecha": futuro})
        self.assertEqual(r.context["fecha"], timezone.localdate())
        r = self.client.get(reverse("tomar_asistencia"), {"curso": otro.pk})
        self.assertIsNone(r.context["curso"])

    def test_docente_en_admin_solo_ve_sus_observaciones_y_tareas(self):
        Observacion.objects.create(estudiante=self.hijo, descripcion="Mía", registrada_por=self.prof)
        Observacion.objects.create(estudiante=self.hijo, descripcion="De otro docente", registrada_por=self.sec)
        otra_materia = Materia.objects.create(nombre="Inglés")
        Tarea.objects.create(curso=self.curso, materia=self.mate, titulo="Mi tarea", fecha_entrega=timezone.localdate())
        Tarea.objects.create(curso=self.curso, materia=otra_materia, titulo="Tarea ajena", fecha_entrega=timezone.localdate())
        self.client.force_login(self.prof)
        r = self.client.get(reverse("admin:academico_observacion_changelist"))
        self.assertEqual(r.context["cl"].result_count, 1)
        r = self.client.get(reverse("admin:academico_tarea_changelist"))
        self.assertEqual(r.context["cl"].result_count, 1)

    def test_docente_no_puede_crear_tarea_de_materia_no_asignada(self):
        otra = Materia.objects.create(nombre="Inglés")
        self.client.force_login(self.prof)
        r = self.client.post(reverse("admin:academico_tarea_add"), {
            "curso": self.curso.pk, "materia": otra.pk, "titulo": "X", "fecha_entrega": "2026-12-20"})
        self.assertEqual(r.status_code, 200)  # vuelve al formulario con error
        self.assertEqual(Tarea.objects.count(), 0)
        r = self.client.post(reverse("admin:academico_tarea_add"), {
            "curso": self.curso.pk, "materia": self.mate.pk, "titulo": "Buena", "fecha_entrega": "2026-12-20"})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(Tarea.objects.get().creada_por, self.prof)


class ExportarAnioCompletoTest(BaseTest):
    def _abrir(self, r):
        from openpyxl import load_workbook
        return list(load_workbook(BytesIO(r.content)).active.values)

    def test_notas_del_anio_completo(self):
        Usuario.objects.create_user("sec", password="x", rol="ADMIN")
        self.entrar("sec")
        r = self.client.post(reverse("exportar"), {"tipo": "notas", "alcance": f"a:{self.anio.pk}", "curso": ""})
        filas = self._abrir(r)
        self.assertEqual(filas[0][4:], ("Matemáticas · P1", "Matemáticas · P2", "Matemáticas · Definitiva", "Promedio general"))
        ana = next(f for f in filas if f[2] == "Ana")
        self.assertEqual(ana[4:], (90.0, 40.0, 65.0, 65.0))  # (90 + 40) / 2
        log = ExportacionLog.objects.get()
        self.assertEqual((log.anio, log.periodo), (self.anio, None))
        self.assertIn("ano-completo", r["Content-Disposition"])

    def test_listado_del_anio_completo(self):
        Usuario.objects.create_user("sec", password="x", rol="ADMIN")
        self.entrar("sec")
        r = self.client.post(reverse("exportar"), {"tipo": "listado", "alcance": f"a:{self.anio.pk}", "curso": ""})
        self.assertEqual(len(self._abrir(r)), 3)
