"""
Seguridad v4: los docentes ya no editan logros, calificaciones de logros ni notas desde el admin de Django
(podían entrar por la dirección directa a cursos ajenos y saltarse el flujo de aprobación).
Siguen trabajando igual desde el panel. No borra ningún dato: solo quita esos permisos al grupo «Docentes».
"""
from django.db import migrations

QUITAR = ["add_logro", "change_logro", "view_logro", "add_calificacionlogro", "change_calificacionlogro",
          "view_calificacionlogro", "add_nota", "change_nota"]


def quitar(apps, schema_editor):
    Group = apps.get_model("auth", "Group")
    Permission = apps.get_model("auth", "Permission")
    grupo = Group.objects.filter(name="Docentes").first()
    if grupo:
        grupo.permissions.remove(*Permission.objects.filter(content_type__app_label="academico", codename__in=QUITAR))


class Migration(migrations.Migration):
    dependencies = [("academico", "0012_seguridad_v4"), ("auth", "0012_alter_user_first_name_max_length")]
    operations = [migrations.RunPython(quitar, migrations.RunPython.noop)]
