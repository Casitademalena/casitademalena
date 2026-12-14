import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone


class AnioLectivo(models.Model):
    nombre = models.CharField(max_length=20, unique=True, help_text="Ej: 2026")
    activo = models.BooleanField(default=False, help_text="El año vigente, el que ven los acudientes.")
    prematricula_abierta = models.BooleanField(
        "prematrícula abierta", default=False,
        help_text="Márcalo en el año SIGUIENTE para que los acudientes puedan prematricular a sus hijos.",
    )

    class Meta:
        verbose_name = "año lectivo"
        verbose_name_plural = "años lectivos"
        ordering = ["-nombre"]

    def __str__(self):
        return self.nombre


class Grado(models.Model):
    """
    Nivel (Párvulos, Prejardín, Jardín, Transición). Agrupa los cursos y sugiere el grado siguiente.
    Los propósitos y sus evidencias de aprendizaje son del grado: todos sus cursos los heredan (ver academico/propositos.py).
    """

    nombre = models.CharField(max_length=40, unique=True, help_text="Ej: Transición")
    orden = models.PositiveSmallIntegerField(help_text="1 = primero, 2 = segundo... Define cuál es el grado siguiente.")
    propositos = models.ManyToManyField(
        "Materia", blank=True, related_name="grados", verbose_name="propósitos",
        help_text="Los propósitos que se evalúan en este grado. Todos sus cursos los llevan.",
    )

    class Meta:
        ordering = ["orden"]

    def siguiente(self):
        return Grado.objects.filter(orden__gt=self.orden).order_by("orden").first()

    def __str__(self):
        return self.nombre


class CursoManager(models.Manager):
    def get_queryset(self):
        # El nombre de un curso siempre muestra su año: se trae junto para no consultar uno por uno.
        return super().get_queryset().select_related("anio")


class Curso(models.Model):
    objects = CursoManager()
    anio = models.ForeignKey(AnioLectivo, on_delete=models.PROTECT, related_name="cursos", verbose_name="año lectivo")
    class Jornada(models.TextChoices):
        MANANA = "MANANA", "Mañana"
        TARDE = "TARDE", "Tarde"
        UNICA = "UNICA", "Única"

    nombre = models.CharField(max_length=40, help_text="Ej: Transición A")
    grado = models.ForeignKey(
        Grado, null=True, blank=True, on_delete=models.SET_NULL, related_name="cursos",
        help_text="Nivel del curso (Párvulos, Prejardín, Jardín, Transición).",
    )
    jornada = models.CharField(max_length=6, choices=Jornada.choices, default=Jornada.MANANA)
    sede = models.CharField(max_length=40, default="Principal")
    director = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="cursos_dirigidos", limit_choices_to={"rol": "DOCENTE"},
        verbose_name="director de grupo",
    )

    class Meta:
        ordering = ["anio", "nombre"]
        constraints = [models.UniqueConstraint(fields=["anio", "nombre"], name="curso_unico_por_anio")]

    def __str__(self):
        return f"{self.nombre} ({self.anio})"


class Materia(models.Model):
    """
    Propósito que se evalúa en el boletín (antes «dimensión»). El propósito no se califica: se califican sus
    evidencias de aprendizaje (EvidenciaAprendizaje), que crea la administración en cada curso.
    El nombre interno «Materia» se conserva para no tocar las tablas ni los datos ya guardados.
    """

    nombre = models.CharField(max_length=255, unique=True)
    orden = models.PositiveSmallIntegerField(default=0, help_text="Orden en que aparece en el boletín.")
    activa = models.BooleanField(
        default=True, help_text="Desmárcalo para ocultarlo al crear cursos y asignar docentes (no borra evidencias ni calificaciones)."
    )

    class Meta:
        verbose_name = "propósito"
        verbose_name_plural = "propósitos"
        ordering = ["orden", "nombre"]

    def __str__(self):
        return self.nombre


class AsignacionDocente(models.Model):
    """Qué docente califica qué propósito en qué curso. Define qué evidencias de aprendizaje puede calificar."""

    docente = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="asignaciones",
        limit_choices_to={"rol": "DOCENTE"},
    )
    curso = models.ForeignKey(Curso, on_delete=models.CASCADE, related_name="asignaciones")
    materia = models.ForeignKey(Materia, on_delete=models.PROTECT, related_name="asignaciones", verbose_name="propósito")

    class Meta:
        verbose_name = "asignación de docente"
        verbose_name_plural = "asignaciones de docentes"
        constraints = [models.UniqueConstraint(fields=["curso", "materia"], name="una_materia_un_docente_por_curso")]

    def __str__(self):
        return f"{self.docente} · {self.materia} · {self.curso}"


