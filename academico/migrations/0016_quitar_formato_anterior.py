import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    """Quita el formato anterior del boletín (dimensiones con notas de 0 a 100 y logros) y las notas parciales, con sus datos."""

    dependencies = [
        ("academico", "0015_propositos_y_evidencias"),
    ]

    operations = [
        migrations.RemoveField(model_name="configuracioncolegio", name="mostrar_puesto"),
        migrations.AddField(
            model_name="configuracioncolegio",
            name="demo_boletines",
            field=models.DateTimeField(
                blank=True, editable=False, null=True,
                help_text="Cuándo se reiniciaron las notas y boletines de prueba (reiniciar_boletines). Evita repetirlo.",
            ),
        ),
        migrations.AlterField(
            model_name="materia", name="nombre", field=models.CharField(max_length=255, unique=True),
        ),
        migrations.AlterField(
            model_name="curso",
            name="grado",
            field=models.ForeignKey(
                blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="cursos",
                to="academico.grado", help_text="Nivel del curso (Párvulos, Prejardín, Jardín, Transición).",
            ),
        ),
        migrations.AlterField(
            model_name="materia",
            name="activa",
            field=models.BooleanField(
                default=True,
                help_text="Desmárcalo para ocultarlo al crear cursos y asignar docentes (no borra evidencias ni calificaciones).",
            ),
        ),
        migrations.AlterField(
            model_name="tarea",
            name="materia",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.PROTECT, related_name="tareas", to="academico.materia",
                verbose_name="propósito",
            ),
        ),
        migrations.DeleteModel(name="HistorialNota"),
        migrations.DeleteModel(name="Nota"),
        migrations.DeleteModel(name="CalificacionLogro"),
        migrations.DeleteModel(name="Logro"),
        migrations.DeleteModel(name="NotaParcial"),
    ]
