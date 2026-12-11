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
    resumen = wb.create_sheet("Resumen")
    resumen.append(["Copia de seguridad", timezone.localtime().strftime("%Y-%m-%d %H:%M")])
    resumen.append([])
    resumen.append(["Hoja", "Filas"])
    filas_resumen, usados = [], {"resumen"}
    titulo = Font(bold=True, color="FFFFFF")
    fondo = PatternFill("solid", fgColor="16243A")

    for modelo in modelos():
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
            encabezados.append(f"{nombre} (id)" if f.is_relation else nombre)
        encabezados += [f"{str(f.verbose_name).capitalize()} (ids)" for f in m2m]
        hoja.append([_encabezado(e, titulo, fondo, hoja) for e in encabezados])

        n = 0
        for obj in qs.iterator(chunk_size=1000):
            fila = []
            for f in campos:
                if f in binarios:
                    tam = getattr(obj, f"_tam_{f.name}")
                    fila.append(f"(archivo de {max(1, round(tam / 1024))} KB)" if tam else None)
                else:
                    fila.append(_celda(f, getattr(obj, f.attname)))
            for f in m2m:
                fila.append(", ".join(str(o.pk) for o in getattr(obj, f.name).all()) or None)
            hoja.append(fila)
            n += 1
        filas_resumen.append([hoja.title, n])

    for fila in filas_resumen:
        resumen.append(fila)
    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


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
