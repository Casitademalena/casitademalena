import random
from datetime import date, timedelta
from decimal import Decimal
from io import BytesIO

from django.core.management import call_command
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone
from PIL import Image, ImageDraw

from academico.gestion import crear_periodos
from academico.imagenes import procesar_firma, procesar_foto, procesar_logo
from academico.models import (
    AnioLectivo, AsignacionDocente, Asistencia, CalificacionEvidencia, ConfiguracionColegio, Curso, Estudiante,
    EvidenciaAprendizaje, EvidenciaGrado, FotoEstudiante, Grado, InformePeriodo, Materia, Matricula, Observacion, Periodo,
    Prematricula, Tarea, Vinculo,
)
from certificados.models import Certificado
from certificados.views import _detalle, redactar
from cuentas.models import PersonaAutorizada, Usuario
from documentos.models import Documento
from mensajes.models import Envio, Hilo, MensajeHilo
from mensajes.servicio import marcar_leido
from pagos.models import ConfiguracionPension, Pago

CLAVE = "Demo-12345-xyz"


def _retrato(color):
    """Retrato de ejemplo: fondo de color, cabeza y hombros."""
    img = Image.new("RGB", (400, 400), color)
    d = ImageDraw.Draw(img)
    d.ellipse((130, 70, 270, 210), fill=(245, 222, 200))
    d.ellipse((60, 230, 340, 520), fill=(255, 255, 255))
    buf = BytesIO(); img.save(buf, "PNG"); buf.seek(0)
    return buf


