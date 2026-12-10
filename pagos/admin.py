from django.contrib import admin

from .models import ConfiguracionPension, Pago, RecordatorioPago, RegistroPago


@admin.register(ConfiguracionPension)
class ConfiguracionPensionAdmin(admin.ModelAdmin):
    list_display = ("anio", "mes_inicio", "mes_fin", "valor_mensual")


@admin.register(Pago)
class PagoAdmin(admin.ModelAdmin):
    list_display = ("matricula", "mes", "fecha_registro", "registrado_por")
    list_select_related = ("matricula__estudiante", "matricula__curso__anio", "registrado_por")
    list_filter = ("matricula__curso__anio", "matricula__curso", "mes")
    search_fields = ("matricula__estudiante__nombres", "matricula__estudiante__apellidos")
    readonly_fields = ("registrado_por",)


class SoloLectura(admin.ModelAdmin):
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(RegistroPago)
class RegistroPagoAdmin(SoloLectura):
    list_display = ("fecha", "matricula", "mes", "pagado", "usuario")
    list_select_related = ("matricula__estudiante", "matricula__curso__anio", "usuario")
    list_filter = ("pagado", "fecha")


@admin.register(RecordatorioPago)
class RecordatorioPagoAdmin(SoloLectura):
    list_display = ("fecha", "matricula", "meses", "enviado_a", "enviado_por")
    list_select_related = ("matricula__estudiante", "matricula__curso__anio", "enviado_por")
    list_filter = ("fecha",)
