"""Ayuda para las pruebas: datos de formulario como los enviaría una persona (abrió la página hace unos segundos)."""
import time
from unittest import mock

from . import proteccion


def humano(datos, segundos=5):
    with mock.patch("time.time", return_value=time.time() - segundos):
        marca = proteccion.marca_formulario()
    return {**datos, proteccion.CAMPO_MARCA: marca}
