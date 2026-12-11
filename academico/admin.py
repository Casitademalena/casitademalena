from django import forms
from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied
from django.db.models import Exists, OuterRef, Q
from django.http import HttpResponseRedirect
from django.urls import reverse
from django.utils import timezone
from django.utils.html import format_html

from .imagenes import procesar_foto, procesar_logo, validar_imagen
from .models import (
    AnioLectivo, AsignacionDocente, Asistencia, CalificacionLogro, ConfiguracionColegio, Curso, Estudiante,
    ExportacionLog, FotoEstudiante, Grado, HistorialNota, InformePeriodo, Logro, Materia, Matricula, Nota,
    NotaParcial, Observacion, Periodo, Prematricula, Tarea, Vinculo,
)


def es_admin(user):
    return user.is_superuser or user.rol == "ADMIN"


def _validar_imagen(archivo):
    return validar_imagen(archivo)


# ---------------------------------------------------------------- configuración (logo)
class ConfiguracionForm(forms.ModelForm):
    logo = forms.ImageField(
        required=False, label="Nuevo logo",
        help_text="PNG o JPG. Se ajusta solo. Si tiene fondo transparente (PNG) se ve mejor en el encabezado.",
    )
    quitar_logo = forms.BooleanField(required=False, label="Quitar el logo actual")

    class Meta:
        model = ConfiguracionColegio
        fields = ("nombre", "lema", "nit", "dane", "resolucion", "direccion", "ciudad", "telefono", "rector", "mostrar_puesto")

    def clean_logo(self):
        return _validar_imagen(self.cleaned_data.get("logo"))


@admin.register(ConfiguracionColegio)
class ConfiguracionColegioAdmin(admin.ModelAdmin):
    form = ConfiguracionForm
    readonly_fields = ("vista_logo",)
    fieldsets = (
        ("Identidad del colegio", {"fields": ("nombre", "lema"), "description": "Este nombre aparece en el ingreso, en el encabezado del portal y en los boletines impresos."}),
        ("Datos legales (salen en boletines y certificados)", {"fields": ("nit", "dane", "resolucion", "direccion", "ciudad", "telefono", "rector", "mostrar_puesto")}),
        ("Logo", {"fields": ("vista_logo", "logo", "quitar_logo")}),
    )

    @admin.display(description="Logo actual")
    def vista_logo(self, obj):
        if obj and obj.pk and obj.tiene_logo:
            return format_html('<img src="{}?v={}" alt="Logo" style="max-height:90px;max-width:320px">', reverse("logo"), int(obj.logo_actualizado.timestamp()))
        return "Todavía no hay logo."

    def has_add_permission(self, request):
        return not ConfiguracionColegio.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False

    def changelist_view(self, request, extra_context=None):
        obj = ConfiguracionColegio.obtener()  # una sola configuración: va directo a editarla
        return HttpResponseRedirect(reverse("admin:academico_configuracioncolegio_change", args=[obj.pk]))

    def save_model(self, request, obj, form, change):
        archivo, quitar = form.cleaned_data.get("logo"), form.cleaned_data.get("quitar_logo")
        if archivo:
            obj.logo_datos, obj.logo_actualizado = procesar_logo(archivo), timezone.now()
        elif quitar:
            obj.logo_datos, obj.logo_actualizado = None, None
        super().save_model(request, obj, form, change)


# ---------------------------------------------------------------- estructura
@admin.register(AnioLectivo)
class AnioLectivoAdmin(admin.ModelAdmin):
    list_display = ("nombre", "activo", "prematricula_abierta")
    list_editable = ("prematricula_abierta",)

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        if not change:
            from .gestion import crear_periodos
            crear_periodos(obj)  # cada año nuevo trae sus 4 periodos
            self.message_user(request, "Se crearon los 4 periodos del año. Ajusta sus fechas y días de clase en «Periodos».")


@admin.register(Grado)
class GradoAdmin(admin.ModelAdmin):
    list_display = ("nombre", "orden")


@admin.register(Curso)
class CursoAdmin(admin.ModelAdmin):
    list_display = ("nombre", "grado", "jornada", "anio", "director")
    list_filter = ("anio", "grado")
    search_fields = ("nombre",)


@admin.register(Materia)
class MateriaAdmin(admin.ModelAdmin):
    list_display = ("nombre", "orden", "activa")
    list_editable = ("orden", "activa")
    list_filter = ("activa",)
    search_fields = ("nombre",)


@admin.register(AsignacionDocente)
class AsignacionDocenteAdmin(admin.ModelAdmin):
    list_display = ("docente", "materia", "curso")
    list_filter = ("curso__anio", "curso")
    autocomplete_fields = ("docente",)