class Periodo(models.Model):
    anio = models.ForeignKey(AnioLectivo, on_delete=models.PROTECT, related_name="periodos", verbose_name="año lectivo")
    numero = models.PositiveSmallIntegerField("número")
    nombre = models.CharField(max_length=40, help_text="Ej: Primer periodo")
    cerrado = models.BooleanField(
        default=False, help_text="Cerrado: los docentes ya no pueden modificar notas. Solo administrativos."
    )
    publicado = models.BooleanField(
        default=False, help_text="Ya no controla los boletines: cada boletín se publica cuando la rectoría lo aprueba."
    )
    fecha_inicio = models.DateField("inicio", null=True, blank=True)
    fecha_fin = models.DateField("fin", null=True, blank=True)
    dias_clase = models.PositiveSmallIntegerField(
        "días de clase", null=True, blank=True, help_text="Para el consolidado de asistencia del boletín."
    )

    class Meta:
        ordering = ["anio", "numero"]
        constraints = [models.UniqueConstraint(fields=["anio", "numero"], name="periodo_unico_por_anio")]

    def __str__(self):
        return f"{self.nombre} · {self.anio}"


class Estudiante(models.Model):
    class TipoDocumento(models.TextChoices):
        RC = "RC", "Registro civil"
        TI = "TI", "Tarjeta de identidad"
        CE = "CE", "Cédula de extranjería"
        PEP = "PEP", "Permiso especial"

    tipo_documento = models.CharField(max_length=3, choices=TipoDocumento.choices, default=TipoDocumento.TI)
    documento = models.CharField(max_length=20, unique=True)
    nombres = models.CharField(max_length=100)
    apellidos = models.CharField(max_length=100)
    fecha_nacimiento = models.DateField()
    nacionalidad = models.CharField(max_length=60, default="Colombiana", blank=True)
    activo = models.BooleanField(
        default=True,
        help_text="Desmárcalo cuando el niño sale del colegio: sus acudientes ya no podrán ingresar "
                  "(salvo los que tienen otro niño activo). No se borra nada. Márcalo otra vez y vuelven a entrar.",
    )
    foto_actualizada = models.DateTimeField(null=True, blank=True, editable=False)

    class Meta:
        ordering = ["apellidos", "nombres"]

    @property
    def nombre_completo(self):
        return f"{self.nombres} {self.apellidos}"

    @property
    def iniciales(self):
        return (self.nombres[:1] + self.apellidos[:1]).upper()

    @property
    def tiene_foto(self):
        return self.foto_actualizada is not None

    def __str__(self):
        return f"{self.apellidos} {self.nombres}"


class Matricula(models.Model):
    class Estado(models.TextChoices):
        ACTIVA = "ACTIVA", "Activa"
        RETIRADA = "RETIRADA", "Retirada"
        PENDIENTE = "PENDIENTE", "Pendiente de documentos"

    estudiante = models.ForeignKey(Estudiante, on_delete=models.PROTECT, related_name="matriculas")
    curso = models.ForeignKey(Curso, on_delete=models.PROTECT, related_name="matriculas")
    estado = models.CharField(max_length=10, choices=Estado.choices, default=Estado.ACTIVA)
    fecha = models.DateField("fecha de matrícula", default=timezone.localdate)
    fecha_retiro = models.DateField("fecha de retiro", null=True, blank=True)
    exento_pension = models.BooleanField(
        "exento de pensión", default=False, help_text="Becas o convenios: no se le cobran ni recuerdan pensiones."
    )
    observaciones = models.TextField(blank=True)

    class Meta:
        verbose_name = "matrícula"
        verbose_name_plural = "matrículas"
        ordering = ["curso", "estudiante"]
        constraints = [models.UniqueConstraint(fields=["estudiante", "curso"], name="matricula_unica")]
        indexes = [models.Index(fields=["curso", "estado"], name="matricula_curso_estado")]

    def clean(self):
        if self.estudiante_id and self.curso_id:
            ya = Matricula.objects.filter(
                estudiante=self.estudiante, curso__anio=self.curso.anio, estado=self.Estado.ACTIVA
            ).exclude(pk=self.pk)
            if self.estado == self.Estado.ACTIVA and ya.exists():
                raise ValidationError("Este estudiante ya tiene una matrícula activa en ese año lectivo.")

    def save(self, *args, **kwargs):
        if self.estado == self.Estado.RETIRADA and not self.fecha_retiro:
            self.fecha_retiro = timezone.localdate()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.estudiante} — {self.curso}"


