from django import forms
from django.contrib import admin, messages
from django.db.models import Exists, OuterRef, Q
from django.http import HttpResponseRedirect
from django.urls import reverse
from django.utils import timezone
from django.utils.html import format_html, format_html_join
from django.utils.safestring import mark_safe

from .imagenes import procesar_foto, procesar_logo, validar_imagen
from .propositos import sincronizar_curso, sincronizar_grados
from .models import (
    AnioLectivo, AsignacionDocente, Asistencia, CalificacionEvidencia, ConfiguracionColegio, Curso, Estudiante,
    EvidenciaAprendizaje, EvidenciaGrado, ExportacionLog, FotoEstudiante, Grado, InformePeriodo, Materia, Matricula, Observacion,
    Periodo, Prematricula, Tarea, Vinculo,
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
        fields = ("nombre", "lema", "nit", "dane", "resolucion", "direccion", "ciudad", "telefono", "rector")

    def clean_logo(self):
        return _validar_imagen(self.cleaned_data.get("logo"))


@admin.register(ConfiguracionColegio)
class ConfiguracionColegioAdmin(admin.ModelAdmin):
    form = ConfiguracionForm
    readonly_fields = ("vista_logo",)
    fieldsets = (
        ("Identidad del colegio", {"fields": ("nombre", "lema"), "description": "Este nombre aparece en el ingreso, en el encabezado del portal y en los boletines impresos."}),
        ("Datos legales (salen en boletines y certificados)", {"fields": ("nit", "dane", "resolucion", "direccion", "ciudad", "telefono", "rector")}),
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


# ---------------------------------------------------------------- propósitos por grado
def _avisar(admin_obj, request, avisos):
    for texto in avisos:
        admin_obj.message_user(request, texto, messages.WARNING)


class SoloAdminInline(admin.TabularInline):
    def has_view_permission(self, request, obj=None):
        return es_admin(request.user)

    def has_add_permission(self, request, obj=None):
        return es_admin(request.user)

    def has_change_permission(self, request, obj=None):
        return es_admin(request.user)

    def has_delete_permission(self, request, obj=None):
        return es_admin(request.user)


class EvidenciasGradoFormSet(forms.BaseInlineFormSet):
    def clean(self):
        super().clean()
        for f in self.deleted_forms:
            if f.instance.pk and CalificacionEvidencia.objects.filter(evidencia__origen=f.instance).exists():
                raise forms.ValidationError(
                    f"«{f.instance.texto[:60]}» ya está calificada en un curso y no se puede borrar: el boletín la necesita.")


class EvidenciasGradoInline(SoloAdminInline):
    model = EvidenciaGrado
    formset = EvidenciasGradoFormSet
    extra = 3
    verbose_name = "evidencia de aprendizaje"

    def formfield_for_dbfield(self, db_field, request, **kwargs):
        if db_field.name == "texto":
            kwargs["widget"] = forms.Textarea(attrs={"rows": 2, "cols": 55})
        campo = super().formfield_for_dbfield(db_field, request, **kwargs)
        if db_field.name in ("materia", "grado") and campo is not None:
            # Sin los botones de editar/añadir/ver al lado: la tabla queda angosta y clara.
            campo.widget = getattr(campo.widget, "widget", campo.widget)
            campo.widget.attrs["style"] = "max-width: 22em"
        return campo


class EvidenciasDelGradoInline(EvidenciasGradoInline):
    fields = ("materia", "texto", "orden")
    verbose_name_plural = "Evidencias de aprendizaje del grado (cada una pertenece a un propósito)"

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "materia":
            kwargs["queryset"] = Materia.objects.filter(activa=True)
        return super().formfield_for_foreignkey(db_field, request, **kwargs)


class GradoForm(forms.ModelForm):
    class Meta:
        model = Grado
        fields = ("nombre", "orden", "propositos")
        widgets = {"propositos": forms.CheckboxSelectMultiple}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        actuales = list(self.instance.propositos.values_list("pk", flat=True)) if self.instance.pk else []
        self.fields["propositos"].queryset = Materia.objects.filter(Q(activa=True) | Q(pk__in=actuales))
        self.fields["propositos"].help_text = ("Marca los propósitos que se evalúan en este grado. Todos los cursos del grado "
                                               "los llevan, con las evidencias de la tabla de abajo.")


@admin.register(Grado)
class GradoAdmin(admin.ModelAdmin):
    """En el grado se ve y se edita qué propósitos y evidencias tiene. Sus cursos los heredan."""

    form = GradoForm
    list_display = ("nombre", "orden", "lista_propositos", "total_evidencias")
    fieldsets = (
        (None, {"fields": ("nombre", "orden")}),
        ("Propósitos del grado", {"fields": ("propositos",)}),
    )
    inlines = [EvidenciasDelGradoInline]

    def get_queryset(self, request):
        return super().get_queryset(request).prefetch_related("propositos", "evidencias")

    @admin.display(description="propósitos")
    def lista_propositos(self, obj):
        return format_html_join(mark_safe("<br>"), "{}", ((p.nombre,) for p in obj.propositos.all())) or "—"

    @admin.display(description="evidencias")
    def total_evidencias(self, obj):
        return len(obj.evidencias.all())

    def save_related(self, request, form, formsets, change):
        super().save_related(request, form, formsets, change)
        grado = form.instance
        # Una evidencia escrita para un propósito que no estaba marcado lo agrega al grado.
        grado.propositos.add(*set(grado.evidencias.values_list("materia_id", flat=True)))
        _avisar(self, request, sincronizar_grados([grado]))


class CursoForm(forms.ModelForm):
    class Meta:
        model = Curso
        fields = ("anio", "nombre", "grado", "jornada", "sede", "director")


@admin.register(Curso)
class CursoAdmin(admin.ModelAdmin):
    """Los propósitos del curso son los de su grado: se editan en Grados o en Propósitos, no aquí."""

    form = CursoForm
    list_display = ("nombre", "grado", "jornada", "anio", "director")
    list_filter = ("anio", "grado")
    search_fields = ("nombre",)

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        _avisar(self, request, sincronizar_curso(obj))


class PropositoForm(forms.ModelForm):
    """Un propósito se crea aquí y se asigna a grados: todos los cursos de esos grados lo llevan."""

    grados = forms.ModelMultipleChoiceField(
        queryset=Grado.objects.all(), required=False, widget=forms.CheckboxSelectMultiple, label="Grados donde se evalúa",
        help_text="Todos los cursos de cada grado marcado llevan este propósito. Sus evidencias de aprendizaje se escriben "
                  "en la tabla de abajo, una por grado.",
    )

    class Meta:
        model = Materia
        fields = ("nombre", "orden", "activa")
        widgets = {"nombre": forms.Textarea(attrs={"rows": 3, "cols": 80})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk:
            self.fields["grados"].initial = list(self.instance.grados.values_list("pk", flat=True))


class EvidenciasDelPropositoInline(EvidenciasGradoInline):
    fields = ("grado", "texto", "orden")
    verbose_name_plural = "Evidencias de aprendizaje de este propósito (por grado)"


@admin.register(Materia)
class MateriaAdmin(admin.ModelAdmin):
    """En la escuela se llaman «propósitos». Se crean aquí con sus evidencias y se asignan a grados."""

    form = PropositoForm
    list_display = ("nombre", "orden", "activa", "lista_grados", "total_evidencias")
    list_editable = ("orden", "activa")
    list_filter = ("activa", "grados")
    search_fields = ("nombre",)
    fieldsets = (
        ("Propósito", {"fields": ("nombre", "orden", "activa")}),
        ("Grados", {"fields": ("grados",)}),
    )
    inlines = [EvidenciasDelPropositoInline]
    change_list_template = "admin/academico/materia/change_list.html"

    def get_urls(self):
        from django.urls import path
        propias = [
            path("importar/", self.admin_site.admin_view(self.importar), name="academico_materia_importar"),
            path("plantilla/", self.admin_site.admin_view(self.plantilla), name="academico_materia_plantilla"),
        ]
        return propias + super().get_urls()

    def plantilla(self, request):
        from django.core.exceptions import PermissionDenied
        from django.http import HttpResponse
        from . import importar
        if not es_admin(request.user):
            raise PermissionDenied
        r = HttpResponse(importar.plantilla(),
                         content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        r["Content-Disposition"] = 'attachment; filename="plantilla_propositos_evidencias.xlsx"'
        return r

    def importar(self, request):
        """Subir el Excel → vista previa con errores → confirmar. Nada se guarda hasta confirmar."""
        from django.core.exceptions import PermissionDenied
        from django.shortcuts import redirect, render
        from . import importar
        if not es_admin(request.user):
            raise PermissionDenied
        ctx = {**self.admin_site.each_context(request), "opts": self.model._meta, "title": "Importar propósitos y evidencias desde Excel"}
        if request.method == "POST" and request.POST.get("accion") == "confirmar":
            resultado = request.session.pop("importar_propositos", None)
            if not resultado:
                self.message_user(request, "La vista previa venció. Sube el archivo otra vez.", messages.ERROR)
                return redirect("admin:academico_materia_importar")
            try:
                creadas, nuevos, avisos = importar.guardar(resultado)
            except ValueError as e:
                self.message_user(request, str(e), messages.ERROR)
                return redirect("admin:academico_materia_importar")
            _avisar(self, request, avisos)
            self.message_user(request, f"Importación lista: {creadas} evidencia(s) nueva(s) y {nuevos} propósito(s) nuevo(s). "
                                       "Los cursos de esos grados ya los tienen.")
            return redirect("admin:academico_grado_changelist")
        if request.method == "POST":
            archivo = request.FILES.get("archivo")
            if not archivo:
                ctx["error"] = "Elige el archivo de Excel."
            elif archivo.size > 5 * 1024 * 1024:
                ctx["error"] = "El archivo pesa más de 5 MB."
            else:
                try:
                    resultado = importar.leer(archivo)
                except ValueError as e:
                    ctx["error"] = str(e)
                else:
                    request.session["importar_propositos"] = resultado
                    ctx.update(resultado=resultado, nombre_archivo=archivo.name)
        return render(request, "admin/academico/materia/importar.html", ctx)

    def get_queryset(self, request):
        return super().get_queryset(request).prefetch_related("grados", "evidencias_grado")

    @admin.display(description="grados")
    def lista_grados(self, obj):
        return ", ".join(g.nombre for g in obj.grados.all()) or "—"

    @admin.display(description="evidencias")
    def total_evidencias(self, obj):
        return len(obj.evidencias_grado.all())

    def save_related(self, request, form, formsets, change):
        materia = form.instance
        antes = set(materia.grados.all()) if change else set()
        super().save_related(request, form, formsets, change)
        grados = set(form.cleaned_data.get("grados") or [])
        # Una evidencia escrita para un grado que no estaba marcado agrega el propósito a ese grado.
        grados |= set(Grado.objects.filter(evidencias__materia=materia))
        materia.grados.set(grados)
        _avisar(self, request, sincronizar_grados(grados | antes))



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
        fields = ("tipo_documento", "documento", "nombres", "apellidos", "fecha_nacimiento", "nacionalidad", "activo")

    def clean_foto(self):
        return _validar_imagen(self.cleaned_data.get("foto"))


@admin.register(Estudiante)
class EstudianteAdmin(admin.ModelAdmin):
    form = EstudianteForm
    list_display = ("miniatura", "apellidos", "nombres", "documento", "fecha_nacimiento", "activo")
    list_display_links = ("apellidos", "nombres")
    list_filter = ("activo",)
    search_fields = ("nombres", "apellidos", "documento")
    readonly_fields = ("vista_foto",)
    fieldsets = (
        ("Datos del estudiante", {"fields": ("tipo_documento", "documento", "nombres", "apellidos", "fecha_nacimiento", "nacionalidad", "activo")}),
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
        super().save_model(request, obj, form, change)
        if change and "activo" in form.changed_data:
            from . import salida
            if obj.activo:
                n = salida.reabrir_cuentas(salida.acudientes_de(obj).values_list("pk", flat=True))
                if n:
                    self.message_user(request, f"Se reabrieron {n} cuenta(s) de acudientes: ya pueden ingresar otra vez.")
            else:
                cerradas, siguen = salida.cerrar_cuentas(obj)
                texto = f"Se cerraron {len(cerradas)} cuenta(s) de acudientes: ya no pueden ingresar."
                if siguen:
                    texto += f" {len(siguen)} sigue(n) abierta(s) porque tiene(n) otro niño activo."
                self.message_user(request, texto + " No se borró nada del historial.")
        if archivo:
            FotoEstudiante.objects.update_or_create(estudiante=obj, defaults={"datos": procesar_foto(archivo)})
        elif quitar:
            FotoEstudiante.objects.filter(estudiante=obj).delete()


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
class SoloAdministracion:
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


@admin.register(EvidenciaAprendizaje)
class EvidenciaAprendizajeAdmin(SoloAdministracion, admin.ModelAdmin):
    """
    Solo consulta: la copia de cada evidencia en cada curso, la que se califica. Las evidencias se editan en
    Grados o en Propósitos y los cursos se ponen al día solos.
    """

    list_display = ("texto", "materia", "curso", "orden")
    list_select_related = ("materia", "curso__anio")
    list_filter = ("curso__anio", "curso__grado", "materia")
    search_fields = ("texto",)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(CalificacionEvidencia)
class CalificacionEvidenciaAdmin(SoloAdministracion, admin.ModelAdmin):
    list_display = ("matricula", "evidencia", "periodo", "valor", "actualizada", "registrada_por")
    list_select_related = ("matricula__estudiante", "matricula__curso__anio", "evidencia__materia", "periodo__anio", "registrada_por")
    list_filter = ("periodo", "valor", "evidencia__materia", "matricula__curso")
    search_fields = ("matricula__estudiante__nombres", "matricula__estudiante__apellidos")
    readonly_fields = ("registrada_por",)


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
