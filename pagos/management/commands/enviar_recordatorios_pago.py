from django.core.management.base import BaseCommand

from academico.models import Matricula
from pagos.servicio import enviar_recordatorio


class Command(BaseCommand):
    help = "Envía por correo el recordatorio de pensión a las familias con meses vencidos (el actual y anteriores). Para programarlo cada mes."

    def handle(self, *args, **opts):
        n = 0
        for m in Matricula.objects.filter(estado=Matricula.Estado.ACTIVA, curso__anio__activo=True).select_related("estudiante", "curso__anio"):
            if enviar_recordatorio(m):
                n += 1
        self.stdout.write(self.style.SUCCESS(f"Recordatorios registrados: {n}"))
