"""Búsquedas que no distinguen tildes ni mayúsculas: «andres» encuentra a «Andrés», «PEÑA» a «Peña».

Funciona igual en SQLite (local y pruebas) y en PostgreSQL (Railway) sin instalar extensiones:
la base quita las tildes con REPLACE y pasa a minúsculas; el texto buscado se limpia igual en Python.

Uso en consultas:  Estudiante.objects.filter(apellidos__sin_tildes="peña")   (contiene, sin tildes)
En el Admin todos los buscadores lo usan solos (ver `activar_en_admin`).
"""
import unicodedata

from django.contrib import admin
from django.core.exceptions import FieldDoesNotExist
from django.db import models
from django.db.models import Func
from django.db.models.lookups import Contains

# Letras que la base convierte. Van mayúsculas y minúsculas porque LOWER de SQLite solo entiende A-Z.
EQUIVALENCIAS = {
    "a": "áàäâãÁÀÄÂÃ",
    "e": "éèëêÉÈËÊ",
    "i": "íìïîÍÌÏÎ",
    "o": "óòöôõÓÒÖÔÕ",
    "u": "úùüûÚÙÜÛ",
    "n": "ñÑ",
    "c": "çÇ",
}


def sin_tildes(texto):
    """'  Andrés PEÑA ' → 'andres pena'. Lo mismo que hace la base con `SinTildes`."""
    descompuesto = unicodedata.normalize("NFKD", str(texto or ""))
    return "".join(c for c in descompuesto if not unicodedata.combining(c)).lower()


class SinTildes(Func):
    """Expresión SQL: el campo en minúsculas y sin tildes."""

    output_field = models.CharField()

    def as_sql(self, compiler, connection, **extra):
        sql, params = compiler.compile(self.source_expressions[0])
        for simple, con_tilde in EQUIVALENCIAS.items():
            for letra in con_tilde:
                sql = f"REPLACE({sql}, %s, %s)"
                params = (*params, letra, simple)
        return f"LOWER({sql})", params


class ContieneSinTildes(Contains):
    """campo__sin_tildes=valor: el campo contiene el valor, sin importar tildes ni mayúsculas."""

    lookup_name = "sin_tildes"

    def __init__(self, lhs, rhs):
        super().__init__(SinTildes(lhs), rhs)

    def get_prep_lookup(self):
        if isinstance(self.rhs, str):
            return sin_tildes(self.rhs)
        return super().get_prep_lookup()

    def get_rhs_op(self, connection, rhs):
        # Igual que «contains» de Django (la base no conoce el nombre «sin_tildes»).
        if hasattr(self.rhs, "as_sql") or self.bilateral_transforms:
            return connection.pattern_ops["contains"].format(connection.pattern_esc).format(rhs)
        return connection.operators["contains"] % rhs


def _campo_final(modelo, ruta):
    """Sigue 'estudiante__nombres' hasta el campo; None si la ruta ya trae su propia búsqueda."""
    opts, campo = modelo._meta, None
    for parte in ruta.split("__"):
        try:
            campo = opts.get_field(opts.pk.name if parte == "pk" else parte)
        except FieldDoesNotExist:
            return None
        if hasattr(campo, "path_infos"):
            opts = campo.path_infos[-1].to_opts
    return campo


def _buscadores_sin_tildes(original):
    def get_search_fields(self, request):
        campos = []
        for nombre in original(self, request) or ():
            nombre = str(nombre)
            if nombre[:1] not in "^=@" and isinstance(_campo_final(self.model, nombre), (models.CharField, models.TextField)):
                nombre += "__sin_tildes"
            campos.append(nombre)
        return campos
    return get_search_fields


def activar():
    models.CharField.register_lookup(ContieneSinTildes)
    models.TextField.register_lookup(ContieneSinTildes)
    activar_en_admin()


def activar_en_admin():
    """Todos los buscadores del Admin (y sus listas de autocompletar) dejan de distinguir tildes y mayúsculas."""
    if not getattr(admin.ModelAdmin.get_search_fields, "sin_tildes", False):
        nuevo = _buscadores_sin_tildes(admin.ModelAdmin.get_search_fields)
        nuevo.sin_tildes = True
        admin.ModelAdmin.get_search_fields = nuevo
