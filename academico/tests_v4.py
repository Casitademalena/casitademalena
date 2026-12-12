"""Pruebas de la versión 4: seguridad (intentos de ataque), concurrencia, rendimiento y demo de 4 años."""
from datetime import date
from io import BytesIO

from django.contrib.auth.models import Group
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from PIL import Image

from certificados.models import Certificado
from cuentas.models import IntentoIngreso, Usuario
from documentos.models import Documento
from pagos.models import Pago

from . import flujo
from .models import (
    AnioLectivo, AsignacionDocente, CalificacionEvidencia, Curso, Estudiante, EvidenciaAprendizaje, InformePeriodo,
    Materia, Matricula, Periodo, Tarea,
)
from .tests_nuevos import Base
from cuentas.pruebas import humano


def png(ancho, alto, color=255):
    buf = BytesIO()
    Image.new("L", (ancho, alto), color).save(buf, "PNG")
    return SimpleUploadedFile("f.png", buf.getvalue(), content_type="image/png")


class AtaquesTest(Base):
    """Cada prueba es un ataque real que se intentó contra la versión 3."""

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        call_command("crear_grupos", verbosity=0)
        cls.admin = Usuario.objects.create_superuser("jefe", password="x")
        cls.logro_ajeno = EvidenciaAprendizaje.objects.create(curso=cls.otro_curso, materia=cls.cog, texto="Ajeno")

    def test_docente_no_entra_a_logros_ni_calificaciones_por_el_admin(self):
        self.entrar("prof")
        e = "/admin/academico/evidenciaaprendizaje/"
        for url in [e, f"{e}add/", f"{e}{self.logro_ajeno.pk}/change/", "/admin/academico/calificacionevidencia/",
                    "/admin/academico/informeperiodo/", "/admin/academico/materia/add/"]:
            self.assertIn(self.client.get(url).status_code, (403, 404), url)
        r = self.client.post(f"{e}{self.logro_ajeno.pk}/change/",
                             {"curso": self.otro_curso.pk, "materia": self.cog.pk, "texto": "HACKEADO", "orden": 1})
        self.assertEqual(r.status_code, 403)
        self.logro_ajeno.refresh_from_db()
        self.assertEqual(self.logro_ajeno.texto, "Ajeno")

    def test_grupo_docentes_sin_permisos_peligrosos(self):
        codigos = set(Group.objects.get(name="Docentes").permissions.values_list("codename", flat=True))
        self.assertFalse(codigos & {"add_materia", "change_materia", "add_evidenciaaprendizaje", "change_evidenciaaprendizaje", "add_calificacionevidencia"})

    def test_secretaria_no_se_vuelve_superusuaria_ni_toca_al_superusuario(self):
        self.sec.groups.add(Group.objects.get(name="Secretaría"))
        self.entrar("sec")
        self.assertEqual(self.client.get(f"/admin/cuentas/usuario/{self.admin.pk}/password/").status_code, 404)
        self.assertIn(self.client.get(f"/admin/cuentas/usuario/{self.admin.pk}/change/").status_code, (302, 404))  # «no existe»
        r = self.client.get(f"/admin/cuentas/usuario/{self.sec.pk}/change/")
        self.assertEqual(r.status_code, 200)
        self.assertNotContains(r, 'name="is_superuser"')
        self.assertNotContains(r, 'name="groups"')

    def test_superusuario_si_puede_dar_permisos(self):
        self.client.login(username="jefe", password="x")
        self.assertContains(self.client.get(f"/admin/cuentas/usuario/{self.sec.pk}/change/"), 'name="is_superuser"')

    def test_fuerza_bruta_bloquea_15_minutos(self):
        for i in range(5):
            r = self.client.post(reverse("login"), humano({"username": "papa", "password": f"mala{i}"}))
            self.assertEqual(r.status_code, 200)
        r = self.client.post(reverse("login"), humano({"username": "papa", "password": "x"}))  # ni con la clave correcta
        self.assertEqual(r.status_code, 429)
        self.assertContains(r, "Demasiados intentos", status_code=429)
        self.assertNotIn("_auth_user_id", self.client.session)
        IntentoIngreso.objects.all().delete()  # pasado el bloqueo (o si la secretaría lo borra) vuelve a entrar
        self.assertEqual(self.client.post(reverse("login"), humano({"username": "papa", "password": "x"})).status_code, 302)

    def test_ingreso_correcto_limpia_los_fallos(self):
        self.client.post(reverse("login"), humano({"username": "papa", "password": "mala"}))
        self.client.post(reverse("login"), humano({"username": "papa", "password": "x"}))
        self.assertFalse(IntentoIngreso.objects.filter(usuario="papa").exists())

    def test_login_del_admin_pasa_por_el_ingreso_protegido(self):
        r = self.client.get("/admin/login/?next=/admin/")
        self.assertEqual(r.status_code, 302)
        self.assertTrue(r["Location"].startswith(reverse("login")))

    def test_html_disfrazado_de_pdf_se_rechaza(self):
        self.entrar("sec")
        self.client.post(reverse("documentos"), {
            "accion": "subir", "titulo": "Falso", "categoria": "MANUAL", "publico": "TODOS", "publicado": "on",
            "archivo": SimpleUploadedFile("reglamento.pdf", b"<html><script>alert(1)</script>", content_type="application/pdf")})
        self.assertFalse(Documento.objects.exists())

    def test_bomba_de_pixeles_se_rechaza_rapido(self):
        self.entrar("prof")
        r = self.client.post(reverse("g_mi_firma"), {"cargo": "Directora", "imagen": png(9000, 9000)})
        self.assertContains(r, "demasiado grande")
        self.prof.refresh_from_db()
        self.assertFalse(self.prof.tiene_firma)

    def test_archivo_que_no_es_imagen(self):
        self.entrar("prof")
        r = self.client.post(reverse("g_mi_firma"), {"cargo": "x", "imagen": SimpleUploadedFile("f.png", b"no soy imagen", content_type="image/png")})
        self.assertEqual(r.status_code, 200)
        self.prof.refresh_from_db()
        self.assertFalse(self.prof.tiene_firma)

    def test_xss_en_mensajes_se_escapa(self):
        from mensajes.models import Hilo, MensajeHilo
        h = Hilo.objects.create(remitente=self.prof, estudiante=self.ana, asunto="Hola")
        MensajeHilo.objects.create(hilo=h, autor=self.papa, cuerpo="<script>alert('x')</script>")
        self.entrar("prof")
        r = self.client.get(reverse("mensajes_hilo", args=[h.pk]))
        self.assertNotContains(r, "<script>alert('x')</script>")
        self.assertContains(r, "&lt;script&gt;")

    def test_cabeceras_de_seguridad(self):
        r = self.client.get(reverse("login"))
        self.assertIn("frame-ancestors 'none'", r["Content-Security-Policy"])
        self.assertEqual(r["X-Frame-Options"], "DENY")
        self.assertIn("camera=()", r["Permissions-Policy"])

    def test_pago_de_otro_curso_no_se_puede_marcar(self):
        self.entrar("sec")
        r = self.client.post(reverse("pagos_marcar", args=[self.otro_curso.pk]), {"celda": f"{self.m_ana.pk}-3"},
                             HTTP_X_REQUESTED_WITH="fetch")
        self.assertEqual(r.status_code, 400)
        self.assertFalse(Pago.objects.exists())


