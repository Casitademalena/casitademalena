"""Búsquedas e ingreso sin distinguir tildes ni mayúsculas (la contraseña sí las distingue)."""
from datetime import date

from django.test import TestCase
from django.urls import reverse

from academico.models import Estudiante
from config.sin_tildes import sin_tildes

from .models import IntentoIngreso, Usuario
from .pruebas import humano


class SinTildesTest(TestCase):
    def test_limpia_tildes_y_mayusculas(self):
        self.assertEqual(sin_tildes("  Andrés PEÑA Güiza "), "  andres pena guiza ")

    def test_la_base_compara_sin_tildes(self):
        for n, (nombres, apellidos) in enumerate([("José Andrés", "Peña"), ("MARÍA", "ÁLVAREZ"), ("Luis", "Ruiz")]):
            Estudiante.objects.create(documento=f"10{n}", nombres=nombres, apellidos=apellidos,
                                      fecha_nacimiento=date(2015, 1, 1))
        def nombres(**filtro):
            return sorted(Estudiante.objects.filter(**filtro).values_list("nombres", flat=True))
        self.assertEqual(nombres(nombres__sin_tildes="andres"), ["José Andrés"])
        self.assertEqual(nombres(apellidos__sin_tildes="PENA"), ["José Andrés"])
        self.assertEqual(nombres(apellidos__sin_tildes="peña"), ["José Andrés"])
        self.assertEqual(nombres(nombres__sin_tildes="maria"), ["MARÍA"])
        self.assertEqual(nombres(apellidos__sin_tildes="alvarez"), ["MARÍA"])
        self.assertEqual(nombres(nombres__sin_tildes="%"), [])  # los comodines se buscan como texto


class IngresoSinTildesTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.profe = Usuario.objects.create_user("andrés.peña", password="Clave-Larga-123", rol="DOCENTE")
        cls.papa = Usuario.objects.create_user("padre1", password="Clave-Larga-123", rol="ACUDIENTE",
                                               documento="91.000.001")

    def ingresar(self, dato, clave="Clave-Larga-123"):
        return self.client.post(reverse("login"), humano({"username": dato, "password": clave}))

    def test_usuario_sin_tildes_ni_mayusculas(self):
        for dato in ("andrés.peña", "andres.pena", "ANDRES.PENA", " Andrés.Peña "):
            r = self.ingresar(dato)
            self.assertEqual(r.status_code, 302, dato)
            self.assertEqual(int(self.client.session["_auth_user_id"]), self.profe.pk)
            self.client.logout()
        for dato in ("PADRE1", "Padre1"):
            self.assertEqual(self.ingresar(dato).status_code, 302, dato)
            self.client.logout()

    def test_la_contrasena_si_distingue_mayusculas(self):
        r = self.ingresar("andres.pena", clave="clave-larga-123")
        self.assertEqual(r.status_code, 200)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_si_dos_cuentas_se_parecen_solo_entra_la_exacta(self):
        otro = Usuario.objects.create_user("Andres.Pena", password="Otra-Clave-456", rol="DOCENTE")
        self.assertEqual(self.ingresar("Andres.Pena", clave="Otra-Clave-456").status_code, 302)
        self.assertEqual(int(self.client.session["_auth_user_id"]), otro.pk)
        self.client.logout()
        self.assertEqual(self.ingresar("andrés.peña").status_code, 302)
        self.assertEqual(int(self.client.session["_auth_user_id"]), self.profe.pk)
        self.client.logout()
        self.assertEqual(self.ingresar("ANDRES.PENA", clave="Otra-Clave-456").status_code, 200)  # ambiguo: no entra

    def test_los_intentos_fallidos_cuentan_juntos_con_o_sin_tildes(self):
        for dato in ("andres.pena", "ANDRÉS.PEÑA", "Andres.Pena"):
            self.ingresar(dato, clave="mala")
        self.assertEqual(IntentoIngreso.objects.filter(usuario="andrés.peña").count(), 3)
        for dato in ("Fantasma", "fantasma"):  # cuentas que no existen también se agrupan
            self.ingresar(dato, clave="mala")
        self.assertEqual(IntentoIngreso.objects.filter(usuario="fantasma").count(), 2)


class BuscadoresSinTildesTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = Usuario.objects.create_superuser("rectora", password="Clave-Larga-123", rol="ADMIN")
        Estudiante.objects.create(documento="555", nombres="Sofía", apellidos="Muñoz Gómez",
                                  fecha_nacimiento=date(2015, 1, 1))

    def setUp(self):
        self.client.force_login(self.admin)

    def test_buscador_de_certificados(self):
        for q in ("sofia", "MUNOZ", "sofia gomez", "Sofía Muñoz"):
            r = self.client.get(reverse("certificados"), {"q": q})
            self.assertContains(r, "Muñoz Gómez", msg_prefix=q)
        r = self.client.get(reverse("certificados"), {"q": "sofia perez"})
        self.assertNotContains(r, "Muñoz Gómez")

    def test_buscador_del_admin(self):
        r = self.client.get(reverse("admin:academico_estudiante_changelist"), {"q": "munoz sofia"})
        self.assertContains(r, "Muñoz Gómez")
        r = self.client.get(reverse("admin:cuentas_usuario_changelist"), {"q": "RECTORA"})
        self.assertContains(r, "rectora")