@admin.register(Periodo)
class PeriodoAdmin(admin.ModelAdmin):
    list_display = ("nombre", "anio", "numero", "fecha_inicio", "fecha_fin", "dias_clase", "cerrado")
    list_filter = ("anio", "cerrado")
    list_editable = ("cerrado",)
    exclude = ("publicado",)


# ---------------------------------------------------------------- estudiantes (con foto)
class EstudianteForm(forms.ModelForm):
    foto = forms.ImageField(required=False, label="Subir foto", help_text="JPG o PNG. Se recorta en cuadrado automáticamente.")
    quitar_foto = forms.BooleanField(required=False, label="Quitar la foto actual")

    class Meta:
        model = Estudiante
        fields = ("tipo_documento", "documento", "nombres", "apellidos", "fecha_nacimiento", "activo")

    def clean_foto(self):
        return _validar_imagen(self.cleaned_data.get("foto"))


@admin.register(Estudiante)
class EstudianteAdmin(admin.ModelAdmin):
    form = EstudianteForm
    list_display = ("miniatura", "apellidos", "nombres", "documento", "fecha_nacimiento", "activo", "fecha_salida")
    list_display_links = ("apellidos", "nombres")
    list_filter = ("activo",)
    actions = ("accion_egresados",)
    search_fields = ("nombres", "apellidos", "documento")
    readonly_fields = ("vista_foto",)
    fieldsets = (
        ("Datos del estudiante", {"fields": ("tipo_documento", "documento", "nombres", "apellidos", "fecha_nacimiento", "activo")}),
        ("Foto de perfil", {"fields": ("vista_foto", "foto", "quitar_foto"),
                            "description": "Los acudientes vinculados verán esta foto en el círculo de perfil. No tiene enlace público."}),
    )

    def _img(self, obj, lado):
        if obj and obj.pk and obj.tiene_foto:
            return format_html(
                '<img src="{}?v={}" alt="" style="width:{}px;height:{}px;border-radius:50%;object-fit:cover">',
                reverse("foto", args=[obj.pk]), int(obj.foto_actualizada.timestamp()), lado, lado,
            )
        return "—"

    @admin.display(description="Foto")
    def miniatura(self, obj):
        return self._img(obj, 36)

    @admin.display(description="Foto actual")
    def vista_foto(self, obj):
        return self._img(obj, 120) if obj and obj.tiene_foto else "Todavía no tiene foto."

    def save_model(self, request, obj, form, change):
        archivo, quitar = form.cleaned_data.get("foto"), form.cleaned_data.get("quitar_foto")
        if archivo:
            obj.foto_actualizada = timezone.now()
        elif quitar:
            obj.foto_actualizada = None
        cambio_activo = change and "activo" in form.changed_data
        if cambio_activo:
            obj.activo = not obj.activo  # el cambio lo hace salida.py, que también abre o cierra las cuentas
        super().save_model(request, obj, form, change)
        if cambio_activo:
            from . import salida
            if obj.activo:
                salida.marcar_egresados([obj])
            else:
                salida.reactivar(obj)
            obj.refresh_from_db()
        if archivo:
            FotoEstudiante.objects.update_or_create(estudiante=obj, defaults={"datos": procesar_foto(archivo)})
        elif quitar:
            FotoEstudiante.objects.filter(estudiante=obj).delete()

    @admin.action(description="Marcar como egresados (y cerrar las cuentas de sus familias)")
    def accion_egresados(self, request, queryset):
        from .salida import marcar_egresados
        n, cerradas, _ = marcar_egresados(list(queryset))
        self.message_user(request, f"{n} niño(s) marcados como egresados; {len(cerradas)} cuenta(s) de acudientes cerradas.")


@admin.register(Matricula)
class MatriculaAdmin(admin.ModelAdmin):
    list_display = ("estudiante", "curso", "estado", "fecha", "fecha_retiro", "exento_pension")
    list_select_related = ("estudiante", "curso__anio")
    list_filter = ("curso__anio", "curso", "estado", "exento_pension")
    search_fields = ("estudiante__nombres", "estudiante__apellidos", "estudiante__documento")
    autocomplete_fields = ("estudiante",)


@admin.register(Vinculo)
class VinculoAdmin(admin.ModelAdmin):
    list_display = ("acudiente", "estudiante", "parentesco", "es_principal", "puede_ver_notas", "activo", "verificado_por")
    list_filter = ("activo", "parentesco", "puede_ver_notas")
    search_fields = (
        "acudiente__username", "acudiente__first_name", "acudiente__last_name", "acudiente__documento",
        "estudiante__nombres", "estudiante__apellidos", "estudiante__documento",
    )
    autocomplete_fields = ("acudiente", "estudiante")
    readonly_fields = ("verificado_por",)

    def save_model(self, request, obj, form, change):
        obj.verificado_por = request.user  # queda registrado quién hizo la vinculación
        super().save_model(request, obj, form, change)