class ConcurrenciaTest(Base):
    def calificar(self):
        for ev in (self.e1, self.e2, self.e3):
            CalificacionEvidencia.objects.create(matricula=self.m_ana, evidencia=ev, periodo=self.p2, valor="LOGRADO")

    def test_dos_aprobaciones_a_la_vez_solo_una_gana(self):
        self.calificar()
        inf = InformePeriodo.objects.create(matricula=self.m_ana, periodo=self.p2)
        self.assertTrue(flujo.enviar(inf, self.prof))
        copia_rectora = InformePeriodo.objects.get(pk=inf.pk)  # dos pestañas abiertas con el mismo boletín
        copia_secre = InformePeriodo.objects.get(pk=inf.pk)
        self.assertTrue(flujo.aprobar(copia_rectora, self.sec))
        copia_secre.estado = "ENVIADO"  # la segunda aún lo ve «por aprobar»
        self.assertFalse(flujo.aprobar(copia_secre, self.prof2))
        inf.refresh_from_db()
        self.assertEqual((inf.estado, inf.aprobado_por), ("APROBADO", self.sec))

    def test_docente_no_pisa_un_boletin_que_aprobaron_mientras_editaba(self):
        self.calificar()
        inf = InformePeriodo.objects.create(matricula=self.m_ana, periodo=self.p2)
        url = reverse("g_calificar_estudiante", args=[self.curso.pk, self.m_ana.pk]) + f"?periodo={self.p2.pk}"
        self.entrar("prof")
        self.client.get(url)  # abre la página…
        InformePeriodo.objects.filter(pk=inf.pk).update(estado="APROBADO")  # …y mientras tanto la rectora aprueba
        r = self.client.post(url, {"periodo": self.p2.pk, f"e_{self.e1.pk}": "EN_PROCESO", f"e_{self.e2.pk}": ""})
        self.assertEqual(r.status_code, 403)
        self.assertEqual(CalificacionEvidencia.objects.get(matricula=self.m_ana, evidencia=self.e1, periodo=self.p2).valor, "LOGRADO")

    def test_numero_de_certificado_no_se_repite(self):
        a = Certificado.objects.create(estudiante=self.ana, tipo="ACTIVO", texto="x")
        # Simula que otra persona tomó el número siguiente en el mismo instante
        b = Certificado(estudiante=self.luis, tipo="ACTIVO", texto="y")
        original = Certificado.objects.order_by

        def lento(*args):
            Certificado.objects.order_by = original
            Certificado.objects.create(estudiante=self.ana, tipo="ACTIVO", texto="z")  # se adelanta
            return original(*args)
        Certificado.objects.order_by = lento
        try:
            b.save()
        finally:
            Certificado.objects.order_by = original
        nums = sorted(Certificado.objects.values_list("numero", flat=True))
        self.assertEqual(nums, [a.numero, a.numero + 1, a.numero + 2])

    def test_doble_clic_en_pago_no_rompe(self):
        self.entrar("sec")
        url = reverse("pagos_marcar", args=[self.curso.pk])
        Pago.objects.create(matricula=self.m_ana, mes=3)
        r = self.client.post(url, {"celda": f"{self.m_ana.pk}-3"}, HTTP_X_REQUESTED_WITH="fetch")
        self.assertEqual(r.json()["estado"], "debe")
        r = self.client.post(url, {"celda": f"{self.m_ana.pk}-3"}, HTTP_X_REQUESTED_WITH="fetch")
        self.assertEqual(r.json()["estado"], "pagado")
        self.assertEqual(Pago.objects.filter(matricula=self.m_ana, mes=3).count(), 1)


