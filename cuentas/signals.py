from django.contrib.auth.models import Group
from django.db.models.signals import post_save
from django.dispatch import receiver

from .models import Usuario

GRUPO_POR_ROL = {
    Usuario.Rol.ADMINISTRATIVO: "Secretaría",
    Usuario.Rol.DOCENTE: "Docentes",
}


@receiver(post_save, sender=Usuario)
def asignar_grupo_segun_rol(sender, instance, **kwargs):
    """Al crear/editar un usuario, lo agrega al grupo de permisos de su rol (si el grupo existe)."""
    nombre = GRUPO_POR_ROL.get(instance.rol)
    if not nombre:
        return
    grupo = Group.objects.filter(name=nombre).first()
    if grupo and not instance.groups.filter(pk=grupo.pk).exists():
        instance.groups.add(grupo)
