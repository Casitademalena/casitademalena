import os

from django.core.exceptions import ImproperlyConfigured
from django.core.wsgi import get_wsgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
application = get_wsgi_application()

from django.conf import settings  # noqa: E402

if not settings.DEBUG and settings.SECRET_KEY == getattr(settings, "CLAVE_LOCAL", None):
    # Sin una clave secreta propia, cualquiera podría falsificar sesiones: el servidor no arranca.
    raise ImproperlyConfigured("Define la variable DJANGO_SECRET_KEY con una clave larga y aleatoria antes de publicar.")
