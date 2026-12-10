from django.contrib.auth.models import Group, Permission
from django.core.management.base import BaseCommand

from cuentas.models import Usuario

ACADEMICO = ["aniolectivo", "grado", "curso", "materia", "asignaciondocente", "periodo", "estudiante", "matricula", "vinculo",
            "nota", "notaparcial", "tarea", "observacion", "asistencia", "prematricula",
            "logro", "calificacionlogro", "informeperiodo",
            "configuracionpension", "pago", "documento", "certificado"]


def perms(modelo, acciones):
    return Permission.objects.filter(codename__in=[f"{a}_{modelo.lower()}" for a in acciones])


class Command(BaseCommand):
    help = "Crea los grupos de permisos: Secretaría (administrativos) y Docentes."

    def handle(self, *args, **opts):
        sec, _ = Group.objects.get_or_create(name="Secretaría")
        todas = []
        for m in ACADEMICO:
            todas += list(perms(m, ["add", "change", "view"]))
        todas += list(perms("historialnota", ["view"]))
        todas += list(perms("autorizaciondatos", ["view"]))
        todas += list(perms("usuario", ["add", "change", "view"]))
        todas += list(perms("configuracioncolegio", ["change", "view"]))
        todas += list(perms("exportacionlog", ["view"]))
        todas += list(perms("registropago", ["view"]))
        todas += list(perms("recordatoriopago", ["view"]))
        sec.permissions.set(todas)

        doc, _ = Group.objects.get_or_create(name="Docentes")
        doc.permissions.set(
            list(perms("nota", ["view"]))
            + list(perms("notaparcial", ["add", "change", "view"]))
            + list(perms("tarea", ["add", "change", "view"]))
            + list(perms("observacion", ["add", "change", "view"]))
            + list(perms("matricula", ["view"]))
            + list(perms("estudiante", ["view"]))
            + list(perms("materia", ["view"]))
            + list(perms("periodo", ["view"]))
            + list(perms("historialnota", ["view"]))
        )
        # Aplica el grupo a usuarios ya existentes según su rol.
        for u in Usuario.objects.filter(rol="ADMIN", is_superuser=False):
            u.groups.add(sec)
        for u in Usuario.objects.filter(rol="DOCENTE"):
            u.groups.add(doc)
        if opts.get("verbosity", 1):
            self.stdout.write(self.style.SUCCESS("Grupos «Secretaría» y «Docentes» listos."))
