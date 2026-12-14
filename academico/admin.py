from django import forms
from django.contrib import admin, messages
from django.db.models import Exists, OuterRef, Q
from django.http import HttpResponseRedirect
from django.urls import reverse
from django.utils import timezone
from django.utils.html import format_html

from .imagenes import procesar_foto, procesar_logo, validar_imagen
from .models import (
    AnioLectivo, AsignacionDocente, Asistencia, CalificacionEvidencia, ConfiguracionColegio, Curso, Estudiante,
    EvidenciaAprendizaje, ExportacionLog, FotoEstudiante, Grado, InformePeriodo, Materia, Matricula, Observacion,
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


@admin.register(Grado)
class GradoAdmin(admin.ModelAdmin):
    list_display = ("nombre", "orden")


def leer_propositos(texto):
    """
    «Propósito» en una línea y sus evidencias debajo, empezando con guion. Devuelve [(propósito, [evidencias])],
    o None si hay una evidencia sin propósito encima.
    """
    salida = []
    for linea in (texto or "").splitlines():
        linea = linea.strip()
        if not linea:
            continue
        if linea[:1] in "-•*–":
            ev = linea.lstrip("-•*– ").strip()
            if not salida:
                return None
            if ev:
                salida[-1][1].append(ev)
        else:
            salida.append((linea[:255], []))
    return salida


def leer_evidencias(texto):
    return [x.strip().lstrip("-•*– ").strip() for x in (texto or "").splitlines() if x.strip().lstrip("-•*– ").strip()]


def _ultimo_orden(curso, materia):
    return EvidenciaAprendizaje.objects.filter(curso=curso, materia=materia).order_by("-orden").values_list("orden", flat=True).first() or 0


def agregar_evidencias(curso, materia, textos):
    base = _ultimo_orden(curso, materia)
    for i, texto in enumerate(textos, start=1):
        EvidenciaAprendizaje.objects.create(curso=curso, materia=materia, texto=texto, orden=base + i)


class EvidenciasFormSet(forms.BaseInlineFormSet):
    def clean(self):
        super().clean()
        for f in self.deleted_forms:
            if f.instance.pk and f.instance.calificaciones.exists():
                raise forms.ValidationError(
                    f"«{f.instance.texto[:60]}» ya está calificada y no se puede borrar: el boletín la necesita.")


class EvidenciasDelCursoInline(admin.TabularInline):
    """Las evidencias de cada propósito, dentro del mismo curso. Solo la administración las crea o cambia."""

    model = EvidenciaAprendizaje
    formset = EvidenciasFormSet
    fields = ("materia", "texto", "orden")
    extra = 3
    verbose_name = "evidencia de aprendizaje"
    verbose_name_plural = "Evidencias de aprendizaje del curso (cada una pertenece a un propósito)"

    def formfield_for_dbfield(self, db_field, request, **kwargs):
        if db_field.name == "texto":
            kwargs["widget"] = forms.Textarea(attrs={"rows": 2, "cols": 55})
        campo = super().formfield_for_dbfield(db_field, request, **kwargs)
        if db_field.name in ("materia", "curso") and campo is not None:
            # Sin los botones de editar/añadir/ver al lado: la tabla queda angosta y clara.
            campo.widget = getattr(campo.widget, "widget", campo.widget)
            campo.widget.attrs["style"] = "max-width: 22em"
        return campo

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "materia":
            kwargs["queryset"] = Materia.objects.filter(activa=True)
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    def has_view_permission(self, request, obj=None):
        return es_admin(request.user)

    def has_add_permission(self, request, obj=None):
        return es_admin(request.user)

    def has_change_permission(self, request, obj=None):
        return es_admin(request.user)

    def has_delete_permission(self, request, obj=None):
        return es_admin(request.user)


class CursoForm(forms.ModelForm):
    """Al crear o editar un curso se le pueden poner varios propósitos de una vez."""

    propositos = forms.ModelMultipleChoiceField(
        queryset=Materia.objects.none(), required=False, widget=forms.CheckboxSelectMultiple, label="Propósitos del curso",
        help_text="Marca todos los propósitos que se evalúan en este curso. Sus evidencias de aprendizaje se escriben abajo, "
                  "en «Evidencias de aprendizaje del curso».",
    )
    nuevos_propositos = forms.CharField(
        required=False, widget=forms.Textarea(attrs={"rows": 3}), label="Propósitos nuevos",
        help_text="Si un propósito no está en la lista, escríbelo aquí y se crea. Debajo de cada propósito escribe sus "
                  "evidencias de aprendizaje, una por línea, empezando con guion (-). Ejemplo:<br>"
                  "Los niños y las niñas construyen su identidad…<br>- Reconoce su nombre y el de sus compañeros.<br>"
                  "- Expresa lo que siente.",
    )
    docente_propositos = forms.ModelChoiceField(
        queryset=None, required=False, label="Docente que los califica",
        help_text="Para los propósitos que se agreguen. Si lo dejas vacío, quedan con el director(a) de grupo. "
                  "Luego puedes cambiar el docente de cada uno en Panel → Docentes.",
    )

    class Meta:
        model = Curso
        fields = ("anio", "nombre", "grado", "jornada", "sede", "director")

    def __init__(self, *args, **kwargs):
        from cuentas.models import Usuario
        super().__init__(*args, **kwargs)
        asignados = list(AsignacionDocente.objects.filter(curso=self.instance).values_list("materia_id", flat=True)) if self.instance.pk else []
        self.fields["propositos"].queryset = Materia.objects.filter(Q(activa=True) | Q(pk__in=asignados))
        self.fields["propositos"].initial = asignados
        self.fields["docente_propositos"].queryset = Usuario.objects.filter(rol="DOCENTE", is_active=True)

    def clean(self):
        datos = super().clean()
        nuevos = leer_propositos(datos.get("nuevos_propositos"))
        if nuevos is None:
            raise forms.ValidationError("En «Propósitos nuevos», escribe primero el propósito y debajo sus evidencias con guion (-).")
        datos["nuevos_lista"] = nuevos
        hay_nuevos = bool(nuevos) or bool(set(p.pk for p in datos.get("propositos") or []) - set(self.fields["propositos"].initial or []))
        if hay_nuevos and not (datos.get("docente_propositos") or datos.get("director")):
            raise forms.ValidationError("Elige el director(a) de grupo o el docente que califica los propósitos.")
        return datos


@admin.register(Curso)
class CursoAdmin(admin.ModelAdmin):
    form = CursoForm
    list_display = ("nombre", "grado", "jornada", "anio", "director")
    list_filter = ("anio", "grado")
    search_fields = ("nombre",)
    fieldsets = (
        (None, {"fields": ("anio", "nombre", "grado", "jornada", "sede", "director")}),
        ("Propósitos", {"fields": ("propositos", "nuevos_propositos", "docente_propositos")}),
    )
    inlines = [EvidenciasDelCursoInline]


    def save_related(self, request, form, formsets, change):
        super().save_related(request, form, formsets, change)
        curso, d = form.instance, form.cleaned_data
        docente = d.get("docente_propositos") or curso.director
        elegidos = {m.pk for m in d.get("propositos") or []}
        for nombre, evidencias in d.get("nuevos_lista", []):
            m = Materia.objects.filter(nombre__iexact=nombre).first()
            if m is None:
                orden = (Materia.objects.order_by("-orden").values_list("orden", flat=True).first() or 0) + 1
                m = Materia.objects.create(nombre=nombre, orden=orden)
            elegidos.add(m.pk)
            agregar_evidencias(curso, m, evidencias)
        # Si se escribió una evidencia de un propósito que no estaba marcado, el propósito entra al curso.
        elegidos |= set(EvidenciaAprendizaje.objects.filter(curso=curso).values_list("materia_id", flat=True))
        from .cursos import sincronizar_propositos
        for nombre in sincronizar_propositos(curso, elegidos, docente):
            self.message_user(request, f"«{nombre}» ya tiene calificaciones en este curso y se dejó.", messages.WARNING)


def cursos_del_grado(grados):
    """Cursos del año activo de esos grados: todos los cursos de un mismo grado llevan los mismos propósitos."""
    return Curso.objects.filter(anio__activo=True, grado__in=grados).order_by("grado__orden", "nombre")


class PropositoForm(forms.ModelForm):
    """Un propósito se evalúa por grado: se agrega a todos los cursos del año activo de los grados marcados."""

    grados = forms.ModelMultipleChoiceField(
        queryset=Grado.objects.all(), required=False, widget=forms.CheckboxSelectMultiple, label="Grados donde se evalúa",
        help_text="Se agrega a todos los cursos del año activo de cada grado marcado. Sus evidencias de aprendizaje se "
                  "escriben en la tabla de abajo; las nuevas se copian a los demás cursos del mismo grado.",
    )
    docente = forms.ModelChoiceField(
        queryset=None, required=False, label="Docente que lo califica",
        help_text="Para los cursos que aún no tienen este propósito. Si lo dejas vacío, queda con el director(a) de grupo.",
    )

    class Meta:
        model = Materia
        fields = ("nombre", "orden", "activa")
        widgets = {"nombre": forms.Textarea(attrs={"rows": 3, "cols": 80})}

    def __init__(self, *args, **kwargs):
        from cuentas.models import Usuario
        super().__init__(*args, **kwargs)
        self.fields["docente"].queryset = Usuario.objects.filter(rol="DOCENTE", is_active=True)
        if self.instance.pk:
            con = set(AsignacionDocente.objects.filter(materia=self.instance, curso__anio__activo=True)
                      .values_list("curso__grado_id", flat=True))
            self.fields["grados"].initial = [g for g in con if g]

    def clean(self):
        datos = super().clean()
        sin_docente = [c for c in cursos_del_grado(datos.get("grados") or []) if not c.director_id and not datos.get("docente")
                       and not (self.instance.pk and AsignacionDocente.objects.filter(curso=c, materia=self.instance).exists())]
        if sin_docente:
            self.add_error("docente", f"«{sin_docente[0]}» no tiene director(a) de grupo: elige quién califica.")
        return datos


class EvidenciasDelPropositoInline(EvidenciasDelCursoInline):
    fields = ("curso", "texto", "orden")
    extra = 0
    verbose_name_plural = "Evidencias de aprendizaje de este propósito en el año activo (por curso)"

    def get_queryset(self, request):
        # Los años anteriores quedan como están (sus boletines ya se emitieron).
        return super().get_queryset(request).filter(curso__anio__activo=True).select_related("curso__anio", "materia")

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "curso":
            kwargs["queryset"] = Curso.objects.filter(anio__activo=True).select_related("anio").order_by("grado__orden", "nombre")
        return super().formfield_for_foreignkey(db_field, request, **kwargs)


@admin.register(Materia)
class MateriaAdmin(admin.ModelAdmin):
    """En la escuela se llaman «propósitos». Cada uno tiene sus evidencias de aprendizaje (subcategoría)."""

    form = PropositoForm
    list_display = ("nombre", "orden", "activa", "total_evidencias")
    list_editable = ("orden", "activa")
    list_filter = ("activa",)
    search_fields = ("nombre",)
    fieldsets = (
        ("Propósito", {"fields": ("nombre", "orden", "activa")}),
        ("Grados y docente", {"fields": ("grados", "docente")}),
    )
    inlines = [EvidenciasDelPropositoInline]

    @admin.display(description="evidencias (año activo)")
    def total_evidencias(self, obj):
        return obj.evidencias.filter(curso__anio__activo=True).count()


    def save_related(self, request, form, formsets, change):
        materia, d = form.instance, form.cleaned_data
        docente = d.get("docente")
        nuevas = []
        for fs in formsets:
            if fs.model is EvidenciaAprendizaje:
                nuevas = [f for f in fs.forms if f.instance.pk is None and f.has_changed() and f not in fs.deleted_forms]
        super().save_related(request, form, formsets, change)
        cursos = set(cursos_del_grado(d.get("grados") or []))
        # Una evidencia nueva se copia a los demás cursos del mismo grado (todos llevan los mismos propósitos).
        for f in nuevas:
            ev = f.instance
            if not ev.pk:
                continue
            cursos.add(ev.curso)
            for otro in Curso.objects.filter(anio=ev.curso.anio, grado=ev.curso.grado).exclude(pk=ev.curso_id) if ev.curso.grado_id else []:
                cursos.add(otro)
                if not EvidenciaAprendizaje.objects.filter(curso=otro, materia=materia, texto=ev.texto).exists():
                    EvidenciaAprendizaje.objects.create(curso=otro, materia=materia, texto=ev.texto, orden=ev.orden)
        for curso in cursos:
            if not AsignacionDocente.objects.filter(curso=curso, materia=materia).exists() and (docente or curso.director):
                AsignacionDocente.objects.create(curso=curso, materia=materia, docente=docente or curso.director)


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
    """El trabajo diario se hace en Panel → Boletines → curso → Propósitos y evidencias. Aquí, consulta y ajustes masivos."""

    list_display = ("texto", "materia", "curso", "orden")
    list_select_related = ("materia", "curso__anio")
    list_filter = ("curso__anio", "curso", "materia")
    search_fields = ("texto",)

    def has_delete_permission(self, request, obj=None):
        # Una evidencia ya calificada no se borra (los boletines la necesitan).
        return es_admin(request.user) and not (obj and obj.calificaciones.exists())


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
