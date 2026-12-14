"""
Deja la plataforma vacía para empezar a trabajar con datos reales: borra TODOS los datos de prueba (demo) y deja
solo el (los) superusuario(s) propio(s).

- Borra: estudiantes, fotos, acudientes, docentes, administrativos, años lectivos, periodos, cursos, matrículas,
  propósitos, evidencias, calificaciones, boletines, asistencia, observador, tareas, prematrículas, pagos y su
  configuración, mensajes, documentos, certificados, historial de exportaciones, intentos de ingreso, bloqueos de
  robots, el historial del admin y las sesiones abiertas (todos deben volver a ingresar).
- Conserva: los superusuarios (menos el «admin» de la demo), los «Datos del colegio» (nombre, NIT, DANE, resolución,
  rector(a), logo), los grados (Párvulos, Prejardín…) y los grupos de permisos.

Sin --confirmar solo muestra cuánto se borraría. Queda anotado en la configuración del colegio: no se repite aunque
la variable VACIAR_PLATAFORMA siga puesta y, desde ese momento, CARGAR_DEMO ya no vuelve a cargar la demo.
"""
from django.contrib.admin.models import LogEntry
from django.contrib.sessions.models import Session
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from academico import models as ac
from certificados.models import Certificado
from cuentas import models as cu
from documentos.models import Documento
from mensajes import models as me
from pagos import models as pa

# En orden: primero lo que depende de otras tablas.
A_BORRAR = [
    ("certificados", Certificado),
    ("lecturas de mensajes", me.Lectura), ("mensajes", me.MensajeHilo), ("conversaciones", me.Hilo),
    ("envíos de mensajes", me.Envio),
    ("documentos", Documento),
    ("recordatorios de pago", pa.RecordatorioPago), ("historial de pagos", pa.RegistroPago), ("pagos", pa.Pago),
    ("configuración de pensiones", pa.ConfiguracionPension),
    ("calificaciones de evidencias", ac.CalificacionEvidencia), ("boletines", ac.InformePeriodo),
    ("evidencias de aprendizaje", ac.EvidenciaAprendizaje), ("asistencia", ac.Asistencia),
    ("observador", ac.Observacion), ("tareas", ac.Tarea), ("prematrículas", ac.Prematricula),
    ("propósitos asignados a docentes", ac.AsignacionDocente), ("vínculos acudiente-niño", ac.Vinculo),
    ("fotos de estudiantes", ac.FotoEstudiante), ("historial de exportaciones", ac.ExportacionLog),
    ("matrículas", ac.Matricula), ("estudiantes", ac.Estudiante), ("periodos", ac.Periodo), ("cursos", ac.Curso),
    ("evidencias de los grados", ac.EvidenciaGrado), ("propósitos de los grados", ac.Grado.propositos.through),
    ("propósitos", ac.Materia), ("años lectivos", ac.AnioLectivo),
    ("personas autorizadas para recoger", cu.PersonaAutorizada), ("autorizaciones de datos", cu.AutorizacionDatos),
    ("intentos de ingreso", cu.IntentoIngreso), ("conexiones bloqueadas", cu.BloqueoRobot),
    ("historial del admin", LogEntry), ("sesiones abiertas", Session),
]
# Lo que se conserva a propósito (las pruebas revisan que ninguna tabla quede sin decidir).
SE_CONSERVA = [ac.ConfiguracionColegio, ac.Grado, cu.Usuario]


def ya_vaciada():
    return ac.ConfiguracionColegio.objects.filter(plataforma_vaciada__isnull=False).exists()


def superusuarios_que_quedan():
    return cu.Usuario.objects.filter(is_superuser=True, is_active=True).exclude(username="admin")


class Command(BaseCommand):
    help = ("Borra todos los datos de prueba y deja solo los superusuarios propios, los datos del colegio y los "
            "grados. Exige --confirmar.")

    def add_arguments(self, parser):
        parser.add_argument("--confirmar", action="store_true", help="Sin esto solo muestra qué se borraría.")

    def handle(self, *args, confirmar=False, **opts):
        quedan = list(superusuarios_que_quedan().values_list("username", flat=True))
        otros = cu.Usuario.objects.exclude(username__in=quedan)
        self.stdout.write("Se borraría:")
        self.stdout.write(f"  usuarios (acudientes, docentes, administrativos y el «admin» de la demo): {otros.count()}")
        for nombre, modelo in A_BORRAR:
            self.stdout.write(f"  {nombre}: {modelo.objects.count()}")
        self.stdout.write(f"Se conserva: superusuario(s) {', '.join(quedan) or '(ninguno)'}, datos del colegio y "
                          f"{ac.Grado.objects.count()} grados.")

        if not quedan:
            raise CommandError("No se borró nada: no hay un superusuario propio activo (distinto de «admin»). "
                               "Créalo primero (DJANGO_SUPERUSER_USERNAME / DJANGO_SUPERUSER_PASSWORD).")
        if not confirmar:
            raise CommandError("No se borró nada. Vuelve a correrlo con --confirmar.")

        with transaction.atomic():
            for _, modelo in A_BORRAR:
                modelo.objects.all().delete()
            otros.delete()
            cfg = ac.ConfiguracionColegio.obtener()
            ac.ConfiguracionColegio.objects.filter(pk=cfg.pk).update(plataforma_vaciada=timezone.now())

        self.stdout.write(self.style.SUCCESS(
            f"Listo: la plataforma quedó vacía. Quedan el (los) superusuario(s) {', '.join(quedan)}, los datos del "
            f"colegio y los grados. Ya puedes crear el año lectivo y cargar los datos reales."))
