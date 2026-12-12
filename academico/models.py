from decimal import ROUND_HALF_UP, Decimal
import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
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
    """Nivel (Párvulos, Prejardín, Jardín, Transición). Define los logros y sugiere el grado siguiente."""

    nombre = models.CharField(max_length=40, unique=True, help_text="Ej: Transición")
    orden = models.PositiveSmallIntegerField(help_text="1 = primero, 2 = segundo... Define cuál es el grado siguiente.")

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
        help_text="Necesario para los logros del boletín.",
    )
    jornada = models.CharField(max_length=6, choices=Jornada.choices, default=Jornada.MANANA)
    sede = models.CharField(max_length=40, default="Sede A")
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

    nombre = models.CharField(max_length=80, unique=True)
    orden = models.PositiveSmallIntegerField(default=0, help_text="Orden en que aparece en el boletín.")
    activa = models.BooleanField(
        default=True, help_text="Desmárcala para ocultarla al asignar docentes (no borra notas antiguas)."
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


# Escala de valoración del colegio (la misma del boletín impreso).
# (desde, nombre, letra). Ajústala aquí si el SIEE cambia.
ESCALA = [
    (Decimal("97"), "Excelente", "A+"),
    (Decimal("90"), "Sobresaliente", "A"),
    (Decimal("80"), "Bueno", "B"),
    (Decimal("65"), "Aceptable", "C"),
    (Decimal("0"), "Deficiente", "D"),
]
VALOR_MIN, VALOR_MAX = Decimal("0"), Decimal("100")


def _nivel(valor):
    if valor is None:
        return None
    valor = Decimal(valor)
    for desde, nombre, letra in ESCALA:
        if valor >= desde:
            return nombre, letra
    return ESCALA[-1][1], ESCALA[-1][2]


def desempeno(valor):
    """Nombre del desempeño: Excelente, Sobresaliente, Bueno, Aceptable o Deficiente."""
    n = _nivel(valor)
    return n[0] if n else ""


def letra(valor):
    """Letra del desempeño: A+, A, B, C o D."""
    n = _nivel(valor)
    return n[1] if n else ""


def texto_escala():
    partes, tope = [], None
    for desde, nombre, _ in ESCALA:
        hasta = "100" if tope is None else f"{tope - Decimal('0.01')}"
        partes.append(f"{nombre} ({desde} - {hasta})")
        tope = desde
    return " - ".join(partes)


VALIDADORES_VALOR = [MinValueValidator(VALOR_MIN), MaxValueValidator(VALOR_MAX)]


class Nota(models.Model):
    """
    FORMATO ANTERIOR del boletín (dimensiones con valoración de 0 a 100). Ya no se crean notas nuevas: se conservan
    para que los boletines ya emitidos se sigan viendo e imprimiendo tal como salieron.
    """

    matricula = models.ForeignKey(Matricula, on_delete=models.PROTECT, related_name="notas")
    materia = models.ForeignKey(Materia, on_delete=models.PROTECT, related_name="notas")
    periodo = models.ForeignKey(Periodo, on_delete=models.PROTECT, related_name="notas")
    valor = models.DecimalField(
        max_digits=5, decimal_places=2, validators=VALIDADORES_VALOR,
        help_text="De 0 a 100. Si la dimensión tiene logros, se calcula sola con el promedio ponderado.",
    )
    observacion = models.TextField("observación", blank=True)
    actualizada = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "valoración numérica (formato anterior)"
        verbose_name_plural = "valoraciones numéricas (formato anterior)"
        ordering = ["periodo", "materia"]
        constraints = [models.UniqueConstraint(fields=["matricula", "materia", "periodo"], name="nota_unica")]

    @property
    def desempeno(self):
        return desempeno(self.valor)

    @property
    def letra(self):
        return letra(self.valor)

    def clean(self):
        if self.matricula_id and self.periodo_id and self.matricula.curso.anio_id != self.periodo.anio_id:
            raise ValidationError("El periodo no corresponde al año lectivo de la matrícula.")

    @classmethod
    def recalcular(cls, matricula, materia, periodo, usuario=None):
        """Valor de la dimensión = promedio ponderado de los logros calificados. Devuelve la nota o None."""
        calif = list(
            CalificacionLogro.objects.filter(matricula=matricula, logro__materia=materia, periodo=periodo)
            .select_related("logro")
        )
        if not calif:
            cls.objects.filter(matricula=matricula, materia=materia, periodo=periodo).delete()
            return None
        peso = sum(c.logro.porcentaje for c in calif)
        if peso:
            valor = sum(c.valor * c.logro.porcentaje for c in calif) / peso
        else:
            valor = sum(c.valor for c in calif) / len(calif)
        valor = valor.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        nota = cls.objects.filter(matricula=matricula, materia=materia, periodo=periodo).first() or cls(
            matricula=matricula, materia=materia, periodo=periodo
        )
        if nota.pk and nota.valor == valor:
            return nota
        nota.valor = valor
        nota._usuario = usuario
        nota.save()
        return nota

    def save(self, *args, **kwargs):
        """Guarda y deja huella en el historial cada vez que el valor cambia."""
        usuario = getattr(self, "_usuario", None)
        anterior = None
        if self.pk:
            anterior = Nota.objects.filter(pk=self.pk).values_list("valor", flat=True).first()
        super().save(*args, **kwargs)
        if anterior is None or anterior != self.valor:
            HistorialNota.objects.create(
                nota=self, valor_anterior=anterior, valor_nuevo=self.valor, usuario=usuario
            )

    def __str__(self):
        return f"{self.matricula.estudiante} · {self.materia} · {self.periodo.numero}: {self.valor}"


class HistorialNota(models.Model):
    """Registro inmutable de cada cambio de nota: quién, cuándo, de qué a qué."""

    nota = models.ForeignKey(Nota, on_delete=models.PROTECT, related_name="historial")
    valor_anterior = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    valor_nuevo = models.DecimalField(max_digits=5, decimal_places=2)
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    fecha = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "historial de nota"
        verbose_name_plural = "historial de notas"
        ordering = ["-fecha"]

    def __str__(self):
        return f"{self.nota_id}: {self.valor_anterior} → {self.valor_nuevo}"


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
    mostrar_puesto = models.BooleanField(
        "mostrar puesto en el curso", default=False, help_text="Si se marca, el boletín indica el puesto del estudiante."
    )
    logo_datos = models.BinaryField(null=True, blank=True, editable=False)
    logo_actualizado = models.DateTimeField(null=True, blank=True, editable=False)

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
#  Notas parciales
# ======================================================================
class NotaParcial(models.Model):
    """
    RETIRADO: el módulo de notas parciales ya no existe en la plataforma. La tabla se conserva (no se ve en
    ninguna pantalla) para no borrar datos sin aviso; sigue entrando en la copia de seguridad.
    """

    class Tipo(models.TextChoices):
        ACTIVIDAD = "ACTIVIDAD", "Actividad"
        EVALUACION = "EVALUACION", "Evaluación"
        TRABAJO = "TRABAJO", "Trabajo"
        QUIZ = "QUIZ", "Quiz"
        INVESTIGACION = "INVESTIGACION", "Investigación"
        CLASE_VIRTUAL = "CLASE_VIRTUAL", "Clase virtual"
        PREGUNTA = "PREGUNTA", "Pregunta"
        TALLER = "TALLER", "Taller"

    matricula = models.ForeignKey(Matricula, on_delete=models.PROTECT, related_name="parciales")
    materia = models.ForeignKey(Materia, on_delete=models.PROTECT, related_name="parciales")
    periodo = models.ForeignKey(Periodo, on_delete=models.PROTECT, related_name="parciales")
    tipo = models.CharField(max_length=15, choices=Tipo.choices, default=Tipo.ACTIVIDAD)
    titulo = models.CharField("descripción corta", max_length=120, blank=True, help_text="Ej: Taller de fracciones")
    fecha = models.DateField(default=timezone.localdate)
    valor = models.DecimalField(max_digits=5, decimal_places=2, validators=VALIDADORES_VALOR, help_text="De 0 a 100")
    observacion = models.CharField("comentario", max_length=250, blank=True)
    registrada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+", editable=False
    )
    creada = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "nota parcial"
        verbose_name_plural = "notas parciales"
        ordering = ["-fecha", "-id"]

    @property
    def desempeno(self):
        return desempeno(self.valor)

    def clean(self):
        if self.matricula_id and self.periodo_id and self.matricula.curso.anio_id != self.periodo.anio_id:
            raise ValidationError("El periodo no corresponde al año lectivo de la matrícula.")

    def __str__(self):
        return f"{self.matricula.estudiante} · {self.materia} · {self.get_tipo_display()}: {self.valor}"