class RendimientoTest(TestCase):
    """El número de consultas a la base de datos NO debe crecer con el número de niños."""

    @classmethod
    def setUpTestData(cls):
        call_command("cargar_demo", por_curso=4, verbosity=0, stdout=BytesIO_texto())
        cls.tr = Curso.objects.get(anio__activo=True, nombre="Transición A")
        cls.p3 = Periodo.objects.get(anio__activo=True, numero=3)

    def consultas(self, usuario, url):
        self.client.login(username=usuario, password="Demo-12345-xyz")
        with CaptureQueriesContext(connection) as q:
            r = self.client.get(url)
        self.assertEqual(r.status_code, 200, url)
        return len(q)

    def agregar_ninos(self, n):
        for i in range(n):
            e = Estudiante.objects.create(documento=f"9{i:04d}", nombres=f"Nuevo{i}", apellidos="Prueba", fecha_nacimiento=date(2020, 1, 1))
            m = Matricula.objects.create(estudiante=e, curso=self.tr)
            CalificacionEvidencia.objects.bulk_create([CalificacionEvidencia(matricula=m, evidencia=ev, periodo=self.p3, valor="LOGRADO")
                                                       for ev in EvidenciaAprendizaje.objects.filter(curso=self.tr)])

    def test_imprimir_boletines_del_curso(self):
        url = reverse("g_imprimir_boletines", args=[self.tr.pk]) + f"?periodo={self.p3.pk}"
        antes = self.consultas("rectora", url)
        self.agregar_ninos(10)
        despues = self.consultas("rectora", url)
        self.assertLessEqual(despues, antes + 1, "imprimir boletines hace consultas por cada niño")
        self.assertLess(despues, 25)

    def test_lista_del_curso_y_pagos(self):
        urls = [reverse("g_boletines_curso", args=[self.tr.pk]) + f"?periodo={self.p3.pk}", reverse("pagos"), reverse("g_boletines")]
        antes = [self.consultas("rectora", u) for u in urls]
        self.agregar_ninos(10)
        despues = [self.consultas("rectora", u) for u in urls]
        for u, a, d in zip(urls, antes, despues):
            self.assertLessEqual(d, a + 1, u)


class DemoCuatroAniosTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("cargar_demo", por_curso=3, verbosity=0, stdout=BytesIO_texto())

    def test_sofia_de_padre1_estuvo_los_4_anios(self):
        sofia = Estudiante.objects.get(documento="1001")
        cursos = list(Matricula.objects.filter(estudiante=sofia).order_by("curso__anio__nombre").values_list("curso__grado__nombre", flat=True))
        self.assertEqual(cursos, ["Párvulos", "Prejardín", "Jardín", "Transición"])
        self.assertTrue(sofia.vinculos.filter(acudiente__username="padre1").exists())
        # años anteriores: 4 periodos aprobados cada uno
        for m in Matricula.objects.filter(estudiante=sofia, curso__anio__activo=False):
            self.assertEqual(InformePeriodo.objects.filter(matricula=m, estado="APROBADO").count(), 4)

    def test_cuatro_anios_con_cuatro_periodos_y_varios_docentes(self):
        self.assertGreaterEqual(AnioLectivo.objects.filter(periodos__isnull=False).distinct().count(), 4)
        for a in AnioLectivo.objects.exclude(nombre=str(date.today().year + 1)):
            self.assertEqual(a.periodos.count(), 4)
        self.assertGreaterEqual(Usuario.objects.filter(rol="DOCENTE").count(), 6)
        self.assertEqual(Curso.objects.filter(anio__activo=True).count(), 4)

    def test_evidencias_copiadas_de_un_anio_al_siguiente(self):
        textos = [set(EvidenciaAprendizaje.objects.filter(curso__nombre="Jardín A", curso__anio__nombre=str(date.today().year + k)).values_list("texto", flat=True))
                  for k in (-3, 0)]
        self.assertTrue(textos[0])
        self.assertEqual(textos[0], textos[1])

    def test_se_puede_cargar_dos_veces(self):
        n = CalificacionEvidencia.objects.count()
        self.assertTrue(n)
        call_command("cargar_demo", por_curso=3, verbosity=0, stdout=BytesIO_texto())
        self.assertEqual(CalificacionEvidencia.objects.count(), n)


def BytesIO_texto():
    import io
    return io.StringIO()



