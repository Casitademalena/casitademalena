from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.text import get_valid_filename
from django.views.decorators.http import require_POST

from academico.acceso import cursos_de, es_admin
from academico.models import Curso, Matricula
from academico.modulos import MODULOS

from .models import Documento

MAX_BYTES = 15 * 1024 * 1024
TIPOS = {
    "pdf": "application/pdf",
    "doc": "application/msword",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "xls": "application/vnd.ms-excel",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "ppt": "application/vnd.ms-powerpoint",
    "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png",
}
EN_LINEA = {"application/pdf", "image/jpeg", "image/png"}
# Cómo empieza por dentro cada tipo de archivo: evita, p. ej., una página web disfrazada de «.pdf».
FIRMAS = {
    "pdf": (b"%PDF-",),
    "docx": (b"PK\x03\x04",), "xlsx": (b"PK\x03\x04",), "pptx": (b"PK\x03\x04",),
    "doc": (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1",), "xls": (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1",),
    "ppt": (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1",),
    "jpg": (b"\xff\xd8\xff",), "jpeg": (b"\xff\xd8\xff",), "png": (b"\x89PNG\r\n\x1a\n",),
}


def contenido_coincide(f, ext):
    f.seek(0)
    inicio = f.read(16)
    f.seek(0)
    return any(inicio.startswith(firma) for firma in FIRMAS[ext])


class DocumentoForm(forms.ModelForm):
    archivo = forms.FileField(help_text="PDF, Word, Excel, PowerPoint, JPG o PNG. Máximo 15 MB.")

    class Meta:
        model = Documento
        fields = ("titulo", "categoria", "publico", "curso", "descripcion", "publicado")
        widgets = {"descripcion": forms.Textarea(attrs={"rows": 2})}

    def clean_archivo(self):
        f = self.cleaned_data["archivo"]
        ext = f.name.rsplit(".", 1)[-1].lower() if "." in f.name else ""
        if ext not in TIPOS:
            raise forms.ValidationError("Formato no permitido. Usa PDF, Word, Excel, PowerPoint, JPG o PNG.")
        if f.size > MAX_BYTES:
            raise forms.ValidationError("El archivo pesa más de 15 MB.")
        if not contenido_coincide(f, ext):
            raise forms.ValidationError("El contenido del archivo no corresponde a su extensión. Ábrelo y guárdalo de nuevo como PDF, Word, Excel, PowerPoint, JPG o PNG.")
        return f


def visibles(usuario):
    qs = Documento.objects.filter(publicado=True).defer("datos").select_related("curso")
    if es_admin(usuario):
        return Documento.objects.defer("datos").select_related("curso")
    if usuario.es_acudiente:
        cursos = Matricula.objects.filter(
            estudiante__vinculos__acudiente=usuario, estudiante__vinculos__activo=True, curso__anio__activo=True,
        ).values_list("curso_id", flat=True)
        return qs.filter(publico__in=["TODOS", "FAMILIAS"]).filter(Q(curso__isnull=True) | Q(curso_id__in=list(cursos)))
    if usuario.is_staff:
        cursos = cursos_de(usuario).values_list("pk", flat=True)
        return qs.filter(publico__in=["TODOS", "DOCENTES"]).filter(Q(curso__isnull=True) | Q(curso_id__in=list(cursos)))
    return Documento.objects.none()


@login_required
def lista(request):
    u = request.user
    form = None
    if es_admin(u):
        form = DocumentoForm(request.POST or None, request.FILES or None)
        form.fields["curso"].queryset = Curso.objects.filter(anio__activo=True)
        if request.method == "POST" and request.POST.get("accion") == "subir" and form.is_valid():
            doc = form.save(commit=False)
            f = form.cleaned_data["archivo"]
            ext = f.name.rsplit(".", 1)[-1].lower()
            doc.datos, doc.tamano, doc.tipo = f.read(), f.size, TIPOS[ext]
            doc.nombre_archivo = get_valid_filename(f.name)[:200]
            doc.subido_por = u
            doc.save()
            messages.success(request, f"Documento «{doc.titulo}» publicado.")
            return redirect("documentos")
    docs = list(visibles(u))
    grupos = {}
    for d in docs:
        grupos.setdefault(d.get_categoria_display(), []).append(d)
    return render(request, "documentos/lista.html", {
        "modulo": MODULOS["documentos"], "grupos": sorted(grupos.items()), "form": form, "es_admin": es_admin(u),
    })


@login_required
def descargar(request, doc_id):
    doc = visibles(request.user).filter(pk=doc_id).first()
    if not doc:
        raise Http404
    doc = Documento.objects.get(pk=doc.pk)
    r = HttpResponse(bytes(doc.datos), content_type=doc.tipo)
    disp = "inline" if doc.tipo in EN_LINEA and not request.GET.get("descargar") else "attachment"
    from django.utils.http import content_disposition_header
    r["Content-Disposition"] = content_disposition_header(disp == "attachment", doc.nombre_archivo)
    r["X-Content-Type-Options"] = "nosniff"
    r["Cache-Control"] = "private, no-store"
    return r


@login_required
@require_POST
def cambiar(request, doc_id):
    if not es_admin(request.user):
        raise Http404
    doc = get_object_or_404(Documento, pk=doc_id)
    if request.POST.get("accion") == "borrar":
        doc.delete()
        messages.success(request, "Documento eliminado.")
    else:
        doc.publicado = not doc.publicado
        doc.save(update_fields=["publicado"])
        messages.success(request, "Documento publicado." if doc.publicado else "Documento oculto.")
    return redirect("documentos")
