from django.contrib import admin

from .models import Certificado


@admin.register(Certificado)
class CertificadoAdmin(admin.ModelAdmin):
    list_display = ("numero", "estudiante", "tipo", "fecha", "emitido_por", "anulado")
    list_filter = ("tipo", "anulado", "fecha")
    search_fields = ("estudiante__nombres", "estudiante__apellidos", "estudiante__documento")
    readonly_fields = ("numero", "estudiante", "tipo", "dirigido_a", "texto", "codigo", "emitido_por", "fecha")

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