# ======================================================================
#  Tareas y actividades (calendario)
# ======================================================================
class Tarea(models.Model):
    curso = models.ForeignKey(Curso, on_delete=models.CASCADE, related_name="tareas")
    materia = models.ForeignKey(Materia, on_delete=models.PROTECT, related_name="tareas")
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
#  Logros del boletín descriptivo
# ======================================================================
class Logro(models.Model):
    """
    FORMATO ANTERIOR (reemplazado por EvidenciaAprendizaje). Se conserva solo para mostrar los boletines ya emitidos.
    Lo que se evalúa en una dimensión de un curso durante TODO el año (el mismo logro en los 4 periodos).
    Cada logro tiene un porcentaje y una descripción sugerida por nivel de desempeño.
    Se copian de un curso a otro o al año siguiente.
    """

    curso = models.ForeignKey(Curso, on_delete=models.CASCADE, related_name="logros")
    materia = models.ForeignKey(Materia, on_delete=models.PROTECT, related_name="logros", verbose_name="dimensión o área")
    texto = models.CharField("logro", max_length=255)
    porcentaje = models.DecimalField(
        max_digits=5, decimal_places=2, default=Decimal("20"),
        validators=[MinValueValidator(Decimal("0")), MaxValueValidator(Decimal("100"))],
    )
    orden = models.PositiveSmallIntegerField(default=0)
    desc_excelente = models.TextField("descripción si es Excelente", blank=True)
    desc_sobresaliente = models.TextField("descripción si es Sobresaliente", blank=True)
    desc_bueno = models.TextField("descripción si es Bueno", blank=True)
    desc_aceptable = models.TextField("descripción si es Aceptable", blank=True)
    desc_deficiente = models.TextField("descripción si es Deficiente", blank=True)

    CAMPOS_COPIA = ("texto", "porcentaje", "orden", "desc_excelente", "desc_sobresaliente", "desc_bueno",
                    "desc_aceptable", "desc_deficiente")

    class Meta:
        verbose_name = "logro (formato anterior)"
        verbose_name_plural = "logros (formato anterior)"
        ordering = ["curso", "materia", "orden", "id"]

    def descripcion_sugerida(self, valor):
        nombre = desempeno(valor)
        campo = {
            "Excelente": self.desc_excelente, "Sobresaliente": self.desc_sobresaliente, "Bueno": self.desc_bueno,
            "Aceptable": self.desc_aceptable, "Deficiente": self.desc_deficiente,
        }.get(nombre, "")
        # Si no hay texto para ese nivel, usa el más cercano que exista.
        return campo or self.desc_excelente or self.desc_sobresaliente or self.desc_bueno or ""

    def copiar_a(self, curso):
        return Logro.objects.create(curso=curso, materia=self.materia, **{c: getattr(self, c) for c in self.CAMPOS_COPIA})

    def __str__(self):
        return f"{self.curso} · {self.materia}: {self.texto}"


