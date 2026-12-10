from django.contrib import admin

from .models import Envio, Hilo, MensajeHilo


class MensajeInline(admin.TabularInline):
    model = MensajeHilo
    extra = 0
    readonly_fields = ("autor", "cuerpo", "fecha")
    can_delete = False

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(Envio)
class EnvioAdmin(admin.ModelAdmin):
    list_display = ("asunto", "remitente", "curso", "destinatarios", "fecha")
    list_filter = ("fecha", "curso")
    search_fields = ("asunto",)
    readonly_fields = ("remitente", "asunto", "cuerpo", "curso", "destinatarios", "fecha")

    def has_add_permission(self, request):
        return False

    def has_module_permission(self, request):
        return request.user.is_superuser


@admin.register(Hilo)
class HiloAdmin(admin.ModelAdmin):
    """Solo superusuario (auditoría). El trabajo diario se hace en la pantalla de Mensajes."""

    list_display = ("asunto", "remitente", "estudiante", "ultimo")
    search_fields = ("asunto", "estudiante__apellidos", "estudiante__nombres")
    readonly_fields = ("envio", "remitente", "estudiante", "asunto", "creado", "ultimo")
    inlines = [MensajeInline]

    def has_add_permission(self, request):
        return False

    def has_module_permission(self, request):
        return request.user.is_superuser
