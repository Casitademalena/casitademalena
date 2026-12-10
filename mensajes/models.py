"""
Mensajería colegio ↔ familias.
Un envío a un curso crea una conversación PRIVADA por cada niño: cuando un padre responde,
solo lo lee quien envió el mensaje (nunca el resto del curso).
"""
from django.conf import settings
from django.db import models

from academico.models import Curso, Estudiante


class Envio(models.Model):
    remitente = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="envios")
    asunto = models.CharField(max_length=150)
    cuerpo = models.TextField("mensaje")
    curso = models.ForeignKey(Curso, null=True, blank=True, on_delete=models.SET_NULL, related_name="envios",
                              help_text="Vacío si fue a estudiantes escogidos uno a uno.")
    destinatarios = models.PositiveIntegerField(default=0)
    fecha = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "envío"
        verbose_name_plural = "envíos"
        ordering = ["-fecha"]

    def __str__(self):
        return f"{self.asunto} ({self.fecha:%d/%m/%Y})"


class Hilo(models.Model):
    """Conversación entre un miembro del personal y la familia de un estudiante."""

    envio = models.ForeignKey(Envio, null=True, blank=True, on_delete=models.CASCADE, related_name="hilos")
    remitente = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="hilos_enviados")
    estudiante = models.ForeignKey(Estudiante, on_delete=models.PROTECT, related_name="hilos")
    asunto = models.CharField(max_length=150)
    creado = models.DateTimeField(auto_now_add=True)
    ultimo = models.DateTimeField("última actividad", auto_now_add=True, db_index=True)

    class Meta:
        verbose_name = "conversación"
        verbose_name_plural = "conversaciones"
        ordering = ["-ultimo"]

    def __str__(self):
        return f"{self.asunto} · {self.estudiante}"


class MensajeHilo(models.Model):
    hilo = models.ForeignKey(Hilo, on_delete=models.CASCADE, related_name="mensajes")
    autor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    cuerpo = models.TextField()
    fecha = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "mensaje"
        verbose_name_plural = "mensajes"
        ordering = ["fecha", "id"]


class Lectura(models.Model):
    hilo = models.ForeignKey(Hilo, on_delete=models.CASCADE, related_name="lecturas")
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    leido = models.DateTimeField()

    class Meta:
        constraints = [models.UniqueConstraint(fields=["hilo", "usuario"], name="lectura_unica")]