class Vinculo(models.Model):
    """
    Relación acudiente ↔ estudiante, asignada MANUALMENTE por el colegio tras verificar.
    Es la única puerta por la que un padre ve información de un estudiante.
    """

    class Parentesco(models.TextChoices):
        PADRE = "PADRE", "Padre"
        MADRE = "MADRE", "Madre"
        ABUELO = "ABUELO", "Abuelo/a"
        TUTOR = "TUTOR", "Tutor/a legal"
        OTRO = "OTRO", "Otro"

    acudiente = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="vinculos",
        limit_choices_to={"rol": "ACUDIENTE"},
    )
    estudiante = models.ForeignKey(Estudiante, on_delete=models.PROTECT, related_name="vinculos")
    parentesco = models.CharField(max_length=10, choices=Parentesco.choices)
    es_principal = models.BooleanField("acudiente principal", default=False)
    puede_ver_notas = models.BooleanField(default=True)
    activo = models.BooleanField(default=True, help_text="Desactiva el vínculo sin borrar el historial.")
    fecha_inicio = models.DateField(default=timezone.localdate)
    fecha_fin = models.DateField(null=True, blank=True)
    verificado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="vinculos_verificados", editable=False,
    )
    observaciones = models.TextField(
        blank=True, help_text="Ej: documentos revisados, custodia, restricciones indicadas por el colegio."
    )

    class Meta:
        verbose_name = "vínculo acudiente-estudiante"
        verbose_name_plural = "vínculos acudiente-estudiante"
        ordering = ["estudiante", "-es_principal"]
        constraints = [models.UniqueConstraint(fields=["acudiente", "estudiante"], name="vinculo_unico")]

    def clean(self):
        if self.acudiente_id and self.acudiente.rol != "ACUDIENTE":
            raise ValidationError({"acudiente": "El usuario elegido no tiene rol de acudiente."})

    def save(self, *args, **kwargs):
        if not self.activo and not self.fecha_fin:
            self.fecha_fin = timezone.localdate()
        super().save(*args, **kwargs)
        if self.activo and self.estudiante.activo:
            # Un hermanito que entra: la cuenta que se cerró cuando salió el mayor se vuelve a abrir.
            from .salida import reabrir_cuentas
            reabrir_cuentas([self.acudiente_id])

    def __str__(self):
        return f"{self.acudiente} → {self.estudiante} ({self.get_parentesco_display()})"


class ExportacionLog(models.Model):
    """Registro de cada exportación a Excel: quién sacó datos de menores, cuáles y cuándo."""

    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    tipo = models.CharField(max_length=20)
    anio = models.ForeignKey(AnioLectivo, null=True, on_delete=models.SET_NULL, related_name="+")
    periodo = models.ForeignKey(Periodo, null=True, blank=True, on_delete=models.SET_NULL, related_name="+", help_text="Vacío = año escolar completo")
    curso = models.CharField(max_length=60, blank=True, help_text="Vacío = todos los cursos")
    filas = models.PositiveIntegerField()
    fecha = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "registro de exportación"
        verbose_name_plural = "registro de exportaciones"
        ordering = ["-fecha"]

    def __str__(self):
        return f"{self.usuario} · {self.tipo} · {self.fecha:%Y-%m-%d %H:%M}"