# ---------------------------------------------------------------- docentes: solo lo suyo
class SoloSusCursosMixin:
    """Los docentes solo ven y editan lo de los cursos y materias que tienen asignados."""

    def _par(self, datos):
        """Devuelve (curso, materia) a partir de los datos limpios del formulario."""
        raise NotImplementedError

    def get_form(self, request, obj=None, **kwargs):
        Form = super().get_form(request, obj, **kwargs)
        user, par = request.user, self._par

        class FormValidado(Form):
            def clean(self):
                datos = super().clean()
                if not es_admin(user):
                    curso, materia = par(datos)
                    if curso and materia and not AsignacionDocente.objects.filter(docente=user, curso=curso, materia=materia).exists():
                        raise forms.ValidationError("No tienes asignada esa materia en ese curso.")
                return datos

        return FormValidado


def _asignado(request, curso_ref, materia_ref):
    return Exists(AsignacionDocente.objects.filter(docente=request.user, curso=OuterRef(curso_ref), materia=OuterRef(materia_ref)))


class HistorialInline(admin.TabularInline):
    model = HistorialNota
    extra = 0
    can_delete = False
    readonly_fields = ("valor_anterior", "valor_nuevo", "usuario", "fecha")

    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(Nota)
class NotaAdmin(SoloSusCursosMixin, admin.ModelAdmin):
    """Notas de periodo = lo que aparece en el módulo Boletines."""

    list_display = ("matricula", "materia", "periodo", "valor", "actualizada")
    list_filter = ("periodo", "materia", "matricula__curso")
    search_fields = ("matricula__estudiante__nombres", "matricula__estudiante__apellidos", "matricula__estudiante__documento")
    inlines = [HistorialInline]

    def _par(self, datos):
        m = datos.get("matricula")
        return (m.curso if m else None), datos.get("materia")

    def get_queryset(self, request):
        qs = super().get_queryset(request).select_related("matricula__estudiante", "matricula__curso", "materia", "periodo")
        return qs if es_admin(request.user) else qs.filter(_asignado(request, "matricula__curso", "materia"))

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if not es_admin(request.user):
            if db_field.name == "periodo":
                kwargs["queryset"] = Periodo.objects.filter(cerrado=False)
            elif db_field.name == "materia":
                kwargs["queryset"] = Materia.objects.filter(asignaciones__docente=request.user).distinct()
            elif db_field.name == "matricula":
                kwargs["queryset"] = Matricula.objects.filter(curso__asignaciones__docente=request.user, estado="ACTIVA").distinct()
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    # Los docentes solo consultan aquí: valoran desde el panel (por logros y con el flujo de firma/aprobación).
    def has_add_permission(self, request):
        return es_admin(request.user) and super().has_add_permission(request)

    def has_change_permission(self, request, obj=None):
        return es_admin(request.user) and super().has_change_permission(request, obj)

    def has_delete_permission(self, request, obj=None):
        return request.user.is_superuser  # conserva la trazabilidad

    def save_model(self, request, obj, form, change):
        if not es_admin(request.user) and obj.periodo.cerrado:
            raise PermissionDenied
        obj._usuario = request.user
        super().save_model(request, obj, form, change)


@admin.register(NotaParcial)
class NotaParcialAdmin(SoloSusCursosMixin, admin.ModelAdmin):
    list_display = ("matricula", "materia", "tipo", "titulo", "valor", "fecha", "periodo")
    list_filter = ("periodo", "tipo", "materia", "matricula__curso")
    search_fields = ("matricula__estudiante__nombres", "matricula__estudiante__apellidos", "titulo")
    date_hierarchy = "fecha"

    def _par(self, datos):
        m = datos.get("matricula")
        return (m.curso if m else None), datos.get("materia")

    def get_queryset(self, request):
        qs = super().get_queryset(request).select_related("matricula__estudiante", "matricula__curso", "materia", "periodo")
        return qs if es_admin(request.user) else qs.filter(_asignado(request, "matricula__curso", "materia"))

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if not es_admin(request.user):
            if db_field.name == "periodo":
                kwargs["queryset"] = Periodo.objects.filter(cerrado=False)
            elif db_field.name == "materia":
                kwargs["queryset"] = Materia.objects.filter(asignaciones__docente=request.user).distinct()
            elif db_field.name == "matricula":
                kwargs["queryset"] = Matricula.objects.filter(curso__asignaciones__docente=request.user, estado="ACTIVA").distinct()
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    def save_model(self, request, obj, form, change):
        if not change:
            obj.registrada_por = request.user
        super().save_model(request, obj, form, change)


