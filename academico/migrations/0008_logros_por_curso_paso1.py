import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    """Paso 1: campos nuevos (todavía opcionales) para pasar los logros de grado+periodo a curso+año."""

    dependencies = [("academico", "0007_escala_0_100"), migrations.swappable_dependency(settings.AUTH_USER_MODEL)]

    operations = [
        migrations.AddField("materia", "activa", models.BooleanField(default=True, help_text="Desmárcala para ocultarla al asignar docentes (no borra notas antiguas).")),
        migrations.AddField("logro", "curso", models.ForeignKey(null=True, on_delete=django.db.models.deletion.CASCADE, related_name="logros", to="academico.curso")),
        migrations.AlterField("logro", "grado", models.ForeignKey(null=True, on_delete=django.db.models.deletion.PROTECT, related_name="+", to="academico.grado")),
        migrations.AlterField("logro", "periodo", models.ForeignKey(null=True, on_delete=django.db.models.deletion.PROTECT, related_name="+", to="academico.periodo")),
        migrations.RemoveConstraint("calificacionlogro", "calificacion_logro_unica"),
        migrations.AddField("calificacionlogro", "periodo", models.ForeignKey(null=True, on_delete=django.db.models.deletion.PROTECT, related_name="calificaciones", to="academico.periodo")),
        migrations.AddField("informeperiodo", "estado", models.CharField(choices=[("BORRADOR", "En diligenciamiento"), ("ENVIADO", "Firmado por el docente, por aprobar"), ("DEVUELTO", "Devuelto al docente"), ("APROBADO", "Aprobado y publicado")], db_index=True, default="BORRADOR", max_length=8)),
        migrations.AddField("informeperiodo", "enviado_por", models.ForeignKey(blank=True, editable=False, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to=settings.AUTH_USER_MODEL, verbose_name="firmado por (docente)")),
        migrations.AddField("informeperiodo", "enviado_en", models.DateTimeField(blank=True, editable=False, null=True)),
        migrations.AddField("informeperiodo", "aprobado_por", models.ForeignKey(blank=True, editable=False, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to=settings.AUTH_USER_MODEL, verbose_name="aprobado por")),
        migrations.AddField("informeperiodo", "aprobado_en", models.DateTimeField(blank=True, editable=False, null=True)),
        migrations.AddField("informeperiodo", "nota_devolucion", models.TextField(blank=True, verbose_name="motivo de devolución")),
    ]
