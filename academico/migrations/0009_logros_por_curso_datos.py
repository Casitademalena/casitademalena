"""
Paso 2 (datos, sin pérdidas):
- Cada logro viejo (grado + periodo) se copia a cada curso de ese grado en ese año. Si el mismo texto existía en
  varios periodos, queda un solo logro por curso (los logros ahora valen para todo el año).
- Cada calificación guarda su periodo y apunta al logro del curso del niño.
- Los boletines de periodos que ya estaban publicados quedan «aprobados» para que las familias los sigan viendo.
"""
from django.db import migrations


def adelante(apps, schema_editor):
    Logro = apps.get_model("academico", "Logro")
    Calif = apps.get_model("academico", "CalificacionLogro")
    Curso = apps.get_model("academico", "Curso")
    Nota = apps.get_model("academico", "Nota")
    Informe = apps.get_model("academico", "InformePeriodo")

    nuevo = {}  # (curso_id, materia_id, texto) -> logro nuevo
    viejo_a_curso = {}  # (logro_viejo_id, curso_id) -> logro nuevo

    def para_curso(lg, curso):
        clave = (curso.pk, lg.materia_id, lg.texto.strip().lower())
        if clave not in nuevo:
            nuevo[clave] = Logro.objects.create(
                curso=curso, materia_id=lg.materia_id, texto=lg.texto, porcentaje=lg.porcentaje, orden=lg.orden,
                desc_excelente=lg.desc_excelente, desc_sobresaliente=lg.desc_sobresaliente, desc_bueno=lg.desc_bueno,
                desc_aceptable=lg.desc_aceptable, desc_deficiente=lg.desc_deficiente,
            )
        viejo_a_curso[(lg.pk, curso.pk)] = nuevo[clave]
        return nuevo[clave]

    viejos = list(Logro.objects.filter(curso__isnull=True).select_related("periodo"))
    for lg in viejos:
        if lg.grado_id and lg.periodo_id:
            for curso in Curso.objects.filter(grado_id=lg.grado_id, anio_id=lg.periodo.anio_id):
                para_curso(lg, curso)

    for c in Calif.objects.filter(periodo__isnull=True).select_related("logro", "matricula"):
        destino = viejo_a_curso.get((c.logro_id, c.matricula.curso_id))
        if destino is None:
            destino = para_curso(c.logro, Curso.objects.get(pk=c.matricula.curso_id))
        c.periodo_id = c.logro.periodo_id
        c.logro = destino
        c.save()

    # Quitar los logros viejos que ya no tienen calificaciones.
    Logro.objects.filter(curso__isnull=True, calificaciones__isnull=True).delete()

    # Boletines ya publicados: se marcan como aprobados (las familias no pierden lo que ya veían).
    for mat_id, per_id in Nota.objects.filter(periodo__publicado=True).values_list("matricula_id", "periodo_id").distinct():
        inf, _ = Informe.objects.get_or_create(matricula_id=mat_id, periodo_id=per_id)
        if inf.estado != "APROBADO":
            inf.estado = "APROBADO"
            inf.save()


class Migration(migrations.Migration):
    dependencies = [("academico", "0008_logros_por_curso_paso1")]
    operations = [migrations.RunPython(adelante, migrations.RunPython.noop)]