@admin.register(Tarea)
class TareaAdmin(SoloSusCursosMixin, admin.ModelAdmin):
    list_display = ("titulo", "materia", "curso", "fecha_entrega")
    list_filter = ("curso", "materia")
    search_fields = ("titulo", "descripcion")
    date_hierarchy = "fecha_entrega"

    def _par(self, datos):
        return datos.get("curso"), datos.get("materia")

    def get_queryset(self, request):
        qs = super().get_queryset(request).select_related("curso", "materia")
        return qs if es_admin(request.user) else qs.filter(_asignado(request, "curso", "materia"))

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if not es_admin(request.user):
            if db_field.name == "curso":
                kwargs["queryset"] = Curso.objects.filter(asignaciones__docente=request.user, anio__activo=True).distinct()
            elif db_field.name == "materia":
                kwargs["queryset"] = Materia.objects.filter(asignaciones__docente=request.user).distinct()
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    def save_model(self, request, obj, form, change):
        if not change:
            obj.creada_por = request.user
        super().save_model(request, obj, form, change)


@admin.register(Observacion)
class ObservacionAdmin(admin.ModelAdmin):
    list_display = ("estudiante", "tipo", "fecha", "registrada_por", "visible_acudiente", "enterado_en")
    list_filter = ("tipo", "visible_acudiente", "fecha")
    search_fields = ("estudiante__nombres", "estudiante__apellidos", "descripcion")
    date_hierarchy = "fecha"

    def get_queryset(self, request):
        qs = super().get_queryset(request).select_related("estudiante", "registrada_por")
        return qs if es_admin(request.user) else qs.filter(registrada_por=request.user)  # el docente ve lo que él registró

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "estudiante" and not es_admin(request.user):
            u = request.user
            kwargs["queryset"] = Estudiante.objects.filter(
                Q(matriculas__curso__asignaciones__docente=u) | Q(matriculas__curso__director=u),
                matriculas__estado="ACTIVA", matriculas__curso__anio__activo=True,
            ).distinct()
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    def get_readonly_fields(self, request, obj=None):
        return ("enterado_por", "enterado_en") if obj else ()

    def save_model(self, request, obj, form, change):
        if not change:
            obj.registrada_por = request.user
        super().save_model(request, obj, form, change)


@admin.register(Asistencia)
class AsistenciaAdmin(admin.ModelAdmin):
    list_display = ("matricula", "fecha", "estado", "observacion")
    list_filter = ("estado", "fecha", "matricula__curso")
    search_fields = ("matricula__estudiante__nombres", "matricula__estudiante__apellidos")
    date_hierarchy = "fecha"


# ---------------------------------------------------------------- prematrícula
@admin.register(Prematricula)
class PrematriculaAdmin(admin.ModelAdmin):
    list_display = ("estudiante", "anio", "decision", "grado", "estado", "fecha")
    list_filter = ("anio", "estado", "decision", "grado")
    search_fields = ("estudiante__nombres", "estudiante__apellidos", "estudiante__documento")
    readonly_fields = ("estudiante", "anio", "decision", "grado", "comentarios", "solicitada_por", "fecha", "revisada_por")
    fieldsets = (
        ("Solicitud del acudiente", {"fields": ("estudiante", "anio", "decision", "grado", "comentarios", "solicitada_por", "fecha")}),
        ("Respuesta del colegio", {"fields": ("estado", "respuesta", "curso_asignado", "revisada_por"),
                                   "description": "Al marcar «Aprobada» con un curso asignado, se crea la matrícula pendiente de documentos."}),
    )
    actions = ["aprobar", "rechazar"]

    def has_add_permission(self, request):
        return False

    def _aplicar(self, request, obj):
        obj.revisada_por = request.user
        if obj.estado == Prematricula.Estado.APROBADA and obj.curso_asignado:
            Matricula.objects.get_or_create(
                estudiante=obj.estudiante, curso=obj.curso_asignado,
                defaults={"estado": Matricula.Estado.PENDIENTE, "observaciones": "Creada desde prematrícula."},
            )

    def save_model(self, request, obj, form, change):
        self._aplicar(request, obj)
        super().save_model(request, obj, form, change)

    @admin.action(description="Aprobar las prematrículas seleccionadas")
    def aprobar(self, request, queryset):
        n = 0
        for p in queryset.filter(estado=Prematricula.Estado.SOLICITADA):
            p.estado = Prematricula.Estado.APROBADA
            self._aplicar(request, p)
            p.save()
            n += 1
        self.message_user(request, f"{n} prematrícula(s) aprobada(s). Para crear la matrícula, asigna un curso en cada una.", messages.SUCCESS)

    @admin.action(description="Marcar como no aprobadas las seleccionadas")
    def rechazar(self, request, queryset):
        n = queryset.filter(estado=Prematricula.Estado.SOLICITADA).update(estado=Prematricula.Estado.RECHAZADA, revisada_por=request.user)
        self.message_user(request, f"{n} prematrícula(s) marcada(s) como no aprobadas. Escribe el motivo en cada una para que el padre lo vea.", messages.WARNING)


