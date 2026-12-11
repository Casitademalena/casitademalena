from django.apps import AppConfig


class CuentasConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "cuentas"
    verbose_name = "Cuentas y accesos"

    def ready(self):
        from config import sin_tildes

        from . import signals  # noqa: F401
        sin_tildes.activar()  # búsquedas y Admin sin distinguir tildes ni mayúsculas
