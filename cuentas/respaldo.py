"""Copia de seguridad diaria: todos los datos en Excel (para mirar) y en un archivo completo (para restaurar),
enviados a una carpeta de Google Drive de la dirección mediante un pequeño script de Google (Apps Script).

Nunca se copian las contraseñas (ni siquiera cifradas), las sesiones abiertas ni los registros de intentos de ingreso.
"""
import base64
import datetime
import decimal
import gzip
import io
import json
import os
import urllib.request

from django.apps import apps
from django.core import serializers
from django.db import models
from django.db.models.functions import Length
from django.utils import timezone
from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Font, PatternFill

# Tablas técnicas o sin valor para una copia (se regeneran solas o son registros de seguridad de corta vida).
EXCLUIDOS = {
    "sessions.session",
    "contenttypes.contenttype",
    "auth.permission",
    "admin.logentry",
    "cuentas.intentoingreso",
    "cuentas.bloqueorobot",
}
CAMPOS_PROHIBIDOS = {"password"}
# En el Excel estas tablas se reemplazan por la hoja «Pensiones» (en el archivo completo siguen estando).
FUERA_DEL_EXCEL = {"pagos.pago", "pagos.recordatoriopago"}
MIME_XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
MIME_GZIP = "application/gzip"


class ErrorRespaldo(Exception):
    pass


def modelos():
    """Modelos a copiar, en orden de dependencias (primero los que otros necesitan)."""
    lista = []
    for app_config in apps.get_app_configs():
        for modelo in app_config.get_models():
            if modelo._meta.label_lower not in EXCLUIDOS and not modelo._meta.proxy and modelo._meta.managed:
                lista.append(modelo)
    ordenados = serializers.sort_dependencies([(None, lista)], allow_cycles=True)
    return [m for m in ordenados if m in lista]


def _campos(modelo):
    return [f for f in modelo._meta.concrete_fields if f.name not in CAMPOS_PROHIBIDOS]


# ---------------------------------------------------------------- Excel
def _texto_celda(valor):
    if isinstance(valor, str):
        valor = ILLEGAL_CHARACTERS_RE.sub("", valor)[:32000]
        if valor[:1] in ("=", "+", "-", "@"):  # que Excel no lo tome como fórmula
            valor = "'" + valor
    return valor


def _celda(campo, valor):
    if valor is None:
        return None
    if campo.choices:
        return _texto_celda(str(dict(campo.flatchoices).get(valor, valor)))
    if isinstance(valor, datetime.datetime):
        return timezone.localtime(valor).replace(tzinfo=None) if timezone.is_aware(valor) else valor
    if isinstance(valor, (bool, int, float, decimal.Decimal, datetime.date, datetime.time)):
        return valor
    if isinstance(valor, (dict, list)):
        return _texto_celda(json.dumps(valor, ensure_ascii=False))
    return _texto_celda(str(valor))


def _nombre_hoja(modelo, usados):
    base = str(modelo._meta.verbose_name_plural).capitalize()
    for c in "[]:*?/\\":
        base = base.replace(c, " ")
    nombre, n = base[:31], 2
    while nombre.lower() in usados:
        sufijo = f" ({n})"
        nombre, n = base[: 31 - len(sufijo)] + sufijo, n + 1
    usados.add(nombre.lower())
    return nombre


