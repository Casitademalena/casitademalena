"""
Arma el boletín de un estudiante.

Formato actual (Decreto 1411 de 2022): propósitos → evidencias de aprendizaje, cada una «Logrado» o «En proceso».
El propósito no se califica.

Formato anterior (dimensiones → logros con valoración de 0 a 100): los boletines que se diligenciaron así se siguen
mostrando tal como salieron. Un boletín es del formato anterior si tiene valoraciones numéricas y ninguna
evidencia calificada.
"""
from collections import defaultdict
from decimal import ROUND_HALF_UP, Decimal

from .models import (
    AsignacionDocente, Asistencia, CalificacionEvidencia, CalificacionLogro, EvidenciaAprendizaje, InformePeriodo,
    Logro, Materia, Matricula, NORMA_BOLETIN, Nota, desempeno, letra, texto_escala,
)

VALORES = dict(CalificacionEvidencia.Valor.choices)


def formato_anterior_ids(mat_ids, periodo):
    """Matrículas cuyo boletín de ese periodo quedó en el formato anterior (con valoraciones numéricas)."""
    con_notas = set(Nota.objects.filter(matricula_id__in=mat_ids, periodo=periodo).values_list("matricula_id", flat=True))
    if not con_notas:
        return set()
    con_evidencias = set(CalificacionEvidencia.objects.filter(matricula_id__in=con_notas, periodo=periodo)
                         .values_list("matricula_id", flat=True))
    return con_notas - con_evidencias


def es_formato_anterior(matricula, periodo):
    return matricula.pk in formato_anterior_ids([matricula.pk], periodo)


def propositos_del_curso(curso):
    """Propósitos que se califican en el curso: los que tienen docente asignado, en el orden del boletín."""
    ids = AsignacionDocente.objects.filter(curso=curso).values_list("materia_id", flat=True)
    return list(Materia.objects.filter(pk__in=ids).order_by("orden", "nombre"))


def redondear(valor):
    if valor is None:
        return None
    return Decimal(valor).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def texto(valor):
    """97.50 → "97.5", 100.00 → "100" (para rellenar campos de formulario)."""
    if valor is None:
        return ""
    t = format(redondear(valor), "f")
    return t.rstrip("0").rstrip(".") if "." in t else t


def media(valores):
    valores = [Decimal(v) for v in valores if v is not None]
    if not valores:
        return None
    return redondear(sum(valores) / len(valores))


def celda(valor):
    return {"valor": redondear(valor), "letra": letra(valor) if valor is not None else "", "desempeno": desempeno(valor) if valor is not None else ""}


def promedios_curso(curso, periodo):
    """Promedio de cada matrícula del curso en el periodo (para el puesto)."""
    por_mat = defaultdict(list)
    for mat_id, valor in Nota.objects.filter(matricula__curso=curso, periodo=periodo).values_list("matricula_id", "valor"):
        por_mat[mat_id].append(valor)
    return {m: media(v) for m, v in por_mat.items()}


def _puesto(proms, matricula_id):
    mio = proms.get(matricula_id)
    if mio is None:
        return None
    return 1 + sum(1 for v in proms.values() if v is not None and v > mio)


def puesto(matricula, periodo):
    return _puesto(promedios_curso(matricula.curso, periodo), matricula.pk)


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
    periodos: los periodos publicados (solo los usa el formato anterior, que los muestra como columnas).
    periodo: el periodo del informe.
    """
    if not matriculas:
        return []
    curso = matriculas[0].curso
    for m in matriculas:
        m.curso = curso  # todas son del mismo curso: evita una consulta por niño
    ids = [m.pk for m in matriculas]
    anteriores = formato_anterior_ids(ids, periodo)
    asistencias = _asistencias(ids, periodo)
    informes = informes_de(matriculas, periodo)
    viejos = {r["matricula"].pk: r for r in _construir_anterior(
        [m for m in matriculas if m.pk in anteriores], periodo, periodos, informes, asistencias)}

    nuevas = [m for m in matriculas if m.pk not in anteriores]
    nuevos = {}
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
                "formato": "actual", "propositos": propositos, "norma": NORMA_BOLETIN,
            }
    return [viejos.get(m.pk) or nuevos[m.pk] for m in matriculas]


def _construir_anterior(matriculas, periodo, periodos, informes, asistencias):
    """Boletín del formato anterior (dimensiones → logros con valoración de 0 a 100), tal como se emitió."""
    if not matriculas:
        return []
    curso = matriculas[0].curso
    ids = [m.pk for m in matriculas]
    periodos = [p for p in periodos if p.numero <= periodo.numero]

    valores = defaultdict(lambda: defaultdict(dict))  # matricula → materia → periodo → valor
    for mat_id, materia_id, periodo_id, valor in Nota.objects.filter(
            matricula_id__in=ids, periodo__in=periodos).values_list("matricula_id", "materia_id", "periodo_id", "valor"):
        valores[mat_id][materia_id][periodo_id] = valor

    logros = list(Logro.objects.filter(curso=curso).order_by("materia__orden", "materia__nombre", "orden", "id"))
    calif = defaultdict(dict)
    for c in CalificacionLogro.objects.filter(matricula_id__in=ids, periodo=periodo).only("matricula_id", "logro_id", "valor", "descripcion"):
        calif[c.matricula_id][c.logro_id] = c

    todas_ids = {mid for v in valores.values() for mid in v} | {lg.materia_id for lg in logros}
    materias = list(Materia.objects.filter(pk__in=todas_ids).order_by("orden", "nombre"))
    proms = promedios_curso(curso, periodo)
    escala = texto_escala()

    resultado = []
    for matricula in matriculas:
        mis_valores, mis_calif = valores.get(matricula.pk, {}), calif.get(matricula.pk, {})
        logros_por_materia = defaultdict(list)
        for lg in logros:
            c = mis_calif.get(lg.pk)
            logros_por_materia[lg.materia_id].append({
                "texto": lg.texto, "porcentaje": redondear(lg.porcentaje),
                "valor": redondear(c.valor) if c else None, "descripcion": (c.descripcion if c else "") or "",
            })
        dimensiones = []
        for materia in materias:
            if materia.pk not in mis_valores and materia.pk not in logros_por_materia:
                continue
            fila = [mis_valores.get(materia.pk, {}).get(p.pk) for p in periodos]
            dimensiones.append({
                "materia": materia,
                "celdas": [celda(v) if v is not None else None for v in fila],
                "promedio": media(fila),
                "logros": logros_por_materia.get(materia.pk, []),
            })
        por_periodo = [media([d["celdas"][i]["valor"] if d["celdas"][i] else None for d in dimensiones]) for i in range(len(periodos))]
        resultado.append(_comunes(informes[matricula.pk], curso, matricula, periodo, asistencias) | {
            "formato": "anterior", "periodos": periodos, "dimensiones": dimensiones,
            "promedios": [celda(v) if v is not None else None for v in por_periodo],
            "promedio_general": media(por_periodo),
            "puesto": _puesto(proms, matricula.pk),
            "escala": escala,
        })
    return resultado
