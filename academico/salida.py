"""Niño inactivo (salió del colegio): se cierran las cuentas de su familia sin borrar nada.

Se usa al desmarcar «Activo» en los datos del estudiante. El historial (notas, boletines, pagos) queda intacto.
- Un acudiente que tiene otro niño activo en el colegio conserva su cuenta.
- Al volver a marcar «Activo» (o vincular a la familia con un hermanito activo) la cuenta se reabre con la
  misma clave. Solo se reabren las cuentas que se cerraron por esta vía, nunca una que el colegio cerró a mano.
"""
from django.db import transaction
from django.db.models import Exists, OuterRef

from cuentas.models import Usuario

from .models import Vinculo


def acudientes_de(estudiante):
    return Usuario.objects.filter(
        rol=Usuario.Rol.ACUDIENTE, vinculos__estudiante=estudiante, vinculos__activo=True,
    ).distinct()


def _con_hijos_activos():
    return Exists(Vinculo.objects.filter(acudiente=OuterRef("pk"), activo=True, estudiante__activo=True))


@transaction.atomic
def cerrar_cuentas(estudiante):
    """Cierra las cuentas de los acudientes que ya no tienen ningún niño activo.
    Devuelve (cuentas cerradas, cuentas que siguen abiertas por tener otro niño activo)."""
    acudientes = list(acudientes_de(estudiante).annotate(con_hijos=_con_hijos_activos()))
    cerrar = [a for a in acudientes if not a.con_hijos and a.is_active]
    siguen = [a for a in acudientes if a.con_hijos]
    Usuario.objects.filter(pk__in=[a.pk for a in cerrar]).update(is_active=False, desactivada_por_salida=True)
    return cerrar, siguen


def reabrir_cuentas(acudientes_ids):
    """Reabre las cuentas cerradas por esta vía que vuelven a tener algún niño activo. Devuelve cuántas."""
    qs = Usuario.objects.filter(pk__in=list(acudientes_ids), desactivada_por_salida=True).filter(_con_hijos_activos())
    return qs.update(is_active=True, desactivada_por_salida=False)