# ======================================================================
#  Configuración del colegio (nombre y logo)
# ======================================================================
class ConfiguracionColegio(models.Model):
    """Una sola fila. El administrativo cambia aquí el nombre y el logo que ven todos."""

    nombre = models.CharField(max_length=120, default="COLEGIO LA CASITA DE MALENA")
    lema = models.CharField(max_length=120, blank=True, help_text="Ej: Liderazgo, Amor y Excelencia")
    nit = models.CharField("NIT", max_length=30, blank=True)
    dane = models.CharField("código DANE", max_length=30, blank=True)
    resolucion = models.CharField(
        "resolución de aprobación", max_length=120, blank=True, help_text="Ej: N° 4645 del 06 de julio de 2018"
    )
    direccion = models.CharField("dirección", max_length=150, blank=True)
    ciudad = models.CharField(max_length=80, blank=True, default="Floridablanca, Santander")
    telefono = models.CharField("teléfono", max_length=60, blank=True)
    rector = models.CharField("rector(a)", max_length=120, blank=True, help_text="Firma boletines y certificados.")
    logo_datos = models.BinaryField(null=True, blank=True, editable=False)
    logo_actualizado = models.DateTimeField(null=True, blank=True, editable=False)
    demo_boletines = models.DateTimeField(
        null=True, blank=True, editable=False,
        help_text="Cuándo se reiniciaron las notas y boletines de prueba (reiniciar_boletines). Evita repetirlo.",
    )
    plataforma_vaciada = models.DateTimeField(
        null=True, blank=True, editable=False,
        help_text="Cuándo se borraron los datos de prueba para empezar con datos reales (vaciar_plataforma). "
                  "Evita repetirlo y que la demo se vuelva a cargar.",
    )

    class Meta:
        verbose_name = "configuración del colegio"
        verbose_name_plural = "configuración del colegio"

    @classmethod
    def obtener(cls):
        obj = cls.objects.defer("logo_datos").first()  # no cargamos la imagen en cada petición
        return obj or cls.objects.create()

    @property
    def tiene_logo(self):
        return self.logo_actualizado is not None

    def save(self, *args, **kwargs):
        self.pk = 1  # siempre una sola configuración
        super().save(*args, **kwargs)

    def __str__(self):
        return self.nombre


class FotoEstudiante(models.Model):
    """Foto guardada en la base de datos (privada: solo se sirve a quien tenga permiso)."""

    estudiante = models.OneToOneField(Estudiante, on_delete=models.CASCADE, related_name="foto")
    datos = models.BinaryField()

    def __str__(self):
        return f"Foto de {self.estudiante}"


# ======================================================================
#  Tareas y actividades (calendario)
# ======================================================================
class Tarea(models.Model):
    curso = models.ForeignKey(Curso, on_delete=models.CASCADE, related_name="tareas")
    materia = models.ForeignKey(Materia, on_delete=models.PROTECT, related_name="tareas", verbose_name="propósito")
    titulo = models.CharField(max_length=120)
    descripcion = models.TextField("instrucciones", blank=True)
    fecha_entrega = models.DateField("fecha de entrega")
    creada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+", editable=False
    )
    creada = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "tarea"
        verbose_name_plural = "tareas y actividades"
        ordering = ["fecha_entrega", "materia__nombre"]

    def __str__(self):
        return f"{self.titulo} · {self.materia} · {self.curso} · {self.fecha_entrega:%d/%m/%Y}"


# ======================================================================
#  Observador del estudiante
# ======================================================================
class Observacion(models.Model):
    class Tipo(models.TextChoices):
        POSITIVA = "POSITIVA", "Reconocimiento"
        ACADEMICA = "ACADEMICA", "Académica"
        CONVIVENCIA = "CONVIVENCIA", "Convivencia"
        OTRA = "OTRA", "Otra"

    estudiante = models.ForeignKey(Estudiante, on_delete=models.PROTECT, related_name="observaciones")
    fecha = models.DateField(default=timezone.localdate)
    tipo = models.CharField(max_length=12, choices=Tipo.choices, default=Tipo.ACADEMICA)
    descripcion = models.TextField("qué se observó")
    compromisos = models.TextField("compromisos o acuerdos", blank=True)
    visible_acudiente = models.BooleanField(
        "visible para el acudiente", default=True,
        help_text="Desmárcalo si es una anotación interna que los padres no deben ver todavía.",
    )
    registrada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+", editable=False
    )
    enterado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+", editable=False
    )
    enterado_en = models.DateTimeField(null=True, blank=True, editable=False)

    class Meta:
        verbose_name = "observación"
        verbose_name_plural = "observador"
        ordering = ["-fecha", "-id"]

    def __str__(self):
        return f"{self.estudiante} · {self.get_tipo_display()} · {self.fecha:%d/%m/%Y}"