class AniosAnterioresTest(TestCase):
    """v7: las familias consultan e imprimen los boletines aprobados de todos los años del niño."""

    @classmethod
    def setUpTestData(cls):
        from django.conf import settings
        from cuentas.models import AutorizacionDatos
        call_command("cargar_demo", por_curso=3, verbosity=0, stdout=BytesIO_texto())
        for un in ("padre1", "madre2"):
            AutorizacionDatos.objects.get_or_create(usuario=Usuario.objects.get(username=un), version=settings.VERSION_AUTORIZACION)
        cls.sofia = Estudiante.objects.get(documento="1001")

    def test_padre1_ve_los_4_anios_de_sofia_y_puede_imprimirlos(self):
        self.client.login(username="padre1", password="Demo-12345-xyz")
        r = self.client.get(reverse("boletines", args=[self.sofia.pk]))
        mats = list(Matricula.objects.filter(estudiante=self.sofia).order_by("curso__anio__nombre"))
        for m in mats:
            self.assertContains(r, f"?matricula={m.pk}")
        self.assertContains(r, "Transición A")  # por defecto, el año vigente
        parvulos = mats[0]
        r = self.client.get(reverse("boletines", args=[self.sofia.pk]) + f"?matricula={parvulos.pk}")
        self.assertContains(r, "Estás viendo un año anterior")
        self.assertContains(r, "Párvulos A")
        self.assertContains(r, "Cuarto periodo")
        p4 = Periodo.objects.get(anio=parvulos.curso.anio, numero=4)
        r = self.client.get(reverse("boletin_imprimir", args=[self.sofia.pk]) + f"?matricula={parvulos.pk}&periodo={p4.pk}")
        self.assertContains(r, "Es promovido(a) al grado Prejardín")
        self.assertContains(self.client.get(reverse("estudiante", args=[self.sofia.pk])), "4 años")

    def test_no_se_puede_ver_el_anio_de_otro_nino(self):
        self.client.login(username="madre2", password="Demo-12345-xyz")
        ajena = Matricula.objects.filter(estudiante=self.sofia).first()
        valentina = Estudiante.objects.get(documento="1003")
        r = self.client.get(reverse("boletines", args=[valentina.pk]) + f"?matricula={ajena.pk}")
        self.assertNotContains(r, "Gómez Díaz")
        self.assertEqual(self.client.get(reverse("boletines", args=[self.sofia.pk]) + f"?matricula={ajena.pk}").status_code, 404)


class MensajesLeidosTest(TestCase):
    """v7: al abrir una conversación deja de contar como «sin leer» (error reportado)."""

    @classmethod
    def setUpTestData(cls):
        from django.conf import settings
        from cuentas.models import AutorizacionDatos
        call_command("cargar_demo", por_curso=3, verbosity=0, stdout=BytesIO_texto())
        AutorizacionDatos.objects.get_or_create(usuario=Usuario.objects.get(username="padre1"), version=settings.VERSION_AUTORIZACION)

    def test_abrir_el_mensaje_lo_marca_como_leido(self):
        from mensajes import servicio
        from mensajes.models import Hilo, MensajeHilo
        papa = Usuario.objects.get(username="padre1")
        hilos = list(servicio.hilos_de(papa))
        self.assertTrue(hilos)
        # que los id de conversaciones y mensajes no coincidan (así se colaba el error)
        self.assertNotEqual({h.pk for h in hilos}, set(MensajeHilo.objects.filter(hilo__in=hilos).values_list("pk", flat=True)))
        self.assertEqual(servicio.no_leidos(papa), len(hilos))
        self.client.login(username="padre1", password="Demo-12345-xyz")
        self.assertContains(self.client.get(reverse("inicio")), f"{len(hilos)} sin leer")
        for h in hilos:
            self.client.get(reverse("mensajes_hilo", args=[h.pk]))
        self.assertEqual(servicio.no_leidos(papa), 0)
        self.assertNotContains(self.client.get(reverse("inicio")), "sin leer")
        # un mensaje nuevo de la docente vuelve a aparecer como pendiente, solo esa conversación
        h = hilos[0]
        MensajeHilo.objects.create(hilo=h, autor=h.remitente, cuerpo="Otro aviso")
        self.assertEqual(servicio.no_leidos(papa), 1)
        self.client.get(reverse("mensajes_hilo", args=[h.pk]))
        self.assertEqual(servicio.no_leidos(papa), 0)
        # y para la docente: la respuesta de la familia se marca leída al abrirla
        self.client.post(reverse("mensajes_hilo", args=[h.pk]), {"cuerpo": "Gracias"})
        self.assertEqual(servicio.no_leidos(h.remitente), Hilo.objects.filter(remitente=h.remitente).filter(
            pk__in=servicio.con_no_leidos(Hilo.objects.filter(remitente=h.remitente), h.remitente).filter(nuevo=True)).count())
        self.assertGreaterEqual(servicio.no_leidos(h.remitente), 1)
        self.client.force_login(h.remitente)
        self.client.get(reverse("mensajes_hilo", args=[h.pk]))
        self.assertNotIn(h.pk, set(servicio.con_no_leidos(Hilo.objects.filter(remitente=h.remitente), h.remitente)
                                   .filter(nuevo=True).values_list("pk", flat=True)))


