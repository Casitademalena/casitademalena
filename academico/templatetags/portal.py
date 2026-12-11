from django import template
from django.urls import reverse
from django.utils.safestring import mark_safe

from academico.modulos import ICONOS

register = template.Library()

PALETA_MATERIAS = ["#1f4e9c", "#c8102e", "#15803d", "#b45309", "#6d28d9", "#0f766e", "#be185d", "#475569"]


@register.simple_tag
def icono(nombre, clase=""):
    trazos = ICONOS.get(nombre, "")
    return mark_safe(
        f'<svg class="icono {clase}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" '
        f'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false">{trazos}</svg>'
    )


@register.filter
def color_materia(materia_id):
    return PALETA_MATERIAS[int(materia_id) % len(PALETA_MATERIAS)]


@register.simple_tag
def foto_url(estudiante):
    if not estudiante.tiene_foto:
        return ""
    return f"{reverse('foto', args=[estudiante.pk])}?v={int(estudiante.foto_actualizada.timestamp())}"


@register.simple_tag
def logo_url(config):
    if not config.tiene_logo:
        return ""
    return f"{reverse('logo')}?v={int(config.logo_actualizado.timestamp())}"


@register.simple_tag
def icono_url(config, lado):
    if not config.tiene_logo:
        return ""
    return f"{reverse('icono', args=[lado])}?v={int(config.logo_actualizado.timestamp())}"


_FIRMAS = {}  # (usuario, fecha de la firma) → imagen ya codificada; una firma nueva cambia la clave


@register.simple_tag
def firma_src(usuario):
    """La firma va incrustada en la página (sin enlace público). Se guarda en memoria para no leerla en cada boletín."""
    import base64
    if not usuario or not getattr(usuario, "tiene_firma", False):
        return ""
    clave = (usuario.pk, usuario.firma_actualizada)
    if clave not in _FIRMAS:
        from cuentas.models import Usuario
        datos = Usuario.objects.filter(pk=usuario.pk).values_list("firma", flat=True).first()
        if len(_FIRMAS) > 200:
            _FIRMAS.clear()
        _FIRMAS[clave] = "data:image/png;base64," + base64.b64encode(bytes(datos)).decode() if datos else ""
    return _FIRMAS[clave]