def _logo_demo():
    """Logo de ejemplo (una casita azul con puerta roja). El colegio lo reemplaza desde el panel."""
    img = Image.new("RGBA", (400, 300), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.polygon([(40, 150), (200, 30), (360, 150)], fill=(200, 16, 46, 255))
    d.rectangle((80, 150, 320, 270), fill=(31, 78, 156, 255))
    d.rectangle((175, 190, 225, 270), fill=(255, 255, 255, 255))
    d.rectangle((105, 180, 150, 225), fill=(219, 231, 247, 255))
    d.rectangle((250, 180, 295, 225), fill=(219, 231, 247, 255))
    buf = BytesIO(); img.save(buf, "PNG"); buf.seek(0)
    return buf


# Propósitos de la educación inicial y preescolar, con quién los califica en la demo.
# "director" = la directora de cada curso; "comunicacion" y "corporal" = los dos docentes de área.
P_IDENTIDAD = "Las niñas y los niños construyen su identidad en relación con los otros"
P_COMUNICADORES = "Las niñas y los niños son comunicadores activos de sus ideas, sentimientos y emociones"
P_DISFRUTAN = "Las niñas y los niños disfrutan aprender, exploran y se relacionan con el mundo para comprenderlo"
PROPOSITOS = [(P_IDENTIDAD, "corporal"), (P_COMUNICADORES, "comunicacion"), (P_DISFRUTAN, "director")]

# Evidencias de aprendizaje de ejemplo por nivel y propósito. El colegio las reemplaza por las suyas desde
# Panel → Boletines → curso → Propósitos y evidencias, y luego las copia al año siguiente.
EVIDENCIAS = {
    "Párvulos": {
        P_IDENTIDAD: ["Se separa con tranquilidad de su familia al llegar al jardín.", "Reconoce su nombre cuando lo llaman.",
                      "Camina, corre y trepa con seguridad.", "Comparte juguetes con ayuda de la maestra."],
        P_COMUNICADORES: ["Nombra objetos y personas de su entorno.", "Sigue órdenes sencillas.",
                          "Expresa lo que siente con palabras o gestos.", "Disfruta de canciones y rondas."],
        P_DISFRUTAN: ["Explora objetos con todos sus sentidos.", "Reconoce los colores primarios.",
                      "Diferencia grande y pequeño.", "Muestra curiosidad por los animales y las plantas."],
    },
    "Prejardín": {
        P_IDENTIDAD: ["Realiza solo sus hábitos de aseo.", "Comparte y juega en grupo respetando turnos.",
                      "Mantiene el equilibrio en un pie.", "Reconoce las partes de su cuerpo."],
        P_COMUNICADORES: ["Describe imágenes con frases completas.", "Narra lo que hizo en el día.",
                          "Reconoce las vocales.", "Dramatiza personajes de cuentos."],
        P_DISFRUTAN: ["Cuenta objetos hasta el 10.", "Clasifica por color, forma y tamaño.",
                      "Hace preguntas sobre lo que observa.", "Cuida la huerta escolar."],
    },
    "Jardín": {
        P_IDENTIDAD: ["Expresa sus emociones de forma adecuada.", "Trabaja en equipo con respeto.",
                      "Asume pequeñas responsabilidades en el aula.", "Realiza circuitos de obstáculos con coordinación."],
        P_COMUNICADORES: ["Escribe su nombre completo.", "Lee sílabas y palabras sencillas.",
                          "Dibuja la figura humana con sus partes.", "Responde en inglés: What's your name? How old are you?"],
        P_DISFRUTAN: ["Cuenta y escribe números hasta el 50.", "Resuelve sumas sencillas con objetos.",
                      "Ordena secuencias de tres o más pasos.", "Propone ideas para resolver problemas del aula."],
    },
    "Transición": {
        P_IDENTIDAD: ["Acoge y cumple los acuerdos de convivencia del grupo.", "Demuestra seguridad y respeto por sí mismo y por los demás.",
                      "Resuelve conflictos con el diálogo.", "Controla sus movimientos en actividades de coordinación y equilibrio."],
        P_COMUNICADORES: ["Lee con fluidez palabras con combinaciones.", "Crea cuentos cortos con inicio, nudo y final.",
                          "Participa en conversaciones haciendo y respondiendo preguntas.", "Expresa sus emociones a través del arte y la música."],
        P_DISFRUTAN: ["Resuelve problemas sencillos de suma y resta.", "Reconoce el reloj y el calendario para ubicarse en el tiempo.",
                      "Formula hipótesis y las comprueba en experimentos sencillos.", "Explica con sus palabras lo que aprendió en un proyecto."],
    },
}


def plan_de_grados(propositos):
    """
    Propósitos y evidencias de ejemplo en cada grado (Grados → propósitos), y los cursos del año activo los heredan.
    `propositos`: {nombre del propósito: Materia}.
    """
    from academico.propositos import sincronizar_grados
    grados = list(Grado.objects.filter(nombre__in=EVIDENCIAS))
    for g in grados:
        g.propositos.add(*propositos.values())
        if not EvidenciaGrado.objects.filter(grado=g).exists():
            EvidenciaGrado.objects.bulk_create([
                EvidenciaGrado(grado=g, materia=propositos[n], texto=texto, orden=orden)
                for n, lista in EVIDENCIAS[g.nombre].items() for orden, texto in enumerate(lista, start=1)
            ])
    sincronizar_grados(grados)


def _firma_demo(trazos):
    """Firma de ejemplo dibujada (fondo blanco, que se vuelve transparente al procesarla)."""
    img = Image.new("RGB", (520, 160), "white")
    d = ImageDraw.Draw(img)
    d.line(trazos, fill=(20, 40, 120), width=5, joint="curve")
    buf = BytesIO(); img.save(buf, "PNG"); buf.seek(0)
    return buf


def _pdf_demo(texto):
    img = Image.new("RGB", (850, 1100), "white")
    d = ImageDraw.Draw(img)
    d.rectangle((0, 0, 850, 90), fill=(31, 78, 156))
    d.text((40, 35), "COLEGIO LA CASITA DE MALENA", fill="white")
    d.text((40, 140), texto, fill="black")
    buf = BytesIO(); img.save(buf, "PDF"); return buf.getvalue()


NOMBRES = ["Sara", "Martín", "Antonella", "Emiliano", "Mariana", "Jerónimo", "Salomé", "Santiago", "Luciana", "Matías",
           "Gabriela", "Nicolás", "Victoria", "Daniel", "Juliana", "Samuel", "Camila", "Joaquín", "Valeria", "Simón",
           "María José", "Thiago", "Manuela", "Felipe", "Abril", "Sebastián", "Danna", "Agustín", "Paula", "Lucas",
           "Violeta", "Maximiliano", "Elena", "Miguel Ángel", "Amelia", "David", "Renata", "Andrés", "Luna", "Alejandro"]
APELLIDOS = ["Rodríguez", "Martínez", "García", "López", "Hernández", "Sánchez", "Ramírez", "Pérez", "Flórez", "Jaimes",
             "Rueda", "Ardila", "Quintero", "Serrano", "Carvajal", "Mantilla", "Pinzón", "Vargas", "Ortiz", "Becerra",
             "Galvis", "Prada", "Sarmiento", "Duarte", "Rincón", "Cáceres", "Villamizar", "Navarro", "Suárez", "Mejía"]
NIVELES = ["Párvulos", "Prejardín", "Jardín", "Transición"]
COLORES = [(31, 78, 156), (200, 16, 46), (21, 128, 61), (109, 40, 217), (190, 24, 93), (15, 118, 110), (180, 83, 9)]

# Niños con historia fija (mismo documento que en las demos anteriores). cohorte = año en que entró a Párvulos.
# desde = nivel en el que ingresó al colegio (0 = Párvulos). padre1 tiene a Sofía, que estuvo los 4 años.
ESPECIALES = [
    # doc, nombres, apellidos, cohorte (desfase respecto al año actual), desde, habilidad, color
    ("1001", "Sofía", "Gómez Díaz", -3, 0, 96, (31, 78, 156)),
    ("1002", "Mateo", "Gómez Díaz", -2, 0, 90, None),
    ("1003", "Valentina", "Ruiz Mora", -3, 2, 88, (200, 16, 46)),
    ("1004", "Samuel", "Torres León", -3, 0, 82, (21, 128, 61)),
    ("1005", "Emma", "Castro Vargas", -2, 1, 93, (109, 40, 217)),
    ("1006", "Tomás", "Arias Peña", 0, 0, 86, None),
    ("1007", "Isabella", "Mora Rey", -1, 0, 94, (190, 24, 93)),
]


def _valor(rng, base, numero):
    """Valoración de 0 a 100: la habilidad del niño, un poco de variación y algo de progreso a lo largo del año."""
    return Decimal(max(55, min(100, base + rng.randint(-7, 4) + numero)))


class Command(BaseCommand):
    help = ("Carga datos de demostración de preescolar (4 años lectivos con 4 periodos cada uno) para probar en local. "
            "NO usar en producción. Recomendado: DB_SQLITE=demo.sqlite3 para no mezclarla con datos reales.")

    def add_arguments(self, parser):
        parser.add_argument("--por-curso", type=int, default=8, help="Niños por curso (8 por defecto; usa 25 para pruebas de carga).")

    @transaction.atomic
    def handle(self, *args, por_curso=8, **opts):
        call_command("crear_grupos", verbosity=0)
        hoy = timezone.localdate()
        y = hoy.year
        rng_global = random.Random(2026)

        # --- identidad del colegio (datos del boletín; revísalos en «Datos del colegio»)
        cfg = ConfiguracionColegio.objects.get(pk=ConfiguracionColegio.obtener().pk)
        if not cfg.tiene_logo:
            cfg.logo_datos, cfg.logo_actualizado = procesar_logo(_logo_demo()), timezone.now()
        if not cfg.nit:
            cfg.lema = "Liderazgo, Amor y Excelencia"
            cfg.nit, cfg.dane = "39214461-3", "368276001989"
            cfg.resolucion = "N° 4645 del 06 de julio de 2018"
            cfg.direccion, cfg.ciudad = "Carrera 12 # 9-04, Barrio La Ronda I", "Floridablanca, Santander"
            cfg.telefono = "318 920 5448"
            cfg.rector = "Patricia Lozano"
        cfg.save()

        # --- usuarios
        def usuario(username, **campos):
            u, _ = Usuario.objects.get_or_create(username=username, defaults=campos)
            if campos.get("documento") and not u.documento:
                u.documento = campos["documento"]  # demo anterior sin cédula: se la pone para entrar con ella
            u.set_password(CLAVE); u.save()
            return u

        usuario("admin", is_superuser=True, first_name="Admin", last_name="General", email="admin@colegio.local")
        secre = usuario("secretaria", rol="ADMIN", documento="63000001", first_name="Marta", last_name="Rojas", email="secretaria@colegio.local", cargo="Secretaria académica")
        rectora = usuario("rectora", rol="ADMIN", documento="63000002", first_name="Patricia", last_name="Lozano", email="rectora@colegio.local", cargo="Rectora")
        personal = [
            # usuario, nombre, apellido, cargo, curso que dirige
            ("docente", "Carolina", "Pardo", "Directora de grupo", "Transición"),
            ("docente2", "Laura", "Méndez", "Directora de grupo", "Jardín"),
            ("docente3", "Diana", "Suárez", "Directora de grupo", "Prejardín"),
            ("docente4", "Natalia", "Ríos", "Directora de grupo", "Párvulos"),
            ("docente5", "Andrés", "Cárdenas", "Docente de lenguaje e inglés", None),
            ("docente6", "Julián", "Ortiz", "Docente de desarrollo corporal", None),
        ]
        docentes = {}
        for i, (un, nom, ape, cargo, _) in enumerate(personal):
            docentes[un] = usuario(un, rol="DOCENTE", documento=f"630000{11 + i}", first_name=nom, last_name=ape, email=f"{un}@colegio.local", cargo=cargo)
        directores = {nivel: docentes[un] for un, *_, nivel in personal if nivel}
        area = {"comunicacion": docentes["docente5"], "corporal": docentes["docente6"]}
        fisica = area["corporal"]
        papa1 = usuario("padre1", rol="ACUDIENTE", first_name="Luis", last_name="Gómez", documento="91000001", email="padre1@correo.local")
        mama2 = usuario("madre2", rol="ACUDIENTE", first_name="Ana", last_name="Díaz", documento="91000002", email="madre2@correo.local")
        usuario("padre3", rol="ACUDIENTE", first_name="Pedro", last_name="Vega", documento="91000003")
        mama4 = usuario("madre4", rol="ACUDIENTE", first_name="Claudia", last_name="Arias", documento="91000004", email="madre4@correo.local")
        papa5 = usuario("padre5", rol="ACUDIENTE", first_name="Jorge", last_name="Mora", documento="91000005", email="padre5@correo.local")
        call_command("crear_grupos", verbosity=0)
        for n, u in enumerate([rectora, *docentes.values()]):
            if not u.tiene_firma:
                r = random.Random(n)
                trazos = [(20 + k * 55, r.randint(30, 130)) for k in range(9)]
                Usuario.objects.filter(pk=u.pk).update(firma=procesar_firma(_firma_demo(trazos)), firma_actualizada=timezone.now())

        # --- estructura: 4 niveles, 3 propósitos y 4 años lectivos (3 terminados + el actual) + el siguiente
        grados = {n: Grado.objects.get_or_create(nombre=n, defaults={"orden": i})[0] for i, n in enumerate(NIVELES, start=1)}
        dims = {n: Materia.objects.get_or_create(nombre=n, defaults={"orden": i})[0] for i, (n, _) in enumerate(PROPOSITOS, start=1)}
        quien = dict(PROPOSITOS)
        anios = {}
        for k in (-3, -2, -1, 0):
            a, _ = AnioLectivo.objects.get_or_create(nombre=str(y + k), defaults={"activo": k == 0})
            anios[k] = a
        AnioLectivo.objects.filter(pk=anios[0].pk).update(activo=True)
        AnioLectivo.objects.exclude(pk=anios[0].pk).update(activo=False)
        siguiente, _ = AnioLectivo.objects.get_or_create(nombre=str(y + 1), defaults={"prematricula_abierta": True})
        crear_periodos(siguiente)
        ConfiguracionPension.objects.get_or_create(anio=siguiente, defaults={"mes_inicio": 2, "mes_fin": 11})

        periodos, cursos = {}, {}
        for k, a in anios.items():
            crear_periodos(a)
            ya = a.nombre
            fechas = {1: (date(int(ya), 2, 1), date(int(ya), 4, 15), 45), 2: (date(int(ya), 4, 16), date(int(ya), 6, 30), 45),
                      3: (date(int(ya), 7, 15), date(int(ya), 9, 15), 40), 4: (date(int(ya), 9, 16), date(int(ya), 11, 30), 45)}
            for num, (ini, fin, dias) in fechas.items():
                Periodo.objects.filter(anio=a, numero=num, fecha_inicio__isnull=True).update(fecha_inicio=ini, fecha_fin=fin, dias_clase=dias)
                cerrado = k < 0 or num <= 2
                Periodo.objects.filter(anio=a, numero=num).update(cerrado=cerrado)
            periodos[k] = list(Periodo.objects.filter(anio=a).order_by("numero"))
            ConfiguracionPension.objects.get_or_create(anio=a, defaults={"mes_inicio": 2, "mes_fin": 11})
            for nivel in NIVELES:
                c, _ = Curso.objects.get_or_create(anio=a, nombre=f"{nivel} A", defaults={"director": directores[nivel], "grado": grados[nivel]})
                if c.director_id is None or c.grado_id is None:
                    Curso.objects.filter(pk=c.pk).update(director=c.director or directores[nivel], grado=c.grado or grados[nivel])
                cursos[(k, nivel)] = c
                for n, m in dims.items():
                    prof = area.get(quien[n]) or directores[nivel]
                    AsignacionDocente.objects.update_or_create(curso=c, materia=m, defaults={"docente": prof})

        # --- evidencias de aprendizaje: se crean el primer año y se COPIAN a los siguientes (como lo haría el colegio)
        for nivel in NIVELES:
            primero = cursos[(-3, nivel)]
            if not EvidenciaAprendizaje.objects.filter(curso=primero).exists():
                fuente = EVIDENCIAS[nivel]
                EvidenciaAprendizaje.objects.bulk_create([
                    EvidenciaAprendizaje(curso=primero, materia=dims[n], texto=texto, orden=orden)
                    for n, lista in fuente.items() for orden, texto in enumerate(lista, start=1)
                ])
            for k in (-2, -1, 0):
                destino = cursos[(k, nivel)]
                if not EvidenciaAprendizaje.objects.filter(curso=destino).exists():
                    EvidenciaAprendizaje.objects.bulk_create([
                        EvidenciaAprendizaje(curso=destino, materia_id=ev.materia_id, texto=ev.texto, orden=ev.orden)
                        for ev in EvidenciaAprendizaje.objects.filter(curso=cursos[(k - 1, nivel)])
                    ])

        plan_de_grados(dims)

        # --- niños por cohorte: cada cohorte entra a Párvulos un año y sube de nivel cada año
        ninos = []  # (doc, nombres, apellidos, cohorte, desde, habilidad, color)
        ninos += ESPECIALES
        usados = {(n[1], n[2]) for n in ESPECIALES}
        consecutivo = 2000
        for cohorte in range(-6, 1):
            ya_hay = sum(1 for n in ESPECIALES if n[3] == cohorte)
            for i in range(max(0, por_curso - ya_hay)):
                while True:
                    nom = rng_global.choice(NOMBRES)
                    ape = f"{rng_global.choice(APELLIDOS)} {rng_global.choice(APELLIDOS)}"
                    if (nom, ape) not in usados:
                        usados.add((nom, ape)); break
                consecutivo += 1
                desde = 0 if i < por_curso - 2 else rng_global.randint(1, 3)  # algunos llegan en niveles más altos
                color = COLORES[consecutivo % len(COLORES)] if consecutivo % 3 == 0 else None
                ninos.append((str(consecutivo), nom, ape, cohorte, desde, rng_global.randint(70, 97), color))

        matriculas = {}  # (doc, k) -> Matricula
        estudiantes = {}
        for doc, nom, ape, cohorte, desde, habilidad, color in ninos:
            nac = date(y + cohorte - 3, 1 + int(doc) % 12, 1 + int(doc) % 27)
            e, _ = Estudiante.objects.get_or_create(documento=doc, defaults=dict(tipo_documento="RC", nombres=nom, apellidos=ape, fecha_nacimiento=nac))
            estudiantes[doc] = (e, habilidad)
            if color and not e.tiene_foto and cohorte + 3 >= 0:
                FotoEstudiante.objects.update_or_create(estudiante=e, defaults={"datos": procesar_foto(_retrato(color))})
                Estudiante.objects.filter(pk=e.pk).update(foto_actualizada=timezone.now())
            for k in (-3, -2, -1, 0):
                nivel_idx = k - cohorte
                if not (0 <= nivel_idx <= 3) or nivel_idx < desde:
                    continue
                c = cursos[(k, NIVELES[nivel_idx])]
                otra = Matricula.objects.filter(estudiante=e, curso__anio=c.anio).exclude(curso=c).first()
                if otra:  # ya estaba matriculado ese año en otro curso (datos de una demo anterior): se respeta
                    matriculas[(doc, k)] = otra
                    continue
                m, _ = Matricula.objects.get_or_create(estudiante=e, curso=c, defaults={"fecha": date(int(c.anio.nombre), 1, 20)})
                matriculas[(doc, k)] = m
        # Un retiro en el año actual, para ver cómo se ve
        retiro = next((m for (doc, k), m in matriculas.items() if k == 0 and int(doc) > 2000 and m.curso.grado == grados["Prejardín"]), None)
        if retiro and retiro.estado == Matricula.Estado.ACTIVA:
            retiro.estado, retiro.fecha_retiro = Matricula.Estado.RETIRADA, date(y, 6, 15)
            retiro.save()

        # --- valoraciones, notas y boletines (en bloque: miles de registros en segundos)
        ahora = timezone.now()
        evidencias_por_curso = {}
        for ev in EvidenciaAprendizaje.objects.filter(curso__in=cursos.values()).order_by("orden", "id"):
            evidencias_por_curso.setdefault(ev.curso_id, []).append(ev)
        ya_calificados = set(CalificacionEvidencia.objects.filter(matricula__in=[m.pk for m in matriculas.values()])
                             .values_list("matricula_id", "periodo_id").distinct())
        nuevas_calif, informes = [], []
        estado_p3 = {"Transición": "ENVIADO", "Jardín": "APROBADO", "Prejardín": "BORRADOR", "Párvulos": "ENVIADO"}
        for (doc, k), m in matriculas.items():
            if m.estado == Matricula.Estado.RETIRADA:
                continue
            e, habilidad = estudiantes[doc]
            nivel = m.curso.grado.nombre if m.curso.grado else "Transición"
            rng = random.Random(f"{doc}-{k}")
            for p in periodos[k]:
                if k == 0 and p.numero == 4:
                    continue  # el periodo 4 del año actual aún no se califica
                if k == 0 and p.numero == 3 and nivel == "Prejardín" and int(doc) % 2:
                    continue  # Prejardín va a mitad de camino en el periodo 3
                if k == 0 and p.numero == 3 and doc == "1004":
                    continue  # Samuel: pendiente, para ver «falta calificar»
                if (m.pk, p.pk) in ya_calificados:
                    continue
                for ev in evidencias_por_curso.get(m.curso_id, []):
                    logrado = _valor(rng, habilidad, p.numero) >= 80
                    nuevas_calif.append(CalificacionEvidencia(
                        matricula=m, evidencia=ev, periodo=p, registrada_por=m.curso.director,
                        valor=CalificacionEvidencia.Valor.LOGRADO if logrado else CalificacionEvidencia.Valor.EN_PROCESO))
                # Flujo del boletín
                if k < 0 or p.numero <= 2:
                    estado = "APROBADO"
                else:
                    estado = estado_p3[nivel]
                    if doc == "1001":
                        estado = "ENVIADO"  # Sofía: firmado por la docente, falta que la rectora lo apruebe
                obs = ""
                if p.numero == 4 and k < 0:
                    obs = ("Culmina satisfactoriamente el nivel de preescolar. ¡Felicitaciones!" if nivel == "Transición"
                           else f"Es promovido(a) al grado {NIVELES[NIVELES.index(nivel) + 1]}.")
                elif estado != "BORRADOR":
                    obs = rng.choice(["Excelente proceso durante el periodo.", "Avanza con entusiasmo; seguir reforzando la lectura en casa.",
                                      "Muy buena actitud y participación en clase.", "Se destaca por su compañerismo."])
                informes.append(InformePeriodo(
                    matricula=m, periodo=p, estado=estado, observaciones=obs,
                    enviado_por=m.curso.director if estado in ("ENVIADO", "APROBADO") else None,
                    enviado_en=ahora if estado in ("ENVIADO", "APROBADO") else None,
                    aprobado_por=rectora if estado == "APROBADO" else None, aprobado_en=ahora if estado == "APROBADO" else None,
                ))
        CalificacionEvidencia.objects.bulk_create(nuevas_calif, batch_size=1000)
        existentes = set(InformePeriodo.objects.values_list("matricula_id", "periodo_id"))
        InformePeriodo.objects.bulk_create([i for i in informes if (i.matricula_id, i.periodo_id) not in existentes], batch_size=1000)
        # Un boletín devuelto en Transición, para ver el motivo
        dev = InformePeriodo.objects.filter(matricula__curso=cursos[(0, "Transición")], periodo=periodos[0][2], estado="ENVIADO") \
            .exclude(matricula__estudiante__documento="1001").order_by("pk").first()
        if dev and not InformePeriodo.objects.filter(estado="DEVUELTO").exists():
            InformePeriodo.objects.filter(pk=dev.pk).update(estado="DEVUELTO", nota_devolucion="Revisar la observación: está muy corta.")

        # --- familias
        vinculos = [(papa1, "1001", "PADRE"), (papa1, "1002", "PADRE"), (mama2, "1003", "MADRE"), (mama4, "1006", "MADRE"), (papa5, "1007", "PADRE")]
        for acu, doc, par in vinculos:
            Vinculo.objects.get_or_create(acudiente=acu, estudiante=estudiantes[doc][0], defaults=dict(parentesco=par, es_principal=True, verificado_por=secre))
        # Dirección, contacto de emergencia y personas autorizadas para recoger (los ven los docentes del curso).
        familia = {
            papa1: ("Calle 30 # 25-14, Cañaveral, Floridablanca", ("Rosa Gómez", "Abuela", "310 555 0101"),
                    [("Rosa Gómez", "Abuela", "63111222", "310 555 0101"), ("Transportes Los Pinitos", "Ruta escolar", "", "607 634 0000")]),
            mama2: ("Carrera 9 # 4-50, Lagos II, Floridablanca", ("Camilo Díaz", "Tío", "315 555 0202"),
                    [("Camilo Díaz", "Tío", "91222333", "315 555 0202")]),
            mama4: ("Calle 200 # 13-09, Floridablanca", ("Mario Arias", "Abuelo", "300 555 0404"), []),
            papa5: ("Avenida Los Búcaros # 3-120, Bucaramanga", ("Lucía Mora", "Madre", "317 555 0505"),
                    [("Lucía Mora", "Madre", "63555666", "317 555 0505"), ("Gloria Peña", "Vecina", "63777888", "301 555 0606")]),
        }
        for acu, (direccion, (en, ep, et), autorizados) in familia.items():
            Usuario.objects.filter(pk=acu.pk).update(direccion=direccion, emergencia_nombre=en, emergencia_parentesco=ep, emergencia_telefono=et)
            for nombre, parentesco, documento, telefono in autorizados:
                PersonaAutorizada.objects.get_or_create(acudiente=acu, nombre=nombre, defaults=dict(
                    parentesco=parentesco, documento=documento, telefono=telefono))
        Estudiante.objects.filter(documento="1007").update(nacionalidad="Venezolana")
        Prematricula.objects.get_or_create(
            estudiante=estudiantes["1002"][0], anio=siguiente,
            defaults=dict(decision="CONTINUA", grado=grados["Transición"], solicitada_por=papa1, comentarios="Continuamos con mucho gusto."),
        )

        # --- pagos: años anteriores todo pagado; este año algunas familias deben
        if not Pago.objects.exists():
            tope = min(hoy.month, 11)
            pagos = []
            for (doc, k), m in matriculas.items():
                if m.estado == Matricula.Estado.RETIRADA:
                    continue
                debe = 0
                if k == 0:
                    debe = {"1001": 1, "1002": 0, "1003": 2}.get(doc, rng_global.choice([0, 0, 0, 1, 2]))
                ultimo = 11 if k < 0 else tope - debe
                pagos += [Pago(matricula=m, mes=mes, registrado_por=secre) for mes in range(2, ultimo + 1)]
            Pago.objects.bulk_create(pagos, batch_size=1000)

        actuales = {nivel: cursos[(0, nivel)] for nivel in NIVELES}
        sofia, mateo = matriculas[("1001", 0)], matriculas[("1002", 0)]
        jardin = actuales["Jardín"]
        docente = directores["Transición"]

        # --- tareas
        if not Tarea.objects.exists():
            for nivel, c in actuales.items():
                for dias, n, titulo, desc in [
                    (1, P_DISFRUTAN, "Contar objetos de la casa", "Contar y dibujar 10 objetos."),
                    (3, P_COMUNICADORES, "Leer un cuento en familia", "Dibujar el personaje favorito."),
                    (6, P_DISFRUTAN, "Traer material reciclable", "Tubos de papel y tapas."),
                ]:
                    Tarea.objects.create(curso=c, materia=dims[n], titulo=titulo, descripcion=desc, fecha_entrega=hoy + timedelta(days=dias), creada_por=c.director)
                Tarea.objects.create(curso=c, materia=dims[P_IDENTIDAD], titulo="Ropa cómoda para circuito", fecha_entrega=hoy + timedelta(days=2), creada_por=fisica)

        # --- observador
        if not Observacion.objects.exists():
            Observacion.objects.create(estudiante=sofia.estudiante, tipo="POSITIVA", fecha=hoy - timedelta(days=9),
                descripcion="Sofía ayudó con mucho cariño a un compañero nuevo a integrarse al grupo.", registrada_por=docente)
            Observacion.objects.create(estudiante=sofia.estudiante, tipo="ACADEMICA", fecha=hoy - timedelta(days=2),
                descripcion="Le cuesta terminar los dictados con combinaciones.", compromisos="Practicar 10 minutos de lectura en casa.", registrada_por=docente)
            Observacion.objects.create(estudiante=mateo.estudiante, tipo="POSITIVA", fecha=hoy - timedelta(days=4),
                descripcion="Mateo lideró con entusiasmo la presentación del proyecto de emprendimiento.", registrada_por=jardin.director)

        # --- asistencia (este año)
        if not Asistencia.objects.exists():
            registros = []
            for (doc, k), m in matriculas.items():
                if k != 0 or m.estado != "ACTIVA":
                    continue
                r = random.Random(doc)
                for dias in sorted(r.sample(range(3, 60), r.randint(0, 3))):
                    registros.append(Asistencia(matricula=m, fecha=hoy - timedelta(days=dias), estado=r.choice(["AUSENTE", "EXCUSA", "RETARDO"]),
                                                registrada_por=m.curso.director))
            Asistencia.objects.bulk_create(registros, ignore_conflicts=True)

        # --- mensajes: cada directora escribió a su curso; algunas familias respondieron
        if not Envio.objects.exists():
            for nivel, c in actuales.items():
                d = c.director
                env = Envio.objects.create(remitente=d, curso=c, asunto="Salida pedagógica al parque" if nivel == "Transición" else "Reunión de padres de familia",
                                           cuerpo="Queridas familias: les compartimos la información de la próxima actividad. ¡Gracias por su apoyo!")
                mats = list(Matricula.objects.filter(curso=c, estado="ACTIVA").select_related("estudiante"))
                for mat in mats:
                    h = Hilo.objects.create(envio=env, remitente=d, estudiante=mat.estudiante, asunto=env.asunto)
                    MensajeHilo.objects.create(hilo=h, autor=d, cuerpo=env.cuerpo)
                    marcar_leido(h, d)
                    acu = Vinculo.objects.filter(estudiante=mat.estudiante, activo=True).select_related("acudiente").first()
                    if acu:
                        MensajeHilo.objects.create(hilo=h, autor=acu.acudiente, cuerpo=f"¡Gracias, profe! {mat.estudiante.nombres} estará listo(a).")
                env.destinatarios = len(mats)
                env.save()

        # --- documentos
        if not Documento.objects.exists():
            for titulo, cat, texto in [("Manual de convivencia", "MANUAL", "Manual de convivencia (documento de ejemplo)."),
                                       ("Circular: Novenas navideñas", "CIRCULAR", "Invitamos a las familias a las novenas (ejemplo)."),
                                       (f"Lista de útiles {y + 1}", "CIRCULAR", "Lista de útiles escolares para el próximo año (ejemplo).")]:
                datos_pdf = _pdf_demo(texto)
                Documento.objects.create(titulo=titulo, categoria=cat, datos=datos_pdf, tamano=len(datos_pdf), tipo="application/pdf",
                                         nombre_archivo=titulo.lower().replace(" ", "_").replace(":", "") + ".pdf", subido_por=secre)

        # --- certificados: Sofía (estudia actualmente) y un niño que ya terminó el preescolar
        if not Certificado.objects.exists():
            detalle = [_detalle(m) for m in Matricula.objects.filter(estudiante=sofia.estudiante).select_related("curso__anio", "curso__grado").order_by("curso__anio__nombre")]
            Certificado.objects.create(estudiante=sofia.estudiante, tipo="ACTIVO", texto=redactar(sofia.estudiante, "ACTIVO", detalle),
                                       detalle=detalle, emitido_por=rectora)
            egresado = Matricula.objects.filter(curso=cursos[(-1, "Transición")]).select_related("estudiante").first()
            if egresado:
                e = egresado.estudiante
                detalle = [_detalle(m) for m in Matricula.objects.filter(estudiante=e).select_related("curso__anio", "curso__grado").order_by("curso__anio__nombre")]
                Certificado.objects.create(estudiante=e, tipo="HISTORICO", texto=redactar(e, "HISTORICO", detalle), detalle=detalle, emitido_por=secre)

        total = Matricula.objects.filter(curso__in=cursos.values()).count()
        self.stdout.write(self.style.SUCCESS(f"Datos de demo cargados: 4 años ({anios[-3].nombre} a {anios[0].nombre}), "
                                             f"{len(estudiantes)} niños, {total} matrículas, {CalificacionEvidencia.objects.count()} evidencias calificadas."))
        self.stdout.write(f"Se ingresa con la cédula. Clave de todos: {CLAVE}")
        self.stdout.write("  Familias: 91000001 padre1 (Sofía, 4 años en el colegio, y Mateo) · 91000002 madre2 · 91000004 madre4 · 91000005 padre5 · 91000003 padre3 (sin estudiantes)")
        self.stdout.write("  Personal: 63000001 secretaria · 63000002 rectora · 63000011 docente (Transición) · 63000012 docente2 (Jardín) · "
                          "63000013 docente3 (Prejardín) · 63000014 docente4 (Párvulos) · 63000015 docente5 (lenguaje e inglés) · 63000016 docente6 (desarrollo corporal)")
        self.stdout.write("  Superusuario: escribe «admin» (no tiene cédula)")
