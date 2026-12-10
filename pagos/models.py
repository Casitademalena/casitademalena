from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from academico.models import AnioLectivo, Matricula

MESES = [
    (1, "Enero"), (2, "Febrero"), (3, "Marzo"), (4, "Abril"), (5, "Mayo"), (6, "Junio"),
    (7, "Julio"), (8, "Agosto"), (9, "Septiembre"), (10, "Octubre"), (11, "Noviembre"), (12, "Diciembre"),
]
NOMBRE_MES = dict(MESES)


class ConfiguracionPension(models.Model):
    """Meses que se cobran en un año lectivo (por defecto de febrero a noviembre)."""

    anio = models.OneToOneField(AnioLectivo, on_delete=models.CASCADE, related_name="pension", verbose_name="año lectivo")
    mes_inicio = models.PositiveSmallIntegerField("primer mes", choices=MESES, default=2)
    mes_fin = models.PositiveSmallIntegerField("último mes", choices=MESES, default=11)
    valor_mensual = models.PositiveIntegerField("valor mensual (opcional)", null=True, blank=True)

    class Meta:
        verbose_name = "configuración de pensiones"
        verbose_name_plural = "configuración de pensiones"

    def clean(self):
        if self.mes_inicio > self.mes_fin:
            raise ValidationError("El primer mes no puede ser posterior al último.")

    def __str__(self):
        return f"Pensiones {self.anio}: {NOMBRE_MES[self.mes_inicio]} a {NOMBRE_MES[self.mes_fin]}"


class Pago(models.Model):
    """Existe = ese mes está pagado. Se marca y desmarca con un clic desde la tabla del curso."""

    matricula = models.ForeignKey(Matricula, on_delete=models.PROTECT, related_name="pagos")
    mes = models.PositiveSmallIntegerField(choices=MESES, validators=[MinValueValidator(1), MaxValueValidator(12)])
    fecha_registro = models.DateTimeField(auto_now_add=True)
    registrado_por = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        verbose_name = "pago de pensión"
        verbose_name_plural = "pagos de pensión"
        ordering = ["matricula", "mes"]
        constraints = [models.UniqueConstraint(fields=["matricula", "mes"], name="pago_unico_por_mes")]

    def __str__(self):
        return f"{self.matricula.estudiante} · {NOMBRE_MES[self.mes]}"


class RegistroPago(models.Model):
    """Auditoría: quién marcó o desmarcó cada mes."""

    matricula = models.ForeignKey(Matricula, on_delete=models.PROTECT, related_name="+")
    mes = models.PositiveSmallIntegerField(choices=MESES)
    pagado = models.BooleanField()
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    fecha = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "cambio en pagos"
        verbose_name_plural = "historial de pagos"
        ordering = ["-fecha"]


class RecordatorioPago(models.Model):
    matricula = models.ForeignKey(Matricula, on_delete=models.CASCADE, related_name="recordatorios")
    meses = models.CharField("meses pendientes", max_length=200)
    enviado_a = models.CharField(max_length=300, blank=True)
    fecha = models.DateTimeField(auto_now_add=True)
    enviado_por = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        verbose_name = "recordatorio de pago"
        verbose_name_plural = "recordatorios de pago"
        ordering = ["-fecha"]