def generar_excel():
    """Un libro con una hoja por tabla. Los archivos guardados (fotos, documentos, firmas) se indican con su tamaño."""
    wb = Workbook(write_only=True)
    titulo = Font(bold=True, color="FFFFFF")
    fondo = PatternFill("solid", fgColor="16243A")
    n_estudiantes = _hoja_estudiantes(wb.create_sheet("Estudiantes por año"), titulo, fondo)
    n_evidencias = _hoja_evidencias(wb.create_sheet("Evidencias por estudiante"), titulo, fondo)
    n_pensiones = _hoja_pensiones(wb.create_sheet("Pensiones"), titulo, fondo)
    resumen = wb.create_sheet("Resumen")
    resumen.append(["Copia de seguridad", timezone.localtime().strftime("%Y-%m-%d %H:%M")])
    resumen.append([])
    resumen.append(["Hoja", "Filas"])
    filas_resumen = [["Estudiantes por año", n_estudiantes], ["Evidencias por estudiante", n_evidencias],
                     ["Pensiones", n_pensiones]]
    usados = {"resumen", "estudiantes por año", "evidencias por estudiante", "pensiones"}
    nombres = {}  # modelo → {id: nombre legible}, para mostrar nombres en vez de números

    for modelo in modelos():
        if modelo._meta.label_lower in FUERA_DEL_EXCEL:
            continue
        campos = _campos(modelo)
        binarios = [f for f in campos if isinstance(f, models.BinaryField)]
        m2m = list(modelo._meta.many_to_many)
        qs = modelo._default_manager.all().order_by("pk")
        if binarios:
            qs = qs.defer(*[f.name for f in binarios]).annotate(**{f"_tam_{f.name}": Length(f.name) for f in binarios})
        if m2m:
            qs = qs.prefetch_related(*[f.name for f in m2m])

        hoja = wb.create_sheet(_nombre_hoja(modelo, usados))
        encabezados = []
        for f in campos:
            nombre = str(f.verbose_name)[:1].upper() + str(f.verbose_name)[1:]
            encabezados.append(nombre)
        encabezados += [str(f.verbose_name).capitalize() for f in m2m]
        hoja.append([_encabezado(e, titulo, fondo, hoja) for e in encabezados])

        n = 0
        for obj in qs.iterator(chunk_size=1000):
            fila = []
            for f in campos:
                if f in binarios:
                    tam = getattr(obj, f"_tam_{f.name}")
                    fila.append(f"(archivo de {max(1, round(tam / 1024))} KB)" if tam else None)
                elif f.is_relation and not f.primary_key:
                    fila.append(_nombre(nombres, f, getattr(obj, f.attname)))
                else:
                    fila.append(_celda(f, getattr(obj, f.attname)))
            for f in m2m:
                fila.append(", ".join(_nombre(nombres, f, o.pk) for o in getattr(obj, f.name).all()) or None)
            hoja.append(fila)
            n += 1
        filas_resumen.append([hoja.title, n])

    for fila in filas_resumen:
        resumen.append(fila)
    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


def _nombre(cache, campo, pk):
    """Nombre legible del registro al que apunta una relación (p. ej. «Pérez Sofía — Jardín A (2026)» en vez de 37)."""
    if pk is None:
        return None
    modelo = campo.related_model
    if modelo not in cache:
        qs = modelo._default_manager.all()
        if any(f.many_to_one and not f.null for f in modelo._meta.concrete_fields):
            qs = qs.select_related()  # trae de una vez lo que el nombre necesita (sin una consulta por fila)
        cache[modelo] = {o.pk: _texto_celda(str(o)) for o in qs.iterator(chunk_size=2000)}
    return cache[modelo].get(pk, f"(borrado: {pk})")


def _encabezados(hoja, textos, fuente, fondo, anchos=None):
    from openpyxl.utils import get_column_letter

    for i, ancho in enumerate(anchos or [], start=1):
        if ancho:
            hoja.column_dimensions[get_column_letter(i)].width = ancho
    hoja.freeze_panes = "A2"
    hoja.append([_encabezado(t, fuente, fondo, hoja) for t in textos])


def _matriculas_ordenadas():
    from academico.models import Matricula

    return list(
        Matricula.objects.select_related("estudiante", "curso__anio", "curso__grado")
        .order_by("-curso__anio__nombre", "curso__grado__orden", "curso__nombre", "estudiante__apellidos",
                  "estudiante__nombres")
    )


def _num(valor):
    return float(valor) if valor is not None else None


