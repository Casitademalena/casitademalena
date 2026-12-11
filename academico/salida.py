"""Niños que salen del colegio (egresados): se cierran las cuentas de sus familias sin borrar nada.

- El historial del niño (notas, boletines, pagos, observaciones, certificados) queda intacto.
- La cuenta de un acudiente se desactiva solo si ya no le queda ningún niño activo en el colegio
  (si tiene un hermanito que sigue, su cuenta sigue abierta).
- Al reactivar al niño (o vincular a la familia con un hermano activo) la cuenta se vuelve a abrir.
  Solo se reabren las cuentas que se cerraron por esta vía, nunca una que el colegio cerró a mano.
"""
from django.db import transaction
from django.db.models import Exists, OuterRef
from django.utils import timezone

from cuentas.models import Usuario

from .models import Estudiante, Vinculo


def _acudientes_de(estudiantes_ids):
    return Usuario.objects.filter(
        rol=Usuario.Rol.ACUDIENTE, vinculos__estudiante_id__in=estudiantes_ids, vinculos__activo=True,
    ).distinct()


def _con_hijos_activos():
    return Exists(Vinculo.objects.filter(acudiente=OuterRef("pk"), activo=True, estudiante__activo=True))


@transaction.atomic
def marcar_egresados(estudiantes, fecha=None):
    """Marca a los niños como egresados y cierra las cuentas de las familias que ya no tienen niños activos.

    Devuelve (niños marcados, cuentas cerradas, cuentas que siguen abiertas por tener otro niño activo)."""
    ids = [e.pk for e in estudiantes if e.activo]
    fecha = fecha or timezone.localdate()
    Estudiante.objects.filter(pk__in=ids).update(activo=False, fecha_salida=fecha)
    acudientes = _acudientes_de(ids).annotate(con_hijos=_con_hijos_activos())
    cerrar = [a for a in acudientes if not a.con_hijos and a.is_active]
    siguen = [a for a in acudientes if a.con_hijos]
    Usuario.objects.filter(pk__in=[a.pk for a in cerrar]).update(is_active=False, desactivada_por_salida=True)
    return len(ids), cerrar, siguen


@transaction.atomic
def reactivar(estudiante):
    """Deshace la salida: el niño vuelve a estar activo y se reabren las cuentas que se cerraron por su salida."""
    Estudiante.objects.filter(pk=estudiante.pk).update(activo=True, fecha_salida=None)
    estudiante.activo, estudiante.fecha_salida = True, None
    return reabrir_cuentas(_acudientes_de([estudiante.pk]).values_list("pk", flat=True))


def reabrir_cuentas(acudientes_ids):
    """Reabre las cuentas cerradas por salida que vuelven a tener algún niño activo. Devuelve cuántas."""
    qs = Usuario.objects.filter(pk__in=list(acudientes_ids), desactivada_por_salida=True).filter(_con_hijos_activos())
    return qs.update(is_active=True, desactivada_por_salida=False)

