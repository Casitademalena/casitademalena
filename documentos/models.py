from django.conf import settings
from django.db import models

from academico.models import Curso


class Documento(models.Model):
    """Documento del colegio (manual de convivencia, circulares, listas de útiles...). Se guarda en la base de datos."""

    class Categoria(models.TextChoices):
        CIRCULAR = "CIRCULAR", "Circular"
        MANUAL = "MANUAL", "Manual de convivencia"
        PEI = "PEI", "PEI y documentos institucionales"
        CALENDARIO = "CALENDARIO", "Calendario y horarios"
        UTILES = "UTILES", "Lista de útiles"
        FORMATO = "FORMATO", "Formatos"
        OTRO = "OTRO", "Otro"

    class Publico(models.TextChoices):
        TODOS = "TODOS", "Familias y docentes"
        FAMILIAS = "FAMILIAS", "Solo familias"
        DOCENTES = "DOCENTES", "Solo docentes"

    titulo = models.CharField("título", max_length=150)
    descripcion = models.TextField("descripción", blank=True)
    categoria = models.CharField("categoría", max_length=12, choices=Categoria.choices, default=Categoria.CIRCULAR)
    publico = models.CharField("quién lo ve", max_length=10, choices=Publico.choices, default=Publico.TODOS)
    curso = models.ForeignKey(
        Curso, null=True, blank=True, on_delete=models.SET_NULL, related_name="documentos",
        help_text="Vacío = todo el colegio. Si eliges un curso, solo lo ven sus familias y docentes.",
    )
    publicado = models.BooleanField(default=True)
    nombre_archivo = models.CharField(max_length=200, editable=False)
    tipo = models.CharField(max_length=100, editable=False)
    tamano = models.PositiveIntegerField("tamaño", default=0, editable=False)
    datos = models.BinaryField(editable=False)
    subido_por = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+", editable=False)
    fecha = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "documento"
        verbose_name_plural = "documentos"
        ordering = ["-fecha"]

    @property
    def extension(self):
        return self.nombre_archivo.rsplit(".", 1)[-1].upper() if "." in self.nombre_archivo else ""

    def __str__(self):
        return self.titulo
