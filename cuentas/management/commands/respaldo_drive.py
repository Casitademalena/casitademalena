import os
from pathlib import Path

from django.core.mail import send_mail
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from cuentas import respaldo


class Command(BaseCommand):
    help = (
        "Copia de seguridad: todos los datos en Excel y en un archivo completo, enviados a Google Drive "
        "(variables RESPALDO_DRIVE_URL y RESPALDO_CLAVE). Para programarlo cada día (servicio cron de Railway)."
    )

    def add_arguments(self, parser):
        parser.add_argument("--carpeta", help="Guarda los archivos en esta carpeta en vez de enviarlos a Drive (pruebas).")

    def handle(self, *args, carpeta=None, **opts):
        try:
            self._respaldar(carpeta)
        except Exception as e:
            self._avisar_fallo(e)
            raise CommandError(f"La copia de seguridad falló: {e}") from e

    def _respaldar(self, carpeta):
        destino = None if carpeta else respaldo.configuracion()  # avisa antes de trabajar si falta configurar
        fecha = timezone.localtime().strftime("%Y-%m-%d")
        archivos = [
            (f"copia_{fecha}.xlsx", respaldo.generar_excel(), respaldo.MIME_XLSX),
            (f"copia_{fecha}_completa.jsonl.gz", respaldo.generar_completo(), respaldo.MIME_GZIP),
        ]
        for nombre, datos, tipo in archivos:
            if carpeta:
                Path(carpeta).mkdir(parents=True, exist_ok=True)
                (Path(carpeta) / nombre).write_bytes(datos)
                self.stdout.write(f"Guardado {Path(carpeta) / nombre} ({len(datos) // 1024} KB)")
            else:
                respaldo.subir(nombre, datos, tipo, *destino)
                self.stdout.write(f"Subido a Google Drive: {nombre} ({len(datos) // 1024} KB)")
        self.stdout.write(self.style.SUCCESS("Copia de seguridad terminada."))

    def _avisar_fallo(self, error):
        correo = os.environ.get("RESPALDO_AVISO_CORREO", "").strip()
        if not correo:
            return
        try:
            send_mail(
                "La copia de seguridad de la plataforma falló",
                f"La copia de seguridad del {timezone.localtime():%Y-%m-%d %H:%M} no se pudo hacer.\n\nDetalle: {error}\n",
                None,
                [correo],
            )
        except Exception as e:  # el correo es solo un aviso; el fallo ya queda en el registro de Railway
            self.stderr.write(f"Tampoco se pudo enviar el aviso por correo: {e}")
