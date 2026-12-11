"""Catálogo de módulos: título, icono y descripción. El color se define en el CSS (.mod-<clave>)."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Modulo:
    clave: str
    titulo: str
    icono: str
    descripcion: str


_LISTA = [
    # --- Módulos de acudientes ---
    Modulo("boletines", "Boletines", "file-text", "Informe descriptivo por dimensiones de cada periodo"),
    Modulo("parciales", "Notas parciales", "clipboard-list", "Actividades, talleres y evaluaciones"),
    Modulo("tareas", "Tareas y actividades", "calendar", "Calendario con lo que hay que entregar"),
    Modulo("observador", "Observador", "eye", "Reconocimientos, compromisos y anotaciones"),
    Modulo("asistencia", "Asistencia", "user-check", "Inasistencias, excusas y llegadas tarde"),
    Modulo("prematricula", "Prematrícula", "graduation-cap", "Continuidad para el próximo año"),
    Modulo("datos", "Datos del estudiante", "user", "Documento, curso y matrícula"),
    Modulo("mensajes", "Mensajes", "message", "Comunicación privada entre el colegio y la familia"),
    Modulo("pagos", "Pagos de pensión", "wallet", "Meses pagados y pendientes"),
    Modulo("certificados", "Certificados de estudio", "award", "Constancias de que estudia o estudió en el colegio"),
    Modulo("documentos", "Documentos del colegio", "folder", "Circulares, manual de convivencia y más"),
    # --- Módulos solo para docentes y administrativos ---
    Modulo("calificar", "Calificar un curso", "pencil", "Registra una nota parcial para todo el curso de una vez"),
    Modulo("ver_parciales", "Ver notas parciales", "clipboard-list", "Año → curso → niño: las notas parciales que registraste"),
    Modulo("tomar_asistencia", "Tomar asistencia", "user-check", "Marca faltas, excusas y retardos del día"),
    Modulo("firma", "Mi firma", "pencil", "Tu firma en imagen: se pone sola en boletines y certificados"),
    Modulo("docentes", "Docentes", "users", "Asigna cursos, dimensiones y dirección de grupo"),
    Modulo("familias", "Familias y vínculos", "link", "Asigna estudiantes a la cuenta de cada acudiente"),
    Modulo("estudiantes", "Estudiantes y matrículas", "users", "Fichas, fotos y matrículas"),
    Modulo("usuarios", "Usuarios", "id-card", "Cuentas de acudientes, docentes y administrativos"),
    Modulo("estructura", "Cursos y periodos", "layers", "Año lectivo, cursos, materias y periodos"),
    Modulo("exportar", "Exportar a Excel", "download", "Listados y notas por periodo o año completo"),
    Modulo("configuracion", "Logo y nombre", "sliders", "Personaliza la identidad del colegio"),
    Modulo("admin", "Administración avanzada", "shield", "Todas las tablas del sistema"),
]

MODULOS = {m.clave: m for m in _LISTA}

# Trazos SVG (viewBox 24x24, estilo línea)
ICONOS = {
    "file-text": '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><path d="M14 2v6h6M16 13H8M16 17H8M10 9H8"/>',
    "clipboard-list": '<rect x="8" y="2" width="8" height="4" rx="1"/><path d="M16 4h2a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2h2M12 11h4M12 16h4M8 11h.01M8 16h.01"/>',
    "calendar": '<rect x="3" y="4" width="18" height="18" rx="2"/><path d="M16 2v4M8 2v4M3 10h18"/>',
    "eye": '<path d="M2 12s3-7 10-7 10 7 10 7-3 7-10 7-10-7-10-7z"/><circle cx="12" cy="12" r="3"/>',
    "user-check": '<path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="m16 11 2 2 4-4"/>',
    "graduation-cap": '<path d="M22 10 12 5 2 10l10 5 10-5z"/><path d="M6 12v5c3 3 9 3 12 0v-5"/>',
    "user": '<path d="M19 21v-2a4 4 0 0 0-4-4H9a4 4 0 0 0-4 4v2"/><circle cx="12" cy="7" r="4"/>',
    "pencil": '<path d="M12 20h9"/><path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4z"/>',
    "link": '<path d="M10 13a5 5 0 0 0 7.54.54l3-3a5 5 0 0 0-7.07-7.07l-1.72 1.71"/><path d="M14 11a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.71-1.71"/>',
    "users": '<path d="M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M23 21v-2a4 4 0 0 0-3-3.87M16 3.13a4 4 0 0 1 0 7.75"/>',
    "id-card": '<rect x="3" y="5" width="18" height="14" rx="2"/><circle cx="9" cy="11" r="2"/><path d="M15 9h3M15 13h3M6 16c.5-1.5 2-2 3-2s2.5.5 3 2"/>',
    "layers": '<path d="M12 2 2 7l10 5 10-5z"/><path d="m2 17 10 5 10-5M2 12l10 5 10-5"/>',
    "download": '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><path d="m7 10 5 5 5-5M12 15V3"/>',
    "sliders": '<path d="M4 21v-7M4 10V3M12 21v-9M12 8V3M20 21v-5M20 12V3M1 14h6M9 8h6M17 16h6"/>',
    "shield": '<path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/>',
    "arrow-left": '<path d="M19 12H5M12 19l-7-7 7-7"/>',
    "check": '<path d="M20 6 9 17l-5-5"/>',
    "message": '<path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/>',
    "wallet": '<rect x="2" y="5" width="20" height="14" rx="2"/><path d="M2 10h20M16 15h2"/>',
    "award": '<circle cx="12" cy="8" r="6"/><path d="M15.5 13 17 22l-5-3-5 3 1.5-9"/>',
    "folder": '<path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z"/>',
    "printer": '<path d="M6 9V2h12v7M6 18H4a2 2 0 0 1-2-2v-5a2 2 0 0 1 2-2h16a2 2 0 0 1 2 2v5a2 2 0 0 1-2 2h-2"/><rect x="6" y="14" width="12" height="8"/>',
}
