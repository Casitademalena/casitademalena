from academico.models import ConfiguracionColegio


def colegio(request):
    """Nombre y logo del colegio disponibles en todas las plantillas."""
    cfg = ConfiguracionColegio.obtener()
    return {"COLEGIO": cfg, "NOMBRE_COLEGIO": cfg.nombre}
