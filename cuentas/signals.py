from django.contrib.auth.models import Group
from django.db.models.signals import post_save
from django.dispatch import receiver

from .models import Usuario

GRUPO_POR_ROL = {
    Usuario.Rol.ADMINISTRATIVO: "Secretaría",
    Usuario.Rol.DOCENTE: "Docentes",
}


def sincronizar_grupo(usuario):
    """Deja al usuario en el grupo de su rol y lo saca de los de otros roles. No toca grupos creados a mano."""
    nombre = GRUPO_POR_ROL.get(usuario.rol)
    sobran = usuario.groups.filter(name__in=[g for g in GRUPO_POR_ROL.values() if g != nombre])
    if sobran:
        usuario.groups.remove(*sobran)
    grupo = Group.objects.filter(name=nombre).first() if nombre else None
    if grupo and not usuario.groups.filter(pk=grupo.pk).exists():
        usuario.groups.add(grupo)


@receiver(post_save, sender=Usuario)
def asignar_grupo_segun_rol(sender, instance, raw=False, **kwargs):
    """Al crear o editar un usuario, su grupo de permisos queda según su rol (si el grupo existe)."""
    if not raw:
        sincronizar_grupo(instance)
