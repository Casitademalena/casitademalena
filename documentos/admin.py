from django.contrib import admin

from .models import Documento


@admin.register(Documento)
class DocumentoAdmin(admin.ModelAdmin):
    """Los documentos se suben desde la pantalla «Documentos»; aquí solo se consultan y ajustan."""

    list_display = ("titulo", "categoria", "publico", "curso", "publicado", "nombre_archivo", "fecha")
    list_filter = ("categoria", "publico", "publicado")
    search_fields = ("titulo", "descripcion")

    def has_add_permission(self, request):
        return False
