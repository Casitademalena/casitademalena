"""v5: se ingresa con la cédula. Quita puntos, espacios y guiones de los documentos ya guardados (no borra nada)."""
import re

from django.db import migrations


def normalizar(apps, schema_editor):
    Usuario = apps.get_model("cuentas", "Usuario")
    usados = set(Usuario.objects.exclude(documento__isnull=True).values_list("documento", flat=True))
    for u in Usuario.objects.exclude(documento__isnull=True).exclude(documento=""):
        nuevo = re.sub(r"[\s.\-]", "", u.documento).upper()
        if nuevo and nuevo != u.documento and nuevo not in usados:  # si chocara con otro, se deja como estaba
            usados.discard(u.documento)
            usados.add(nuevo)
            Usuario.objects.filter(pk=u.pk).update(documento=nuevo)


class Migration(migrations.Migration):
    dependencies = [("cuentas", "0003_seguridad_v4")]
    operations = [migrations.RunPython(normalizar, migrations.RunPython.noop)]
