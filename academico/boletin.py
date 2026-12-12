"""
Arma el boletín de un estudiante: propósitos → evidencias de aprendizaje, cada una «Logrado» o «En proceso».
El propósito no se califica.
"""
import base64
from collections import defaultdict

from .models import (
    AsignacionDocente, Asistencia, CalificacionEvidencia, EvidenciaAprendizaje, InformePeriodo, Materia, Matricula,
    ENTIDAD_BOLETIN, FotoEstudiante, NORMA_BOLETIN,
)

VALORES = dict(CalificacionEvidencia.Valor.choices)


def propositos_del_curso(curso):
    """Propósitos que se califican en el curso: los que tienen docente asignado, en el orden del boletín."""
    ids = AsignacionDocente.objects.filter(curso=curso).values_list("materia_id", flat=True)
    return list(Materia.objects.filter(pk__in=ids).order_by("orden", "nombre"))


def _fila_asistencia(estados, periodo):
    dias = periodo.dias_clase or 0

    def fila(concepto, total):
        pct = round(total * 100 / dias) if dias else 0
        return {"concepto": concepto, "total": total, "pct": pct}

    return [
        fila("Total días clase del periodo", dias) | {"pct": 100 if dias else 0},
        fila("Inasistencias justificadas", estados.count(Asistencia.Estado.EXCUSA)),
        fila("Inasistencias no justificadas", estados.count(Asistencia.Estado.AUSENTE)),
        fila("Total retardos", estados.count(Asistencia.Estado.RETARDO)),
    ]


def _asistencias(mat_ids, periodo):
    qs = Asistencia.objects.filter(matricula_id__in=mat_ids)
    if periodo.fecha_inicio:
        qs = qs.filter(fecha__gte=periodo.fecha_inicio)
    if periodo.fecha_fin:
        qs = qs.filter(fecha__lte=periodo.fecha_fin)
    por_mat = defaultdict(list)
    for mat_id, estado in qs.values_list("matricula_id", "estado"):
        por_mat[mat_id].append(estado)
    return por_mat


def consolidado_asistencia(matricula, periodo):
    return _fila_asistencia(_asistencias([matricula.pk], periodo)[matricula.pk], periodo)


def informes_de(matriculas, periodo):
    """Boletín (InformePeriodo) de cada matrícula en el periodo. Crea los que falten en UNA sola operación."""
    ids = [m.pk for m in matriculas]
    qs = InformePeriodo.objects.filter(periodo=periodo, matricula_id__in=ids).select_related("enviado_por", "aprobado_por")
    informes = {i.matricula_id: i for i in qs}
    faltan = [InformePeriodo(matricula_id=i, periodo=periodo) for i in ids if i not in informes]
    if faltan:
        InformePeriodo.objects.bulk_create(faltan, ignore_conflicts=True)  # si otra persona lo creó a la vez, no pasa nada
        informes = {i.matricula_id: i for i in qs.all()}
    return informes


def construir(matricula: Matricula, periodo, periodos):
    """Boletín de un estudiante. Ver construir_varios."""
    return construir_varios([matricula], periodo, periodos)[0]


def _comunes(informe, curso, matricula, periodo, asistencias):
    docente = informe.enviado_por if informe.enviado_por_id else curso.director
    return {
        "matricula": matricula, "estudiante": matricula.estudiante, "curso": curso, "periodo": periodo,
        "asistencia": _fila_asistencia(asistencias.get(matricula.pk, []), periodo),
        "observaciones": informe.observaciones,
        "informe": informe,
        "firma_docente": docente if informe.estado in ("ENVIADO", "APROBADO") else None,
        "nombre_docente": docente.get_full_name() if docente else "",
        "firma_rector": informe.aprobado_por if informe.aprobado else None,
        "codigo": informe.codigo,
    }


def construir_varios(matriculas, periodo, periodos):
    """
    Boletines de varios estudiantes del MISMO curso con un número fijo de consultas (no una tanda por niño).
    periodo: el periodo del informe. periodos: se recibe por compatibilidad con quien lo llama (no se usa).
    """
    if not matriculas:
        return []
    curso = matriculas[0].curso
    for m in matriculas:
        m.curso = curso  # todas son del mismo curso: evita una consulta por niño
    ids = [m.pk for m in matriculas]
    asistencias = _asistencias(ids, periodo)
    informes = informes_de(matriculas, periodo)
    nuevas = matriculas
    nuevos = {}
    # La foto va dentro del boletín (también al imprimir o guardar en PDF): no depende de otro enlace.
    fotos = {est_id: "data:image/jpeg;base64," + base64.b64encode(bytes(datos)).decode()
             for est_id, datos in FotoEstudiante.objects.filter(
                 estudiante_id__in=[m.estudiante_id for m in matriculas]).values_list("estudiante_id", "datos")}
    if nuevas:
        asignados = {a.materia_id: a.docente for a in AsignacionDocente.objects.filter(curso=curso).select_related("docente", "materia")}
        evidencias = list(EvidenciaAprendizaje.objects.filter(curso=curso).select_related("materia")
                          .order_by("materia__orden", "materia__nombre", "orden", "id"))
        calif = defaultdict(dict)
        for mat_id, ev_id, valor in CalificacionEvidencia.objects.filter(
                matricula_id__in=[m.pk for m in nuevas], periodo=periodo).values_list("matricula_id", "evidencia_id", "valor"):
            calif[mat_id][ev_id] = valor
        calificadas_por_prop = defaultdict(set)  # propósitos con algo calificado (aunque hoy no tengan docente)
        for mat_id, por_ev in calif.items():
            for ev in evidencias:
                if ev.pk in por_ev:
                    calificadas_por_prop[mat_id].add(ev.materia_id)
        for matricula in nuevas:
            mias = calif.get(matricula.pk, {})
            grupos = {}
            for ev in evidencias:
                if ev.materia_id not in asignados and ev.materia_id not in calificadas_por_prop[matricula.pk]:
                    continue
                g = grupos.setdefault(ev.materia_id, {"materia": ev.materia, "docente": asignados.get(ev.materia_id), "evidencias": []})
                valor = mias.get(ev.pk)
                g["evidencias"].append({"evidencia": ev, "texto": ev.texto, "valor": valor, "etiqueta": VALORES.get(valor, "")})
            propositos = list(grupos.values())
            for g in propositos:
                g["logradas"] = sum(1 for e in g["evidencias"] if e["valor"] == "LOGRADO")
                g["total"] = len(g["evidencias"])
            nuevos[matricula.pk] = _comunes(informes[matricula.pk], curso, matricula, periodo, asistencias) | {
                "propositos": propositos, "norma": NORMA_BOLETIN, "entidad": ENTIDAD_BOLETIN,
                "foto": fotos.get(matricula.estudiante_id),
            }
    return [nuevos[m.pk] for m in matriculas]
