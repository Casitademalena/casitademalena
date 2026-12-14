"""
Importar propósitos y evidencias de aprendizaje desde Excel (Propósitos → «Importar desde Excel»).

Una fila por evidencia: Grado | Propósito | Evidencia de aprendizaje | Docente que califica (documento, opcional).
Primero se muestra una vista previa con lo nuevo, lo que ya existe y los errores; solo se guarda al confirmar y si no
hay errores. Reimportar el mismo archivo no duplica nada: una evidencia con el mismo texto, propósito y grado se salta.
"""
from io import BytesIO

from django.db import transaction

from .models import AsignacionDocente, EvidenciaGrado, Grado, Materia
from .propositos import cursos_vigentes, sincronizar_grados

COLUMNAS = ["Grado", "Propósito", "Evidencia de aprendizaje", "Docente que califica (documento, opcional)"]
MAX_FILAS = 5000


def _clave(texto):
    return " ".join(str(texto or "").split()).lower()


def _limpio(texto):
    return " ".join(str(texto or "").split())


def plantilla():
    """La plantilla .xlsx, con la lista de grados de la plataforma y una hoja de instrucciones."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.worksheet.datavalidation import DataValidation

    azul = "1F4E9C"
    grados = list(Grado.objects.order_by("orden").values_list("nombre", flat=True)) or ["Párvulos", "Prejardín", "Jardín", "Transición"]
    wb = Workbook()
    ws = wb.active
    ws.title = "Propósitos y evidencias"
    ws.append(COLUMNAS)
    ejemplo = "Las niñas y los niños construyen su identidad en relación con los otros"
    ws.append([grados[-1], ejemplo, "Acoge y cumple los acuerdos de convivencia del grupo.", ""])
    ws.append([grados[-1], ejemplo, "Resuelve conflictos con el diálogo.", ""])
    borde = Side(style="thin", color="BFBFBF")
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor=azul)
        c.alignment = Alignment(wrap_text=True, vertical="center")
    ws.row_dimensions[1].height = 32
    for fila in ws.iter_rows(min_row=2, max_row=500):
        for c in fila:
            c.alignment = Alignment(wrap_text=True, vertical="top")
            c.border = Border(top=borde, bottom=borde, left=borde, right=borde)
    for col, ancho in zip("ABCD", [18, 48, 55, 26]):
        ws.column_dimensions[col].width = ancho
    for c in ws["D"][1:500]:
        c.number_format = "@"
    ws.freeze_panes = "A2"
    dv = DataValidation(type="list", formula1='"' + ",".join(grados) + '"', allow_blank=False, showErrorMessage=True,
                        errorTitle="Grado", error="Elige uno de los grados de la lista.",
                        promptTitle="Grado", prompt="Se carga en todos los cursos de ese grado.")
    ws.add_data_validation(dv)
    dv.add("A2:A500")

    ins = wb.create_sheet("Instrucciones")
    textos = [
        ("Cómo llenar la plantilla", True),
        ("Una fila por cada evidencia de aprendizaje. Si un propósito tiene 4 evidencias, son 4 filas con el mismo propósito.", False),
        ("Grado: " + ", ".join(grados) + ". Todos los cursos del grado llevan los mismos propósitos y evidencias.", False),
        ("Propósito: el texto del propósito. Si ya existe en la plataforma se usa ese; si no, se crea. Escríbelo igual en todas sus filas.", False),
        ("Evidencia de aprendizaje: el texto de la evidencia. El orden de las filas es el orden en el boletín.", False),
        ("Docente que califica (opcional): número de documento del docente. Vacío: queda el director(a) de grupo de cada curso "
         "o el docente que ya lo tenga.", False),
        ("Al importar", True),
        ("Antes de guardar verás una vista previa con lo nuevo, lo que ya existe y los errores. Solo se guarda si no hay errores.", False),
        ("Si importas el mismo archivo otra vez no se duplica nada: la evidencia con el mismo texto, propósito y grado se salta.", False),
        ("Las filas de ejemplo se pueden borrar o reemplazar.", False),
    ]
    for texto, titulo in textos:
        ins.append([texto])
        celda = ins.cell(ins.max_row, 1)
        celda.alignment = Alignment(wrap_text=True, vertical="top")
        if titulo:
            celda.font = Font(bold=True, size=13, color=azul)
    ins.column_dimensions["A"].width = 110
    salida = BytesIO()
    wb.save(salida)
    return salida.getvalue()


def leer(archivo):
    """
    Lee el Excel y lo revisa contra la plataforma, sin guardar nada.
    Devuelve {"filas": [...], "errores": n, "nuevas": n, "existentes": n, "repetidas": n, "propositos_nuevos": [...]}.
    Cada fila: numero, grado, proposito, evidencia, docente (texto), estado ("nueva", "existe", "repetida", "error"),
    errores (lista) y, si no hay errores, ids para guardar.
    """
    from openpyxl import load_workbook

    from cuentas.backends import normalizar_documento
    from cuentas.models import Usuario

    try:
        wb = load_workbook(archivo, read_only=True, data_only=True)
    except Exception:
        raise ValueError("No se pudo abrir el archivo. Debe ser un Excel (.xlsx), por ejemplo la plantilla descargada.")
    ws = wb["Propósitos y evidencias"] if "Propósitos y evidencias" in wb.sheetnames else wb.worksheets[0]
    filas_excel = ws.iter_rows(values_only=True)
    encabezado = [_clave(c) for c in (next(filas_excel, None) or [])]
    if [_clave(c) for c in COLUMNAS[:3]] != encabezado[:3]:
        raise ValueError("La primera fila debe tener los títulos de la plantilla: " + ", ".join(COLUMNAS[:3]) + ". "
                         "Descarga la plantilla y copia tus datos en ella.")

    grados = {_clave(g.nombre): g for g in Grado.objects.all()}
    materias = {_clave(m.nombre): m for m in Materia.objects.all()}
    existentes = {(e.grado_id, e.materia_id, _clave(e.texto)) for e in EvidenciaGrado.objects.all()}
    docentes = {u.documento: u for u in Usuario.objects.filter(rol="DOCENTE", is_active=True, documento__isnull=False)}
    docentes_usuario = {u.username.lower(): u for u in Usuario.objects.filter(rol="DOCENTE", is_active=True)}

    vistas, filas, propositos_nuevos = set(), [], []
    for numero, valores in enumerate(filas_excel, start=2):
        valores = list(valores or []) + [None] * 4
        grado_t, prop_t, ev_t, doc_t = (_limpio(v) for v in valores[:4])
        if not (grado_t or prop_t or ev_t or doc_t):
            continue
        if len(filas) >= MAX_FILAS:
            raise ValueError(f"El archivo tiene más de {MAX_FILAS} filas. Divídelo en varios archivos.")
        f = {"numero": numero, "grado": grado_t, "proposito": prop_t, "evidencia": ev_t, "docente": doc_t, "errores": []}
        grado = grados.get(_clave(grado_t))
        if not grado_t:
            f["errores"].append("Falta el grado.")
        elif grado is None:
            f["errores"].append(f"El grado «{grado_t}» no existe. Usa: " + ", ".join(g.nombre for g in grados.values()) + ".")
        if not prop_t:
            f["errores"].append("Falta el propósito.")
        elif len(prop_t) > 255:
            f["errores"].append("El propósito es muy largo (máximo 255 letras).")
        if not ev_t:
            f["errores"].append("Falta la evidencia de aprendizaje.")
        docente = None
        if doc_t:
            docente = docentes.get(normalizar_documento(doc_t.removesuffix(".0"))) or docentes_usuario.get(doc_t.lower())
            if docente is None:
                f["errores"].append(f"No hay un docente activo con documento «{doc_t}».")
        if f["errores"]:
            f["estado"] = "error"
            filas.append(f)
            continue
        materia = materias.get(_clave(prop_t))
        if materia is None and _clave(prop_t) not in {_clave(p) for p in propositos_nuevos}:
            propositos_nuevos.append(prop_t)
        clave = (grado.pk, _clave(prop_t), _clave(ev_t))
        if clave in vistas:
            f["estado"] = "repetida"
        elif materia and (grado.pk, materia.pk, _clave(ev_t)) in existentes:
            f["estado"] = "existe"
        else:
            f["estado"] = "nueva"
        vistas.add(clave)
        f.update(grado_id=grado.pk, grado=grado.nombre, materia_id=materia.pk if materia else None,
                 proposito=materia.nombre if materia else prop_t, docente_id=docente.pk if docente else None,
                 docente_nombre=str(docente) if docente else "")
        filas.append(f)
    if not filas:
        raise ValueError("El archivo no tiene filas con datos debajo de los títulos.")
    cuenta = {e: sum(1 for f in filas if f["estado"] == e) for e in ("nueva", "existe", "repetida", "error")}
    return {"filas": filas, "errores": cuenta["error"], "nuevas": cuenta["nueva"], "existentes": cuenta["existe"],
            "repetidas": cuenta["repetida"], "propositos_nuevos": propositos_nuevos}


@transaction.atomic
def guardar(resultado):
    """Guarda una vista previa sin errores. Devuelve (evidencias creadas, propósitos creados, avisos)."""
    if resultado["errores"]:
        raise ValueError("El archivo tiene errores: corrígelos y vuelve a subirlo.")
    creadas, propositos_creados, grados, docentes = 0, 0, set(), {}
    materias = {_clave(m.nombre): m for m in Materia.objects.all()}
    for f in resultado["filas"]:
        if f["estado"] == "error":
            continue
        materia = materias.get(_clave(f["proposito"]))
        if materia is None:
            orden = (Materia.objects.order_by("-orden").values_list("orden", flat=True).first() or 0) + 1
            materia = materias[_clave(f["proposito"])] = Materia.objects.create(nombre=f["proposito"], orden=orden)
            propositos_creados += 1
        grado = Grado.objects.get(pk=f["grado_id"])
        grado.propositos.add(materia)
        grados.add(grado)
        if f["docente_id"]:
            docentes[(grado.pk, materia.pk)] = f["docente_id"]
        ya = EvidenciaGrado.objects.filter(grado=grado, materia=materia)
        if any(_clave(e.texto) == _clave(f["evidencia"]) for e in ya):
            continue  # ya está (otra importación o una fila repetida): no se duplica
        orden = (ya.order_by("-orden").values_list("orden", flat=True).first() or 0) + 1
        EvidenciaGrado.objects.create(grado=grado, materia=materia, texto=f["evidencia"], orden=orden)
        creadas += 1
    avisos = sincronizar_grados(list(grados))
    # El docente indicado califica ese propósito en todos los cursos del grado (año activo en adelante).
    for (grado_id, materia_id), docente_id in docentes.items():
        for curso in cursos_vigentes().filter(grado_id=grado_id):
            AsignacionDocente.objects.update_or_create(curso=curso, materia_id=materia_id, defaults={"docente_id": docente_id})
    return creadas, propositos_creados, avisos
