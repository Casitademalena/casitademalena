from django.contrib import admin, messages
from django.contrib.auth.admin import UserAdmin
from django.db import transaction
from django.template.response import TemplateResponse

from .bienvenida import enviar_a_existentes, enviar_bienvenida, pendientes
from .models import AutorizacionDatos, BloqueoRobot, IntentoIngreso, PersonaAutorizada, Usuario


class PersonaAutorizadaInline(admin.TabularInline):
    model = PersonaAutorizada
    fields = ("nombre", "documento", "parentesco", "telefono")
    extra = 2
    verbose_name_plural = "Personas autorizadas para recoger a los niños (solo acudientes)"

    def formfield_for_dbfield(self, db_field, request, **kwargs):
        campo = super().formfield_for_dbfield(db_field, request, **kwargs)
        if campo is not None:
            campo.widget.attrs["size"] = 28 if db_field.name == "nombre" else 14
        return campo


@admin.register(Usuario)
class UsuarioAdmin(UserAdmin):
    list_display = ("username", "get_full_name", "rol", "documento", "email", "is_active", "bienvenida_enviada")
    list_filter = ("rol", "is_active", ("bienvenida_enviada", admin.EmptyFieldListFilter), "groups")
    actions = ["enviar_correo_bienvenida"]
    search_fields = ("username", "first_name", "last_name", "documento", "email")
    fieldsets = UserAdmin.fieldsets + (
        ("Datos del colegio", {"fields": ("rol", "tipo_documento", "documento", "telefono")}),
        ("Familia (solo acudientes)", {
            "fields": ("direccion", "emergencia_nombre", "emergencia_parentesco", "emergencia_telefono"),
            "description": "Dirección de residencia y contacto de emergencia. Abajo, las personas autorizadas para "
                           "recoger a los niños (los docentes del curso las ven en su panel).",
        }),
    )
    inlines = [PersonaAutorizadaInline]
    # Campos que solo un superusuario puede tocar (evita que alguien se dé más poderes a sí mismo).
    SOLO_SUPERUSUARIO = ("is_superuser", "is_staff", "groups", "user_permissions")

    def get_readonly_fields(self, request, obj=None):
        campos = list(super().get_readonly_fields(request, obj))
        if not request.user.is_superuser:
            campos += [c for c in self.SOLO_SUPERUSUARIO if c not in campos]
            if obj is not None and obj.pk == request.user.pk:
                campos += ["rol", "is_active"]  # nadie se cambia su propio rol ni se reactiva
        return campos

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        if change:
            return  # la bienvenida es solo al crear la cuenta, nunca al editarla
        clave = form.cleaned_data.get("password1")
        if clave and obj.has_usable_password():
            # Después de guardar de verdad: si algo falla al crear, no sale ningún correo.
            transaction.on_commit(lambda: self._dar_bienvenida(request, obj, clave))

    @admin.action(description="Enviar correo de bienvenida (una sola vez por usuario)", permissions=["change"])
    def enviar_correo_bienvenida(self, request, queryset):
        """Para las cuentas que ya existían: primero muestra a cuántas les llegará y pide confirmar."""
        if request.POST.get("confirmar"):
            enviados, faltan = enviar_a_existentes(request, queryset)
            self.message_user(request, f"Correos de bienvenida enviados: {enviados}.")
            if faltan:
                self.message_user(request, f"Quedaron {faltan} por enviar. Vuelve a usar la acción para continuar: a "
                                           "quienes ya les llegó no se les repite. Si no avanza, puede ser el cupo "
                                           "diario de correos; inténtalo mañana.", messages.WARNING)
            return None
        activos = queryset.filter(is_active=True)
        return TemplateResponse(request, "admin/cuentas/usuario/confirmar_bienvenida.html", {
            **self.admin_site.each_context(request),
            "title": "Enviar correo de bienvenida",
            "opts": self.model._meta,
            "destinatarios": pendientes(queryset).order_by("first_name", "last_name"),
            "ya_enviados": activos.exclude(bienvenida_enviada=None).count(),
            "sin_correo": activos.filter(bienvenida_enviada=None, email="").count(),
            "inactivos": queryset.filter(is_active=False).count(),
            "campo_seleccion": admin.helpers.ACTION_CHECKBOX_NAME,
        })

    def _dar_bienvenida(self, request, usuario, clave):
        if not usuario.email:
            self.message_user(request, f"{usuario} no tiene correo registrado: no se le envió la bienvenida con su "
                                       "usuario y contraseña.", messages.WARNING)
        elif enviar_bienvenida(request, usuario, clave):
            self.message_user(request, f"Se envió el correo de bienvenida a {usuario.email}.")
        else:
            self.message_user(request, f"La cuenta quedó creada, pero no se pudo enviar el correo de bienvenida a "
                                       f"{usuario.email}. Entrégale sus datos de ingreso directamente.",
                              messages.WARNING)

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        return qs if request.user.is_superuser else qs.filter(is_superuser=False)

    def has_change_permission(self, request, obj=None):
        if obj is not None and obj.is_superuser and not request.user.is_superuser:
            return False  # ni datos ni contraseña del superusuario
        return super().has_change_permission(request, obj)

    def has_delete_permission(self, request, obj=None):
        if obj is not None and obj.is_superuser and not request.user.is_superuser:
            return False
        return super().has_delete_permission(request, obj)

    add_fieldsets = UserAdmin.add_fieldsets + (
        (
            "Datos del colegio",
            {"fields": ("first_name", "last_name", "email", "rol", "tipo_documento", "documento", "telefono")},
        ),
        ("Familia (solo acudientes)", {
            "fields": ("direccion", "emergencia_nombre", "emergencia_parentesco", "emergencia_telefono"),
            "description": "Dirección de residencia y contacto de emergencia. Abajo, las personas autorizadas para "
                           "recoger a los niños (los docentes del curso las ven en su panel).",
        }),
    )


