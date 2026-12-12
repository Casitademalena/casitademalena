"""Panel de docentes y administrativos: inicio por rol + pantallas de trabajo diario."""
from datetime import date
from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Q
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone


from .models import (
    Asistencia, Curso, Matricula, Prematricula,
)
from .modulos import MODULOS


def staff_requerido(vista):
    @wraps(vista)
    @login_required
    def envoltura(request, *args, **kwargs):
        if request.user.es_acudiente or not request.user.is_staff:
            return redirect("inicio")
        return vista(request, *args, **kwargs)

    return envoltura


def _tile(clave, url, titulo=None, desc=None, insignia=None):
    m = MODULOS[clave]
    return {"clave": clave, "titulo": titulo or m.titulo, "descripcion": desc or m.descripcion,
            "icono": m.icono, "url": url, "insignia": insignia}


def _admin(modelo, vista="changelist", query=""):
    return reverse(f"admin:academico_{modelo}_{vista}") + query


@staff_requerido
def panel(request):
    from mensajes.servicio import no_leidos

    u = request.user
    puede = lambda accion, modelo, app="academico": u.has_perm(f"{app}.{accion}_{modelo}")  # noqa: E731
    es_admin = u.es_administrativo
    sin_leer = no_leidos(u)

    from .models import InformePeriodo
    if es_admin:
        n = InformePeriodo.objects.filter(estado=InformePeriodo.Estado.ENVIADO).count()
        insignia_bol = f"{n} por aprobar" if n else None
    else:
        n = InformePeriodo.objects.filter(estado=InformePeriodo.Estado.DEVUELTO, matricula__curso__director=u).count()
        insignia_bol = f"{n} devuelto{'s' if n > 1 else ''}" if n else None
    academico = [
        _tile("boletines", reverse("g_boletines"), desc="Año → curso → niño: califica evidencias de aprendizaje, firma y aprueba boletines", insignia=insignia_bol),
        _tile("estudiantes", reverse("g_estudiantes"), titulo="Estudiantes", desc="Ficha de cada niño con sus propósitos y docentes"),
        _tile("tomar_asistencia", reverse("g_asistencia"), desc="Marca faltas, excusas y retardos del día"),
        _tile("observador", reverse("g_observador"), desc="Reconocimientos y anotaciones por niño"),
        _tile("tareas", reverse("g_tareas"), desc="Programa actividades por curso"),
        _tile("autorizados", reverse("g_autorizados"), desc="Quién puede recoger a cada niño de tus cursos y a quién llamar"),
    ]
    comunicacion = [
        _tile("mensajes", reverse("mensajes"), desc="Escribe a un curso o a una familia; responden solo a ti",
              insignia=f"{sin_leer} sin leer" if sin_leer else None),
        _tile("documentos", reverse("documentos"), desc="Circulares, manual de convivencia y formatos"),
        _tile("firma", reverse("g_mi_firma"), insignia=None if u.tiene_firma else "Sin firma"),
    ]
    secciones = [{"titulo": "Académico", "tiles": academico}, {"titulo": "Comunicación", "tiles": comunicacion}]

    if es_admin:
        pendientes = Prematricula.objects.filter(estado=Prematricula.Estado.SOLICITADA).count()
        familias = [
            _tile("pagos", reverse("pagos"), desc="Marca con un clic quién pagó cada mes"),
            _tile("certificados", reverse("certificados"), desc="Genera certificados de estudio con código de verificación"),
        ]
        if puede("view", "vinculo"):
            familias.append(_tile("familias", _admin("vinculo"), desc="Asigna estudiantes a cada acudiente tras verificar"))
        if puede("view", "matricula"):
            familias.append(_tile("estudiantes", _admin("matricula"), titulo="Matrículas", desc="Curso, estado, retiro y exención de pensión"))
        if puede("view", "prematricula"):
            familias.append(_tile(
                "prematricula", _admin("prematricula", query="?estado__exact=SOLICITADA"),
                desc="Revisa y responde las solicitudes de los padres",
                insignia=f"{pendientes} por revisar" if pendientes else None,
            ))
        secciones.append({"titulo": "Familias, pagos y certificados", "tiles": familias})

        gestion = [_tile("docentes", reverse("g_docentes"))]
        if u.has_perm("cuentas.view_usuario"):
            gestion.append(_tile("usuarios", reverse("admin:cuentas_usuario_changelist"), desc="Crea cuentas de acudientes, docentes y administrativos"))
        gestion.insert(0, _tile("cursos", reverse("g_cursos")))
        gestion.append(_tile("exportar", reverse("exportar")))
        if puede("change", "configuracioncolegio"):
            gestion.append(_tile("configuracion", _admin("configuracioncolegio"), titulo="Datos del colegio", desc="Logo, NIT, DANE, rector(a): salen en boletines y certificados"))
        gestion.append(_tile("admin", reverse("admin:index")))
        secciones.append({"titulo": "Administración", "tiles": gestion})

    return render(request, "academico/panel.html", {"secciones": secciones})


# ----------------------------------------------------------------- asistencia
@staff_requerido
def tomar_asistencia(request):
    u = request.user
    cursos = Curso.objects.filter(anio__activo=True)
    if not u.es_administrativo:
        cursos = cursos.filter(Q(asignaciones__docente=u) | Q(director=u)).distinct()
    cursos = list(cursos.order_by("nombre"))
    hoy = timezone.localdate()
    datos = request.POST if request.method == "POST" else request.GET
    curso = next((c for c in cursos if str(c.pk) == datos.get("curso")), None)
    try:
        fecha = min(date.fromisoformat(datos.get("fecha") or ""), hoy)
    except ValueError:
        fecha = hoy
    ctx = {"modulo": MODULOS["tomar_asistencia"], "cursos": cursos, "curso": curso, "fecha": fecha, "hoy": hoy,
           "estados": Asistencia.Estado.choices}
    if not curso:
        return render(request, "academico/tomar_asistencia.html", ctx)

    matriculas = list(
        Matricula.objects.filter(curso=curso, estado=Matricula.Estado.ACTIVA)
        .select_related("estudiante").order_by("estudiante__apellidos", "estudiante__nombres")
    )
    existentes = {a.matricula_id: a for a in Asistencia.objects.filter(matricula__in=matriculas, fecha=fecha)}

    if request.method == "POST":
        validos = set(Asistencia.Estado.values)
        faltas = 0
        with transaction.atomic():
            for m in matriculas:
                estado = request.POST.get(f"e_{m.pk}", "P")
                nota = request.POST.get(f"n_{m.pk}", "").strip()[:200]
                if estado in validos:
                    Asistencia.objects.update_or_create(
                        matricula=m, fecha=fecha, defaults={"estado": estado, "observacion": nota, "registrada_por": u}
                    )
                    faltas += 1
                else:  # presente: no se guarda nada y se limpia una marca previa
                    Asistencia.objects.filter(matricula=m, fecha=fecha).delete()
        messages.success(request, f"Asistencia del {fecha:%d/%m/%Y} guardada en {curso.nombre}. Novedades registradas: {faltas}.")
        return redirect(f"{reverse('tomar_asistencia')}?curso={curso.pk}&fecha={fecha.isoformat()}")

    ctx["filas"] = [{"matricula": m, "registro": existentes.get(m.pk)} for m in matriculas]
    return render(request, "academico/tomar_asistencia.html", ctx)
