from django.contrib import admin
from django.urls import include, path, reverse_lazy
from django.views.generic import RedirectView

admin.site.site_header = "Administración del colegio"
admin.site.site_title = "Administración"
admin.site.index_title = "Gestión académica"

urlpatterns = [
    # El ingreso al admin pasa por el mismo ingreso protegido contra fuerza bruta.
    path("admin/login/", RedirectView.as_view(url=reverse_lazy("login"), query_string=True)),
    path("admin/", admin.site.urls),
    path("", include("cuentas.urls")),
    path("", include("academico.urls")),
    path("", include("mensajes.urls")),
    path("", include("documentos.urls")),
    path("", include("pagos.urls")),
    path("", include("certificados.urls")),
]