# ======================================================================
#  Asistencia (solo se guardan las novedades: faltas, excusas, retardos)
# ======================================================================
class Asistencia(models.Model):
    class Estado(models.TextChoices):
        AUSENTE = "AUSENTE", "Inasistencia"
        EXCUSA = "EXCUSA", "Excusa justificada"
        RETARDO = "RETARDO", "Llegada tarde"

    matricula = models.ForeignKey(Matricula, on_delete=models.CASCADE, related_name="asistencias")
    fecha = models.DateField(default=timezone.localdate)
    estado = models.CharField(max_length=8, choices=Estado.choices, default=Estado.AUSENTE)
    observacion = models.CharField("nota", max_length=200, blank=True)
    registrada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+", editable=False
    )

    class Meta:
        verbose_name = "novedad de asistencia"
        verbose_name_plural = "asistencia"
        ordering = ["-fecha"]
        constraints = [models.UniqueConstraint(fields=["matricula", "fecha"], name="asistencia_unica_por_dia")]

    def __str__(self):
        return f"{self.matricula.estudiante} · {self.fecha:%d/%m/%Y} · {self.get_estado_display()}"


# ======================================================================
#  Prematrícula (continuidad para el año siguiente)
# ======================================================================
class Prematricula(models.Model):
    class Decision(models.TextChoices):
        CONTINUA = "CONTINUA", "Continuará en el colegio"
        NO_CONTINUA = "NO_CONTINUA", "No continuará"

    class Estado(models.TextChoices):
        SOLICITADA = "SOLICITADA", "En revisión"
        APROBADA = "APROBADA", "Aprobada"
        RECHAZADA = "RECHAZADA", "No aprobada"

    estudiante = models.ForeignKey(Estudiante, on_delete=models.PROTECT, related_name="prematriculas")
    anio = models.ForeignKey(AnioLectivo, on_delete=models.PROTECT, related_name="prematriculas", verbose_name="año al que aplica")
    decision = models.CharField(max_length=12, choices=Decision.choices)
    grado = models.ForeignKey(Grado, null=True, blank=True, on_delete=models.PROTECT, related_name="+", verbose_name="grado solicitado")
    comentarios = models.TextField("comentarios del acudiente", blank=True)
    solicitada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+", editable=False
    )
    fecha = models.DateTimeField(auto_now_add=True)
    actualizada = models.DateTimeField(auto_now=True)
    estado = models.CharField(max_length=10, choices=Estado.choices, default=Estado.SOLICITADA)
    respuesta = models.TextField("mensaje del colegio", blank=True, help_text="Lo verá el acudiente.")
    curso_asignado = models.ForeignKey(
        Curso, null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
        help_text="Al aprobar, se crea la matrícula en este curso (queda pendiente de documentos).",
    )
    revisada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+", editable=False
    )

    class Meta:
        verbose_name = "prematrícula"
        verbose_name_plural = "prematrículas"
        ordering = ["-fecha"]
        constraints = [models.UniqueConstraint(fields=["estudiante", "anio"], name="prematricula_unica")]

    def __str__(self):
        return f"{self.estudiante} → {self.anio} ({self.get_estado_display()})"


# ======================================================================
#  Propósitos y evidencias de aprendizaje
# ======================================================================
# Resoluciones que cita el boletín (formato actual) en el encabezado.
NORMA_BOLETIN = "Resolución de Funcionamiento No. 17776 de 2000; Resolución No. 4645 de 2018 y Resolución No. 1679 de 2026."
# Va en su propio renglón del encabezado del boletín, sin partirse.
ENTIDAD_BOLETIN = "Secretaría de Educación de Floridablanca"


class EvidenciaGrado(models.Model):
    """
    Evidencia de aprendizaje de un propósito en un grado. Es la que se edita; cada curso del grado (del año activo
    en adelante) recibe su copia en EvidenciaAprendizaje, que es la que se califica y sale en el boletín.
    """

    grado = models.ForeignKey(Grado, on_delete=models.CASCADE, related_name="evidencias")
    materia = models.ForeignKey("Materia", on_delete=models.CASCADE, related_name="evidencias_grado", verbose_name="propósito")
    texto = models.TextField("evidencia de aprendizaje")
    orden = models.PositiveSmallIntegerField(default=0)

    class Meta:
        verbose_name = "evidencia de aprendizaje del grado"
        verbose_name_plural = "evidencias de aprendizaje del grado"
        ordering = ["grado__orden", "materia__orden", "materia__nombre", "orden", "id"]

    def __str__(self):
        return f"{self.grado} · {self.materia}: {self.texto[:80]}"