class CalificacionLogro(models.Model):
    matricula = models.ForeignKey(Matricula, on_delete=models.PROTECT, related_name="calificaciones")
    logro = models.ForeignKey(Logro, on_delete=models.PROTECT, related_name="calificaciones")
    periodo = models.ForeignKey(Periodo, on_delete=models.PROTECT, related_name="calificaciones")
    valor = models.DecimalField(max_digits=5, decimal_places=2, validators=VALIDADORES_VALOR)
    descripcion = models.TextField("descripción", blank=True)
    registrada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+", editable=False
    )
    actualizada = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "calificación de logro (formato anterior)"
        verbose_name_plural = "calificaciones de logros (formato anterior)"
        constraints = [models.UniqueConstraint(fields=["matricula", "logro", "periodo"], name="calificacion_logro_periodo_unica")]

    @property
    def desempeno(self):
        return desempeno(self.valor)

    def __str__(self):
        return f"{self.matricula.estudiante} · {self.logro.texto} · P{self.periodo.numero}: {self.valor}"


# ======================================================================
#  Propósitos y evidencias de aprendizaje
# ======================================================================
# Resoluciones que cita el boletín (formato actual) en el encabezado.
NORMA_BOLETIN = (
    "Resolución de Funcionamiento No. N. 17776 de 2000; Resolución No. 4645 de 2018 y Resolución No. 1679 de 2026. Secretaría de Educación de Floridablanca"
)


class EvidenciaAprendizaje(models.Model):
    """
    Lo que se observa de un propósito en un curso durante TODO el año (la misma evidencia en los 4 periodos).
    La crea la administración (rectoría o secretaría); los docentes la califican «Logrado» o «En proceso».
    """

    curso = models.ForeignKey(Curso, on_delete=models.CASCADE, related_name="evidencias")
    materia = models.ForeignKey(Materia, on_delete=models.PROTECT, related_name="evidencias", verbose_name="propósito")
    texto = models.TextField("evidencia de aprendizaje")
    orden = models.PositiveSmallIntegerField(default=0)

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