def _hoja_estudiantes(hoja, fuente, fondo):
    """
    Una fila por matrícula (el niño se repite si estuvo en varios años), con su acudiente y las evidencias logradas
    de cada propósito por periodo («3 de 5»).
    """
    from academico.models import CalificacionEvidencia, EvidenciaAprendizaje, Periodo, Vinculo

    matriculas = _matriculas_ordenadas()
    vinculos = {}
    for v in Vinculo.objects.select_related("acudiente").order_by("-activo", "-es_principal", "id"):
        vinculos.setdefault(v.estudiante_id, []).append(v)
    numeros = sorted(set(Periodo.objects.values_list("numero", flat=True)))
    # Evidencias: total por curso y propósito, y logradas por matrícula, propósito y periodo.
    total_ev, propositos = {}, {}
    for ev in EvidenciaAprendizaje.objects.select_related("materia"):
        total_ev[(ev.curso_id, ev.materia_id)] = total_ev.get((ev.curso_id, ev.materia_id), 0) + 1
        propositos[ev.materia_id] = ev.materia
    propositos = sorted(propositos.values(), key=lambda m: (m.orden, m.nombre))
    logradas = {}
    for mat_id, materia_id, numero, valor in CalificacionEvidencia.objects.values_list(
            "matricula_id", "evidencia__materia_id", "periodo__numero", "valor").iterator(chunk_size=2000):
        par = logradas.setdefault((mat_id, materia_id, numero), [0, 0])
        par[0] += valor == CalificacionEvidencia.Valor.LOGRADO
        par[1] += 1

    encabezados = [
        "Año", "Grado", "Curso", "Estado de la matrícula", "Apellidos", "Nombres", "Tipo de documento", "Documento",
        "Fecha de nacimiento", "Nacionalidad", "Acudiente principal", "Parentesco", "Cédula del acudiente", "Teléfono del acudiente",
        "Correo del acudiente", "Otros acudientes",
    ]
    anchos = [7, 12, 16, 12, 20, 20, 14, 13, 12, 12, 28, 10, 13, 14, 28, 34]
    for prop in propositos:
        encabezados += [f"{prop.nombre} · P{p} (logradas)" for p in numeros]
    _encabezados(hoja, encabezados, fuente, fondo, anchos)

    for m in matriculas:
        e = m.estudiante
        lista = vinculos.get(e.pk, [])
        v = lista[0] if lista else None
        otros = "; ".join(f"{o.acudiente.get_full_name() or o.acudiente.username} ({o.get_parentesco_display()})"
                          for o in lista[1:])
        fila = [
            m.curso.anio.nombre, m.curso.grado.nombre if m.curso.grado else "", m.curso.nombre,
            m.get_estado_display(), e.apellidos, e.nombres, e.get_tipo_documento_display(), e.documento,
            e.fecha_nacimiento, e.nacionalidad,
            (v.acudiente.get_full_name() or v.acudiente.username) if v else "", v.get_parentesco_display() if v else "",
            v.acudiente.documento if v else "", v.acudiente.telefono if v else "", v.acudiente.email if v else "",
            otros,
        ]
        fila = [_texto_celda(x) for x in fila]
        for prop in propositos:
            for p in numeros:
                par = logradas.get((m.pk, prop.pk, p))
                fila.append(f"{par[0]} de {total_ev.get((m.curso_id, prop.pk), par[1])}" if par else None)
        hoja.append(fila)
    return len(matriculas)


def _hoja_evidencias(hoja, fuente, fondo):
    """
    Una fila por niño, año y evidencia de aprendizaje de su curso, con la calificación de cada periodo en columnas:
    «Logrado» (verde), «En proceso» (amarillo) o vacío si aún no se califica. Es el detalle del «3 de 5».
    """
    from openpyxl.cell import WriteOnlyCell

    from academico.models import CalificacionEvidencia, EvidenciaAprendizaje, Periodo

    matriculas = _matriculas_ordenadas()
    numeros = sorted(set(Periodo.objects.values_list("numero", flat=True)))
    por_curso = {}
    for ev in EvidenciaAprendizaje.objects.select_related("materia").order_by(
            "materia__orden", "materia__nombre", "orden", "id"):
        por_curso.setdefault(ev.curso_id, []).append(ev)
    valores = {}
    for mat_id, ev_id, numero, valor in CalificacionEvidencia.objects.values_list(
            "matricula_id", "evidencia_id", "periodo__numero", "valor").iterator(chunk_size=2000):
        valores[(mat_id, ev_id, numero)] = valor
    verde = PatternFill("solid", fgColor="D9EAD3")
    amarillo = PatternFill("solid", fgColor="FFF2CC")
    nombres = dict(CalificacionEvidencia.Valor.choices)

    encabezados = ["Año", "Curso", "Apellidos", "Nombres", "Documento", "Propósito", "N.º", "Evidencia de aprendizaje"]
    encabezados += [f"Periodo {p}" for p in numeros]
    _encabezados(hoja, encabezados, fuente, fondo, [7, 16, 20, 20, 13, 24, 5, 60] + [12] * len(numeros))

    n = 0
    for m in matriculas:
        e = m.estudiante
        base = [_texto_celda(x) for x in (m.curso.anio.nombre, m.curso.nombre, e.apellidos, e.nombres, e.documento)]
        numero_ev, anterior = 0, None
        for ev in por_curso.get(m.curso_id, []):
            numero_ev = numero_ev + 1 if ev.materia_id == anterior else 1
            anterior = ev.materia_id
            fila = base + [_texto_celda(ev.materia.nombre), numero_ev, _texto_celda(ev.texto)]
            for p in numeros:
                valor = valores.get((m.pk, ev.pk, p))
                if valor is None:
                    fila.append(None)
                    continue
                c = WriteOnlyCell(hoja, value=nombres.get(valor, valor))
                c.fill = verde if valor == CalificacionEvidencia.Valor.LOGRADO else amarillo
                fila.append(c)
            hoja.append(fila)
            n += 1
    from openpyxl.utils import get_column_letter
    hoja.auto_filter.ref = f"A1:{get_column_letter(len(encabezados))}{n + 1}"  # flechitas para filtrar por niño o propósito
    return n