class EvidenciaAprendizaje(models.Model):
    """
    Lo que se observa de un propósito en un curso durante TODO el año (la misma evidencia en los 4 periodos).
    La crea la administración (rectoría o secretaría); los docentes la califican «Logrado» o «En proceso».
    """

    curso = models.ForeignKey(Curso, on_delete=models.CASCADE, related_name="evidencias")
    materia = models.ForeignKey(Materia, on_delete=models.PROTECT, related_name="evidencias", verbose_name="propósito")
    texto = models.TextField("evidencia de aprendizaje")
    orden = models.PositiveSmallIntegerField(default=0)
    origen = models.ForeignKey(
        EvidenciaGrado, null=True, blank=True, on_delete=models.SET_NULL, related_name="copias", editable=False,
        help_text="La evidencia del grado de la que viene. Los años ya cerrados quedan como estaban.",
    )

    class Meta:
        verbose_name = "evidencia de aprendizaje"
        verbose_name_plural = "evidencias de aprendizaje"
        ordering = ["curso", "materia__orden", "materia__nombre", "orden", "id"]

    def copiar_a(self, curso):
        return EvidenciaAprendizaje.objects.create(curso=curso, materia=self.materia, texto=self.texto, orden=self.orden)

    def __str__(self):
        return f"{self.curso} · {self.materia}: {self.texto[:80]}"


class CalificacionEvidencia(models.Model):
    class Valor(models.TextChoices):
        LOGRADO = "LOGRADO", "Logrado"
        EN_PROCESO = "EN_PROCESO", "En proceso"

    matricula = models.ForeignKey(Matricula, on_delete=models.PROTECT, related_name="calificaciones_evidencia")
    evidencia = models.ForeignKey(EvidenciaAprendizaje, on_delete=models.PROTECT, related_name="calificaciones")
    periodo = models.ForeignKey(Periodo, on_delete=models.PROTECT, related_name="calificaciones_evidencia")
    valor = models.CharField(max_length=10, choices=Valor.choices)
    registrada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+", editable=False
    )
    actualizada = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "calificación de evidencia"
        verbose_name_plural = "calificaciones de evidencias"
        constraints = [models.UniqueConstraint(fields=["matricula", "evidencia", "periodo"], name="calificacion_evidencia_unica")]

    def __str__(self):
        return f"{self.matricula.estudiante} · P{self.periodo.numero} · {self.get_valor_display()}"


class InformePeriodo(models.Model):
    """
    Boletín de un estudiante en un periodo, con su flujo de aprobación:
    el docente lo diligencia y firma → la rectoría/administración lo aprueba y firma → lo ven los acudientes.
    """

    class Estado(models.TextChoices):
        BORRADOR = "BORRADOR", "En diligenciamiento"
        ENVIADO = "ENVIADO", "Firmado por el docente, por aprobar"
        DEVUELTO = "DEVUELTO", "Devuelto al docente"
        APROBADO = "APROBADO", "Aprobado y publicado"

    matricula = models.ForeignKey(Matricula, on_delete=models.PROTECT, related_name="informes")
    periodo = models.ForeignKey(Periodo, on_delete=models.PROTECT, related_name="informes")
    observaciones = models.TextField(blank=True)
    estado = models.CharField(max_length=8, choices=Estado.choices, default=Estado.BORRADOR, db_index=True)
    enviado_por = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                    related_name="+", editable=False, verbose_name="firmado por (docente)")
    enviado_en = models.DateTimeField(null=True, blank=True, editable=False)
    aprobado_por = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                     related_name="+", editable=False, verbose_name="aprobado por")
    aprobado_en = models.DateTimeField(null=True, blank=True, editable=False)
    nota_devolucion = models.TextField("motivo de devolución", blank=True)
    codigo = models.UUIDField("código de verificación", default=uuid.uuid4, unique=True, editable=False)
    actualizado = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "boletín de periodo"
        verbose_name_plural = "boletines de periodo"
        constraints = [models.UniqueConstraint(fields=["matricula", "periodo"], name="informe_unico")]

    @property
    def aprobado(self):
        return self.estado == self.Estado.APROBADO

    def __str__(self):
        return f"{self.matricula.estudiante} · {self.periodo} · {self.get_estado_display()}"
