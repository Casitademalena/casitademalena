from academico.models import ConfiguracionColegio
from cuentas.middleware import limite_inactividad


def colegio(request):
    """Nombre y logo del colegio disponibles en todas las plantillas."""
    cfg = ConfiguracionColegio.obtener()
    return {"COLEGIO": cfg, "NOMBRE_COLEGIO": cfg.nombre, "SESION_LIMITE_SEGUNDOS": limite_inactividad()}