def _hoja_pensiones(hoja, fuente, fondo):
    """Una fila por matrícula y los meses en columnas: Pagado / No pagado (vacío si ese mes no se cobra)."""
    from openpyxl.cell import WriteOnlyCell

    from pagos.models import MESES, ConfiguracionPension, Pago

    matriculas = _matriculas_ordenadas()
    pagados = set(Pago.objects.values_list("matricula_id", "mes"))
    rangos = {c.anio_id: (c.mes_inicio, c.mes_fin) for c in ConfiguracionPension.objects.all()}
    verde = PatternFill("solid", fgColor="D9EAD3")
    rojo = PatternFill("solid", fgColor="F4CCCC")

    encabezados = ["Año", "Curso", "Apellidos", "Nombres", "Documento", "Estado de la matrícula"]
    encabezados += [nombre for _, nombre in MESES] + ["Meses pagados", "Meses sin pagar"]
    _encabezados(hoja, encabezados, fuente, fondo, [7, 16, 20, 20, 13, 12] + [11] * 12 + [9, 9])

    for m in matriculas:
        e = m.estudiante
        fila = [_texto_celda(x) for x in (m.curso.anio.nombre, m.curso.nombre, e.apellidos, e.nombres, e.documento,
                                          m.get_estado_display())]
        inicio, fin = rangos.get(m.curso.anio_id, (2, 11))  # los mismos meses por defecto que la tabla de pagos
        si = no = 0
        for mes, _ in MESES:
            if (m.pk, mes) in pagados:
                c = WriteOnlyCell(hoja, value="Pagado")
                c.fill = verde
                si += 1
            elif not (inicio <= mes <= fin):
                c = None
            elif m.exento_pension:
                c = "Exento"
            else:
                c = WriteOnlyCell(hoja, value="No pagado")
                c.fill = rojo
                no += 1
            fila.append(c)
        hoja.append(fila + [si, no])
    return len(matriculas)


def _encabezado(texto, fuente, fondo, hoja):
    from openpyxl.cell import WriteOnlyCell

    c = WriteOnlyCell(hoja, value=texto)
    c.font, c.fill = fuente, fondo
    return c


# ---------------------------------------------------------------- archivo completo (para restaurar)
def generar_completo():
    """Todos los datos (con fotos y documentos) en formato de Django, comprimido. Se restaura con
    `python manage.py loaddata copia.jsonl.gz` sobre una base vacía ya migrada. Las cuentas quedan sin contraseña:
    cada persona crea una nueva con «Olvidé mi contraseña»."""
    buffer = io.BytesIO()
    with gzip.GzipFile(fileobj=buffer, mode="wb", mtime=0) as gz, io.TextIOWrapper(gz, encoding="utf-8") as texto:
        for modelo in modelos():
            nombres = [f.name for f in _campos(modelo) if not f.primary_key]
            nombres += [f.name for f in modelo._meta.many_to_many]
            serializers.serialize(
                "jsonl",
                modelo._default_manager.all().order_by("pk").iterator(chunk_size=500),
                stream=texto,
                fields=nombres,
                use_natural_foreign_keys=True,
            )
    return buffer.getvalue()


# ---------------------------------------------------------------- envío a Google Drive
def configuracion():
    url, clave = os.environ.get("RESPALDO_DRIVE_URL", "").strip(), os.environ.get("RESPALDO_CLAVE", "").strip()
    if not url or not clave:
        raise ErrorRespaldo("Faltan las variables RESPALDO_DRIVE_URL y RESPALDO_CLAVE.")
    if not url.startswith("https://script.google.com/"):
        raise ErrorRespaldo("RESPALDO_DRIVE_URL debe ser la dirección del script (https://script.google.com/...).")
    return url, clave


def subir(nombre, datos, tipo, url, clave):
    cuerpo = json.dumps(
        {"clave": clave, "nombre": nombre, "tipo": tipo, "datos": base64.b64encode(datos).decode()}
    ).encode()
    pedido = urllib.request.Request(url, data=cuerpo, headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(pedido, timeout=300) as r:  # Google responde con una redirección que urllib sigue sola
            texto = r.read().decode("utf-8", "replace")
    except Exception as e:  # red caída, 4xx/5xx…
        raise ErrorRespaldo(f"No se pudo contactar el script de Google Drive: {e}") from e
    try:
        respuesta = json.loads(texto)
    except ValueError:
        raise ErrorRespaldo(
            "El script de Google no respondió como se esperaba. ¿Se implementó como «Aplicación web» con acceso "
            f"«Cualquier persona»? Respuesta: {texto[:200]}"
        )
    if not respuesta.get("ok"):
        raise ErrorRespaldo(f"Google Drive rechazó la copia: {respuesta.get('error', 'sin detalle')}")
    return respuesta
