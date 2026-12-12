"""Pasos de arranque en el servidor que solo deben ocurrir una vez (los llama start.sh)."""
import os

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = (
        "Crea el primer superusuario (DJANGO_SUPERUSER_USERNAME/PASSWORD/EMAIL) si no existe "
        "y, con CARGAR_DEMO=1, carga la demo si aún no está. Nunca cambia lo que ya existe, salvo con "
        "REINICIAR_BOLETINES=1 (borra notas y boletines de prueba una sola vez; ver reiniciar_boletines)."
    )

    def handle(self, *args, **options):
        Usuario = get_user_model()
        nombre = os.environ.get("DJANGO_SUPERUSER_USERNAME", "").strip()
        if nombre and os.environ.get("DJANGO_SUPERUSER_PASSWORD"):
            if nombre == "admin":
                self.stderr.write("No se crea el superusuario: no uses «admin» (la demo le pone su clave pública).")
            elif Usuario.objects.filter(username=nombre).exists():
                self.stdout.write(f"El superusuario «{nombre}» ya existe; no se toca.")
            else:
                call_command("createsuperuser", interactive=False, username=nombre,
                             email=os.environ.get("DJANGO_SUPERUSER_EMAIL", ""))
                self.stdout.write(f"Superusuario «{nombre}» creado.")

        if os.environ.get("CARGAR_DEMO") == "1":
            if Usuario.objects.filter(username="padre1").exists():
                self.stdout.write("La demo ya está cargada; no se vuelve a cargar.")
            else:
                call_command("cargar_demo")
                if nombre:
                    # En internet, el «admin» de la demo (clave pública) no debe poder entrar: se usa el superusuario propio.
                    demo_admin = Usuario.objects.filter(username="admin").first()
                    if demo_admin:
                        demo_admin.set_unusable_password()
                        demo_admin.save(update_fields=["password"])
                        self.stdout.write("Al «admin» de la demo se le quitó la clave: entra con tu propio superusuario.")

        if os.environ.get("REINICIAR_BOLETINES") == "1":
            # Una sola vez: solo corre mientras queden datos del formato anterior (después ya no hay nada que borrar).
            from academico.management.commands.reiniciar_boletines import hay_datos_anteriores
            if hay_datos_anteriores():
                call_command("reiniciar_boletines", confirmar=True)
            else:
                self.stdout.write("REINICIAR_BOLETINES: ya se había hecho; no se borra nada. Puedes quitar la variable.")