@admin.register(AutorizacionDatos)
class AutorizacionDatosAdmin(admin.ModelAdmin):
    """Solo lectura: es evidencia legal, no se edita."""

    list_display = ("usuario", "version", "fecha", "ip")
    list_filter = ("version",)
    search_fields = ("usuario__username", "usuario__documento", "usuario__last_name")
    readonly_fields = ("usuario", "version", "fecha", "ip")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(IntentoIngreso)
class IntentoIngresoAdmin(admin.ModelAdmin):
    """Intentos fallidos de ingreso. Para desbloquear a alguien antes de los 15 minutos, borra sus intentos."""

    list_display = ("usuario", "ip", "fecha")
    search_fields = ("usuario", "ip")
    readonly_fields = ("usuario", "ip", "fecha")

    def has_module_permission(self, request):
        return request.user.is_superuser or request.user.rol == "ADMIN"

    has_view_permission = has_delete_permission = lambda self, request, obj=None: (
        request.user.is_superuser or request.user.rol == "ADMIN")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(BloqueoRobot)
class BloqueoRobotAdmin(admin.ModelAdmin):
    """Conexiones bloqueadas por comportarse como robot. Para desbloquear, selecciónala y bórrala."""

    list_display = ("ip", "motivo", "usuario_intentado", "fecha", "hasta", "vigente")
    search_fields = ("ip", "usuario_intentado")
    readonly_fields = ("ip", "motivo", "usuario_intentado", "fecha", "hasta")
    actions = ["desbloquear"]

    @admin.display(boolean=True, description="¿sigue bloqueada?")
    def vigente(self, obj):
        from django.utils import timezone
        return obj.hasta > timezone.now()

    @admin.action(description="Desbloquear las conexiones seleccionadas")
    def desbloquear(self, request, queryset):
        from django.utils import timezone
        n = queryset.update(hasta=timezone.now())
        self.message_user(request, f"{n} conexión(es) desbloqueada(s).")

    def has_module_permission(self, request):
        return request.user.is_superuser or request.user.rol == "ADMIN"

    has_view_permission = has_delete_permission = lambda self, request, obj=None: (
        request.user.is_superuser or request.user.rol == "ADMIN")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return request.user.is_superuser or request.user.rol == "ADMIN"  # necesario para la acción «Desbloquear»
