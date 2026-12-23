import uuid

from django.conf import settings
from django.db import IntegrityError, models, transaction

from academico.models import Estudiante


class Certificado(models.Model):
    """Certificado de estudio emitido. Se guarda el texto tal como salió (no cambia si después cambian los datos)."""

    class Tipo(models.TextChoices):
        ACTIVO = "ACTIVO", "Estudia actualmente"
        HISTORICO = "HISTORICO", "Estudió en el colegio"

    numero = models.PositiveIntegerField("número", unique=True, editable=False)
    estudiante = models.ForeignKey(Estudiante, on_delete=models.PROTECT, related_name="certificados")
    tipo = models.CharField(max_length=10, choices=Tipo.choices)
    dirigido_a = models.CharField("dirigido a", max_length=150, blank=True, default="",
                                  help_text="Solo lo tienen los certificados emitidos antes de quitar este dato.")
    texto = models.TextField(editable=False)
    detalle = models.JSONField(default=list, editable=False, help_text="Años y grados certificados.")
    codigo = models.UUIDField("código de verificación", default=uuid.uuid4, unique=True, editable=False)
    emitido_por = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+", editable=False)
    fecha = models.DateTimeField(auto_now_add=True)
    anulado = models.BooleanField(default=False)
    visible_acudiente = models.BooleanField("visible para el acudiente", default=True)

    class Meta:
        verbose_name = "certificado de estudio"
        verbose_name_plural = "certificados de estudio"
        ordering = ["-numero"]

    def save(self, *args, **kwargs):
        if self.numero:
            return super().save(*args, **kwargs)
        # Consecutivo sin repetirse aunque dos personas emitan a la vez: si el número ya se tomó, se intenta el siguiente.
        for _ in range(10):
            ultimo = Certificado.objects.order_by("-numero").values_list("numero", flat=True).first() or 0
            self.numero = ultimo + 1
            try:
                with transaction.atomic():
                    return super().save(*args, **kwargs)
            except IntegrityError:
                self.pk = None
                continue
        raise IntegrityError("No se pudo asignar el número del certificado. Inténtalo de nuevo.")

    def __str__(self):
        return f"Certificado N° {self.numero} · {self.estudiante}"
