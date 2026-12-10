"""Convierte las notas existentes de la escala 1.0–5.0 a la escala 0–100 del boletín descriptivo (×20)."""
from decimal import Decimal

from django.db import migrations
from django.db.models import F

FACTOR = Decimal("20")


def a_cien(apps, schema_editor):
    for modelo, campos in (("Nota", ["valor"]), ("NotaParcial", ["valor"]), ("HistorialNota", ["valor_nuevo", "valor_anterior"])):
        M = apps.get_model("academico", modelo)
        for campo in campos:
            # Solo lo que todavía está en la escala vieja (≤ 5).
            M.objects.filter(**{f"{campo}__lte": 5, f"{campo}__isnull": False}).update(**{campo: F(campo) * FACTOR})


def a_cinco(apps, schema_editor):
    for modelo, campos in (("Nota", ["valor"]), ("NotaParcial", ["valor"]), ("HistorialNota", ["valor_nuevo", "valor_anterior"])):
        M = apps.get_model("academico", modelo)
        for campo in campos:
            M.objects.filter(**{f"{campo}__isnull": False}).update(**{campo: F(campo) / FACTOR})


class Migration(migrations.Migration):
    dependencies = [("academico", "0006_boletin_descriptivo")]
    operations = [migrations.RunPython(a_cien, a_cinco)]
