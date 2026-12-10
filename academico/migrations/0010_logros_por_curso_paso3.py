import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    """Paso 3: los logros quedan atados al curso (y su año); se quitan grado y periodo."""

    dependencies = [("academico", "0009_logros_por_curso_datos")]

    operations = [
        migrations.RemoveField("logro", "grado"),
        migrations.RemoveField("logro", "periodo"),
        migrations.AlterField("logro", "curso", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="logros", to="academico.curso")),
        migrations.AlterField("calificacionlogro", "periodo", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="calificaciones", to="academico.periodo")),
        migrations.AddConstraint("calificacionlogro", models.UniqueConstraint(fields=("matricula", "logro", "periodo"), name="calificacion_logro_periodo_unica")),
        migrations.AlterModelOptions("logro", {"ordering": ["curso", "materia", "orden", "id"], "verbose_name": "logro", "verbose_name_plural": "logros"}),
        migrations.AlterModelOptions("informeperiodo", {"verbose_name": "boletín de periodo", "verbose_name_plural": "boletines de periodo"}),
    ]