class ReiniciarBoletinesTest(TestCase):
    """Borra todas las notas y boletines de prueba y deja calificaciones de demo por evidencias para los niños que están."""

    def test_borra_lo_anterior_y_carga_evidencias(self):
        import os
        from unittest import mock
        call_command("cargar_demo", por_curso=3, verbosity=0, stdout=BytesIO_texto())
        tr = Curso.objects.get(anio__activo=True, nombre="Transición A")
        p1 = Periodo.objects.get(anio__activo=True, numero=1)
        m = Matricula.objects.filter(curso=tr).first()
        # Restos de otro demo: un propósito viejo con su evidencia y una tarea.
        viejo = Materia.objects.create(nombre="Dimensión Cognitiva")
        AsignacionDocente.objects.create(curso=tr, materia=viejo, docente=tr.director)
        ev = EvidenciaAprendizaje.objects.create(curso=tr, materia=viejo, texto="Vieja")
        CalificacionEvidencia.objects.create(matricula=m, evidencia=ev, periodo=p1, valor="LOGRADO")
        tarea = Tarea.objects.create(curso=tr, materia=viejo, titulo="Contar", fecha_entrega=date(2026, 3, 1))
        ninos = Matricula.objects.count()
        with self.assertRaises(Exception):
            call_command("reiniciar_boletines", stdout=BytesIO_texto())  # sin --confirmar no borra
        self.assertTrue(EvidenciaAprendizaje.objects.filter(texto="Vieja").exists())
        with mock.patch.dict(os.environ, {"REINICIAR_BOLETINES": "1"}):
            call_command("preparar_servidor", stdout=BytesIO_texto())
        self.assertFalse(Materia.objects.filter(nombre="Dimensión Cognitiva").exists())
        self.assertFalse(EvidenciaAprendizaje.objects.filter(texto="Vieja").exists())
        self.assertEqual(Materia.objects.count(), 3)  # solo los 3 propósitos
        tarea.refresh_from_db()
        self.assertIn(tarea.materia, Materia.objects.all())
        self.assertEqual(Matricula.objects.count(), ninos)  # los niños siguen
        self.assertTrue(EvidenciaAprendizaje.objects.filter(curso=tr).exists())
        self.assertTrue(CalificacionEvidencia.objects.filter(matricula=m, periodo=p1).exists())
        self.assertEqual(InformePeriodo.objects.get(matricula=m, periodo=p1).estado, "APROBADO")
        # Un segundo arranque ya no borra lo que los docentes califiquen después
        n = CalificacionEvidencia.objects.count()
        CalificacionEvidencia.objects.filter(matricula=m, periodo=p1).update(valor="EN_PROCESO")
        with mock.patch.dict(os.environ, {"REINICIAR_BOLETINES": "1"}):
            call_command("preparar_servidor", stdout=BytesIO_texto())
        self.assertEqual(CalificacionEvidencia.objects.count(), n)
        self.assertFalse(CalificacionEvidencia.objects.filter(matricula=m, periodo=p1, valor="LOGRADO").exists())