# ---------------------------------------------------------------- auditoría
@admin.register(HistorialNota)
class HistorialNotaAdmin(admin.ModelAdmin):
    list_display = ("nota", "valor_anterior", "valor_nuevo", "usuario", "fecha")
    list_filter = ("fecha",)
    search_fields = ("nota__matricula__estudiante__apellidos", "usuario__username")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(ExportacionLog)
class ExportacionLogAdmin(admin.ModelAdmin):
    """Solo lectura: auditoría de quién exportó datos."""

    list_display = ("fecha", "usuario", "tipo", "anio", "periodo", "curso", "filas")
    list_filter = ("tipo", "fecha")
    readonly_fields = ("usuario", "tipo", "anio", "periodo", "curso", "filas", "fecha")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


# ---------------------------------------------------------------- boletín descriptivo
@admin.register(Logro)
class LogroAdmin(admin.ModelAdmin):
    """El trabajo diario se hace en Panel → Boletines → curso → Logros. Aquí, consulta y ajustes masivos."""

    list_display = ("texto", "materia", "curso", "porcentaje", "orden")
    list_select_related = ("materia", "curso__anio")
    list_filter = ("curso__anio", "curso", "materia")
    search_fields = ("texto",)

    # Solo administración. Los docentes trabajan desde el panel, que respeta sus cursos y el flujo de aprobación.
    def has_module_permission(self, request):
        return es_admin(request.user)

    def has_view_permission(self, request, obj=None):
        return es_admin(request.user)

    def has_add_permission(self, request):
        return es_admin(request.user)

    def has_change_permission(self, request, obj=None):
        return es_admin(request.user)

    def has_delete_permission(self, request, obj=None):
        return es_admin(request.user)


@admin.register(CalificacionLogro)
class CalificacionLogroAdmin(admin.ModelAdmin):
    list_display = ("matricula", "logro", "periodo", "valor", "actualizada", "registrada_por")
    list_select_related = ("matricula__estudiante", "matricula__curso__anio", "logro__curso__anio", "logro__materia", "periodo__anio", "registrada_por")
    list_filter = ("periodo", "logro__materia", "matricula__curso")
    search_fields = ("matricula__estudiante__nombres", "matricula__estudiante__apellidos")
    readonly_fields = ("registrada_por",)

    # Solo administración. Los docentes trabajan desde el panel, que respeta sus cursos y el flujo de aprobación.
    def has_module_permission(self, request):
        return es_admin(request.user)

    def has_view_permission(self, request, obj=None):
        return es_admin(request.user)

    def has_add_permission(self, request):
        return es_admin(request.user)

    def has_change_permission(self, request, obj=None):
        return es_admin(request.user)

    def has_delete_permission(self, request, obj=None):
        return es_admin(request.user)


@admin.register(InformePeriodo)
class InformePeriodoAdmin(admin.ModelAdmin):
    list_display = ("matricula", "periodo", "estado", "enviado_por", "aprobado_por", "actualizado")
    list_select_related = ("matricula__estudiante", "matricula__curso__anio", "periodo__anio", "enviado_por", "aprobado_por")
    list_filter = ("estado", "periodo", "matricula__curso")
    search_fields = ("matricula__estudiante__nombres", "matricula__estudiante__apellidos")
    readonly_fields = ("codigo", "enviado_por", "enviado_en", "aprobado_por", "aprobado_en")

    # Solo administración. Los docentes trabajan desde el panel, que respeta sus cursos y el flujo de aprobación.
    def has_module_permission(self, request):
        return es_admin(request.user)

    def has_view_permission(self, request, obj=None):
        return es_admin(request.user)

    def has_add_permission(self, request):
        return es_admin(request.user)

    def has_change_permission(self, request, obj=None):
        return es_admin(request.user)

    def has_delete_permission(self, request, obj=None):
        return es_admin(request.user)
