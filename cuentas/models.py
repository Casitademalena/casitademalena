from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.db import models


class Usuario(AbstractUser):
    """Usuario del sistema: acudiente, docente o administrativo."""

    class Rol(models.TextChoices):
        ADMINISTRATIVO = "ADMIN", "Administrativo"
        DOCENTE = "DOCENTE", "Docente"
        ACUDIENTE = "ACUDIENTE", "Acudiente (padre/madre)"

    class TipoDocumento(models.TextChoices):
        CC = "CC", "Cédula de ciudadanía"
        CE = "CE", "Cédula de extranjería"
        PAS = "PAS", "Pasaporte"

    rol = models.CharField("rol", max_length=10, choices=Rol.choices, default=Rol.ACUDIENTE)
    tipo_documento = models.CharField(max_length=3, choices=TipoDocumento.choices, default=TipoDocumento.CC)
    documento = models.CharField(
        "documento", max_length=20, unique=True, null=True, blank=True,
        help_text="Número de cédula (sin puntos). Es con lo que la persona ingresa a la plataforma.",
    )
    telefono = models.CharField("teléfono", max_length=20, blank=True)
    direccion = models.CharField("dirección de residencia", max_length=200, blank=True)
    emergencia_nombre = models.CharField("contacto de emergencia", max_length=120, blank=True,
                                         help_text="Nombre de a quién llamar si no se logra hablar con el acudiente.")
    emergencia_parentesco = models.CharField("parentesco del contacto de emergencia", max_length=40, blank=True)
    emergencia_telefono = models.CharField("teléfono del contacto de emergencia", max_length=20, blank=True)
    cargo = models.CharField(
        max_length=60, blank=True, help_text="Sale debajo de la firma. Ej: Rectora, Directora de grupo, Coordinadora."
    )
    desactivada_por_salida = models.BooleanField(
        "cerrada porque su niño quedó inactivo", default=False, editable=False,
        help_text="Se vuelve a abrir sola si el niño se marca otra vez como activo.",
    )
    bienvenida_enviada = models.DateTimeField("correo de bienvenida", null=True, blank=True, editable=False)
    firma = models.BinaryField(null=True, blank=True, editable=False)
    firma_actualizada = models.DateTimeField(null=True, blank=True, editable=False)

    class Meta:
        verbose_name = "usuario"
        verbose_name_plural = "usuarios"

    def save(self, *args, **kwargs):
        # Evita choque de unicidad con cadenas vacías.
        from .backends import normalizar_documento
        self.documento = normalizar_documento(self.documento) or None
        if self.is_superuser:
            self.rol = self.Rol.ADMINISTRATIVO
        # Docentes y administrativos entran al panel de gestión; acudientes nunca.
        if self.rol in (self.Rol.ADMINISTRATIVO, self.Rol.DOCENTE):
            self.is_staff = True
        elif not self.is_superuser:
            self.is_staff = False
        super().save(*args, **kwargs)

    @property
    def tiene_firma(self):
        return self.firma_actualizada is not None

    @property
    def es_acudiente(self):
        return self.rol == self.Rol.ACUDIENTE

    @property
    def es_administrativo(self):
        return self.is_superuser or self.rol == self.Rol.ADMINISTRATIVO

    def ha_aceptado_datos(self):
        return self.autorizaciones.filter(version=settings.VERSION_AUTORIZACION).exists()

    def __str__(self):
        return self.get_full_name() or self.username


class AutorizacionDatos(models.Model):
    """Evidencia de que el acudiente aceptó el tratamiento de datos (Ley 1581 de 2012)."""

    usuario = models.ForeignKey(Usuario, on_delete=models.PROTECT, related_name="autorizaciones")
    version = models.CharField("versión del texto", max_length=20)
    fecha = models.DateTimeField("fecha y hora", auto_now_add=True)
    ip = models.GenericIPAddressField("IP", null=True, blank=True)

    class Meta:
        verbose_name = "autorización de datos"
        verbose_name_plural = "autorizaciones de datos"
        ordering = ["-fecha"]

    def __str__(self):
        return f"{self.usuario} · v{self.version} · {self.fecha:%Y-%m-%d %H:%M}"


class IntentoIngreso(models.Model):
    """Intentos fallidos de ingreso: sirven para frenar a quien intenta adivinar contraseñas."""

    usuario = models.CharField(max_length=150, db_index=True)
    ip = models.GenericIPAddressField(null=True, blank=True, db_index=True)
    fecha = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        verbose_name = "intento fallido de ingreso"
        verbose_name_plural = "intentos fallidos de ingreso"
        ordering = ["-fecha"]

    def __str__(self):
        return f"{self.usuario} · {self.ip} · {self.fecha:%Y-%m-%d %H:%M}"


class BloqueoRobot(models.Model):
    """Conexión (IP) bloqueada porque se comportó como un robot al intentar ingresar o recuperar la clave.

    Se bloquea la conexión que ataca, no la cuenta atacada: las cédulas no son secretas y bloquear la cuenta
    permitiría a cualquiera dejar sin acceso a una familia. Para desbloquear antes de tiempo, se borra el registro.
    """

    ip = models.GenericIPAddressField("conexión (IP)", db_index=True)
    motivo = models.CharField(max_length=200)
    usuario_intentado = models.CharField("cédula o usuario que intentó", max_length=150, blank=True)
    fecha = models.DateTimeField("detectado", auto_now_add=True)
    hasta = models.DateTimeField("bloqueado hasta", db_index=True)

    class Meta:
        verbose_name = "conexión bloqueada (robot)"
        verbose_name_plural = "conexiones bloqueadas (robots)"
        ordering = ["-fecha"]

    def __str__(self):
        return f"{self.ip} · {self.motivo}"


class PersonaAutorizada(models.Model):
    """Persona que el acudiente autoriza para recoger a sus niños en el colegio. La ven los docentes del curso."""

    acudiente = models.ForeignKey(Usuario, on_delete=models.CASCADE, related_name="autorizados")
    nombre = models.CharField("nombre completo", max_length=120)
    documento = models.CharField(max_length=20, blank=True)
    parentesco = models.CharField(max_length=40, blank=True, help_text="Ej: Abuela, tío, vecina, transporte escolar.")
    telefono = models.CharField("teléfono", max_length=20, blank=True)

    class Meta:
        verbose_name = "persona autorizada para recoger"
        verbose_name_plural = "personas autorizadas para recoger"
        ordering = ["acudiente", "nombre"]

    def __str__(self):
        return self.nombre
