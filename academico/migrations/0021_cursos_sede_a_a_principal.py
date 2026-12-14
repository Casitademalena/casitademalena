from django.db import migrations


def sede_a_a_principal(apps, schema_editor):
    Curso = apps.get_model("academico", "Curso")
    Curso.objects.filter(sede="Sede A").update(sede="Principal")


class Migration(migrations.Migration):
    """Los cursos ya guardados con «Sede A» pasan a «Principal». Solo cambia ese valor exacto."""

    dependencies = [
        ("academico", "0020_sede_principal_por_defecto"),
    ]

    operations = [
        migrations.RunPython(sede_a_a_principal, migrations.RunPython.noop),
    ]
