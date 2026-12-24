# Plataforma COLEGIO LA CASITA DE MALENA

Django + SQLite en local (PostgreSQL en producción).

## Puesta en marcha local

```bash
python -m venv venv
venv\Scripts\activate             # Mac/Linux: source venv/bin/activate
pip install -r requirements.txt
python manage.py migrate
python manage.py runserver
```

- Ingreso (todos los roles): http://127.0.0.1:8000/
- Padres → ven sus estudiantes. Docentes y administrativos → llegan a su **panel**.
- Administración avanzada: http://127.0.0.1:8000/admin/

### Probar la demo SIN mezclarla con tus datos (recomendado)

La demo trae 4 años lectivos completos. Para que no se mezcle con tu `db.sqlite3`, úsala en una base aparte (`demo.sqlite3`):

```bash
# Windows (CMD):         set DB_SQLITE=demo.sqlite3
# Windows (PowerShell):  $env:DB_SQLITE="demo.sqlite3"
# Mac/Linux:             export DB_SQLITE=demo.sqlite3
python manage.py migrate
python manage.py cargar_demo
python manage.py runserver
```

Mientras esa variable esté puesta (en esa ventana), todo trabaja sobre `demo.sqlite3`. Cierra la ventana o quita la
variable para volver a tu base real. `python manage.py cargar_demo --por-curso 25` crea cursos de 25 niños (para pruebas de carga).

## Empezar con datos reales (vaciar la demo)

`python manage.py vaciar_plataforma` muestra cuánto se borraría; con `--confirmar` lo borra. Deja **solo los
superusuarios propios** (el «admin» de la demo se borra), los **Datos del colegio** (nombre, NIT, DANE, resolución,
rector(a), logo), los **grados** y los grupos de permisos. Borra todo lo demás: estudiantes, fotos, acudientes,
docentes, administrativos, años lectivos, periodos, cursos, propósitos, evidencias, calificaciones, boletines,
asistencia, observador, tareas, prematrículas, pagos, mensajes, documentos, certificados y las sesiones abiertas.
Si no hay un superusuario propio activo, no borra nada.

En Railway: **primero saca una copia** («copia-diaria» → *Run now*), luego agrega la variable `VACIAR_PLATAFORMA=1`
al servicio web y vuelve a desplegar. Corre **una sola vez** (queda anotado en la configuración del colegio) y desde
ese momento `CARGAR_DEMO` y `REINICIAR_BOLETINES` ya no hacen nada. Luego quita las tres variables.

## Versión 11: importar propósitos y evidencias desde Excel

- **Propósitos** (admin) → botones **«Descargar plantilla»** e **«Importar desde Excel»**. La plantilla tiene una fila por
  evidencia: **Grado**, **Propósito** y **Evidencia de aprendizaje**. Quién califica no va en el archivo: queda el
  director(a) de grupo y se cambia a mano en Panel → Docentes.
- Al subir el archivo sale una **vista previa**: evidencias nuevas, las que ya existen, filas repetidas, propósitos que se
  crearán y los **errores** por fila (grado que no existe, celdas vacías). Nada se guarda hasta
  pulsar «Confirmar e importar», y con errores no se puede confirmar.
- **Reimportar no duplica**: una evidencia con el mismo texto, propósito y grado se salta (sin importar mayúsculas ni espacios).
- Lo importado va al grado y a todos sus cursos del año activo en adelante. Lógica en `academico/importar.py`.

## Versión 10: propósitos por grado

- Los **propósitos y sus evidencias son del grado**, no del curso. Todos los cursos de un grado llevan los mismos.
- **Propósitos** (admin) → se crea el propósito, se marcan los **grados donde se evalúa** y en la tabla de abajo se
  escriben sus evidencias, una por fila y por grado. Ya no están «Agregar a los cursos» ni «Evidencias de aprendizaje nuevas».
- **Grados** (admin) → la lista muestra los propósitos de cada grado; al abrir un grado se marcan sus propósitos y se
  editan sus evidencias.
- Un **curso** toma solo los propósitos y evidencias de su grado al crearlo o al cambiarle el grado. Ya no hay nada de
  propósitos en Cursos (panel ni admin), y «Propósitos y evidencias» del módulo de boletines lleva al grado.
- Quién califica cada propósito: por defecto el director(a) de grupo; se cambia en Panel → Docentes (solo salen los
  propósitos del grado de cada curso).
- Los cambios llegan a los cursos del **año activo y los siguientes**. Los años anteriores no cambian (sus boletines
  quedan como se emitieron). Una evidencia ya calificada no se borra.
- Al actualizar, cada grado toma los propósitos y evidencias que ya tenían sus cursos del año activo; no se pierde
  ninguna calificación ni boletín (lógica en `academico/propositos.py`).

## Versión 9: módulo de cursos, personas autorizadas y foto en el boletín

- **Cursos** (Panel → Administración, solo rectoría y secretaría): por año, crear un curso, cambiar sus datos, marcar
  sus propósitos y **agregar o quitar niños**. Si el niño ya tiene calificaciones, asistencia o pagos en el curso, al
  quitarlo queda «Retirado» y se conserva su historial. Reemplaza al antiguo módulo «Cursos y periodos»; los periodos
  se ajustan desde el botón «Periodos del año».
- Se quitó del módulo de boletines el botón «Copiar cursos, propósitos y evidencias a otro año».
- **Boletín**: sale la foto del niño y «Secretaría de Educación de Floridablanca» va en su propio renglón, sin partirse.
- **Prematrícula**: el colegio llega hasta Transición, así que los niños de Transición no tienen aviso ni módulo de
  prematrícula para el año siguiente. Los demás solo pueden pedir grados posteriores al actual.
- **Nacionalidad** del niño (ficha, datos que ven las familias, Excel y copia de seguridad).
- **Acudientes**: dirección de residencia, contacto de emergencia y personas autorizadas para recoger a los niños
  (Usuarios → acudiente).
- **Personas autorizadas** (Panel → Académico): cada docente ve, por curso, los acudientes, el contacto de emergencia
  y las personas autorizadas para recoger a cada niño.

## Versión 8: propósitos y evidencias de aprendizaje

- Los boletines ya no se organizan por **dimensiones y logros** sino por **propósitos** con sus **evidencias de aprendizaje**.
  Cada evidencia se califica **Logrado** o **En proceso** (sin notas numéricas). El propósito no se califica.
- Las **evidencias son parte del propósito** y la **rectoría o la secretaría** las crean en el mismo formulario, con las
  que necesiten:
  - **Propósitos** (admin) → *Añadir propósito*: nombre, cursos donde se evalúa, evidencias (una por línea) y docente
    que lo califica. Las evidencias que ya existen se ven y se editan en la tabla de abajo.
  - **Cursos** (admin) → al crear o editar un curso: se marcan **varios propósitos**; en «Propósitos nuevos» se escribe
    el propósito y debajo sus evidencias con guion (`- …`); y en la tabla «Evidencias de aprendizaje del curso» se
    agregan evidencias a cualquier propósito.
  - Panel → Boletines → curso → **Propósitos y evidencias**: lo mismo desde el panel, y copiar de otro curso.
  - Una evidencia que ya tiene calificaciones no se puede borrar (el boletín la necesita).
- El **director(a) de grupo** ve en cada niño todos los propósitos y evidencias del curso, aunque no los tenga asignados
  y aunque aún no estén calificados, antes de firmar y enviar. Solo califica los suyos.
- El encabezado del boletín cita: «Resolución de Funcionamiento No. 17776 de 2000; Resolución No. 4645 de 2018 y Resolución No. 1679 de 2026. Secretaría de Educación de Floridablanca» (se cambia en `academico/models.py`, `NORMA_BOLETIN`). Los certificados siguen mostrando la resolución de «Datos del colegio».
- Se retiraron los módulos de **notas parciales** («Notas parciales» de las familias, «Calificar un curso» y
  «Ver notas parciales» del panel).

Qué pasa con los datos al actualizar: `python manage.py migrate` **borra las tablas del formato anterior** (notas
numéricas, logros, calificaciones de logros, notas parciales y su historial). Ya no existe el «formato anterior» del boletín.
Antes de publicar, saca una copia (Railway → «copia-diaria» → *Run now*).

**Demo nuevo para los niños que ya están** (borra todos los boletines y calificaciones, y las dimensiones viejas;
deja los 3 propósitos del preescolar con sus evidencias, calificaciones Logrado / En proceso y boletines aprobados
en los periodos ya cerrados): `python manage.py reiniciar_boletines --confirmar`. En Railway: agrega la variable
`REINICIAR_BOLETINES=1` y vuelve a desplegar; corre **una sola vez** (queda anotado en la configuración del colegio, así
que un nuevo despliegue no borra lo que califiquen los docentes). Luego quita la variable.
Las tareas que estaban en una dimensión vieja pasan al propósito más parecido.
No toca estudiantes, acudientes, docentes, cursos, asistencia, pagos, mensajes ni certificados.

## Actualizar a la versión 7 (desde la v4, v3, v2 o v1)

Reemplaza la carpeta del proyecto **conservando tu archivo `db.sqlite3`** y ejecuta:

```bash
pip install -r requirements.txt          # ahora pide Django 5.1 o superior
python manage.py migrate                 # no borra nada (ver abajo)
python manage.py crear_grupos            # deja los permisos de Secretaría y Docentes como en la v4
```

Qué cambia al migrar a la v5:
- Las cédulas ya guardadas quedan sin puntos ni espacios (para poder ingresar con ellas). No se borra nada.

Qué cambia al migrar a la v4:
- Se crea la tabla de intentos fallidos de ingreso (para el bloqueo por fuerza bruta) y un índice para que las listas de cursos carguen más rápido.
- Al grupo «Docentes» se le quitan los permisos de editar logros, calificaciones de logros y notas **desde el admin de Django**.
  Los docentes siguen calificando exactamente igual desde el panel (Panel → Boletines → curso → niño). Ningún dato se borra.
- Si vienes de la v1 o v2, también corren las conversiones de la v3 (descritas abajo).

## Actualizar a la versión 3 (historial)

Reemplaza la carpeta del proyecto **conservando tu archivo `db.sqlite3`** y ejecuta:

```bash
pip install -r requirements.txt
python manage.py migrate                 # convierte los datos; no borra nada
python manage.py crear_grupos            # permisos de los módulos nuevos
python manage.py cargar_demo             # opcional: datos de ejemplo de preescolar
```

Qué hace `migrate` con lo que ya tenías:
- Los logros que estaban por grado y periodo pasan a cada curso de ese grado (un logro con el mismo texto en varios
  periodos queda una sola vez, porque ahora los logros valen para todo el año). Las calificaciones se conservan con su periodo.
- Los boletines de periodos que ya estaban «publicados» quedan **aprobados**, para que las familias los sigan viendo.
- Las notas en escala 1.0–5.0 (versión 1) pasan a 0–100.

Para empezar de cero con la demo, también puedes borrar `db.sqlite3` y correr `migrate` y `cargar_demo`.
Si quieres conservar un propósito pero que no aparezca al crear cursos ni al asignar docentes, desmárcalo como «activo» en Propósitos.

## Cuando un niño sale del colegio

En Administración → Estudiantes → el niño, desmarca **Activo** y guarda. Las cuentas de sus acudientes se cierran
(ya no pueden ingresar ni les llegan avisos por correo), salvo las de quienes tienen otro niño activo. No se borra nada:
notas, boletines y pagos quedan guardados. Si el niño vuelve, marca **Activo** otra vez y sus acudientes entran con la
misma clave. Requiere `python manage.py migrate` (agrega un campo; no borra nada).

## Años anteriores (versión 7)

En Boletines, la familia ve una fila «Años en el colegio» con cada año que el niño estuvo (p. ej. 2026 · Transición,
2025 · Jardín…). Al elegir un año se ven e imprimen sus boletines aprobados (cada uno trae su asistencia del periodo).
Solo aparecen años con boletines aprobados y solo de los niños vinculados a esa familia.
También se corrigió que los mensajes abiertos siguieran contando como «sin leer».

## Celular (versión 6)

Se revisaron en tamaño celular las pantallas de familias, docentes y administración. En pantallas pequeñas el boletín
se muestra como tarjetas (un logro debajo del otro), los formularios de logros se apilan, la tabla de pagos deja fija la
columna de nombres al deslizar los meses, y botones, casillas y campos tienen tamaño cómodo para el dedo (los campos
usan letra de 16 px para que el iPhone no haga zoom al escribir). El boletín impreso no cambia.

## Ingreso con cédula (versión 5)

- Todos ingresan con su **número de cédula** (sin puntos; si la escriben con puntos o espacios también funciona) y su contraseña.
- El **nombre de usuario sigue funcionando** como respaldo: sirve para el superusuario y para quien aún no tenga cédula registrada.
  Para que alguien entre con cédula, escríbela en Admin → Usuarios → campo «Documento».
- **Olvidé mi contraseña**: se pide el correo; llega un enlace para crear una nueva (y el correo le recuerda su cédula).
  Por eso cada acudiente necesita un correo registrado.
- **Correo de bienvenida**: al crear un usuario en Admin → Usuarios le llega un correo con su usuario, su contraseña inicial
  y el enlace de ingreso. Sale una sola vez, al crear; al editar no se envía nada. Si no tiene correo o el envío falla,
  la cuenta queda creada y sale un aviso en pantalla (`cuentas/bienvenida.py`).
  - Para las cuentas que **ya existían**: Admin → Usuarios → seleccionarlas → acción «Enviar correo de bienvenida». Muestra a
    cuántas les llegará y pide confirmar. A cada cuenta se le envía una sola vez. Si la contraseña todavía es la cédula, va en
    el correo; si la persona ya la cambió, el correo no trae contraseña y le explica cómo recuperarla.
- **Contraseña**: mínimo 6 caracteres; puede ser el mismo número de cédula. Se rechazan las muy comunes («123456») y las
  parecidas al nombre. Se ajusta en `config/settings.py` (`AUTH_PASSWORD_VALIDATORS`).
- El bloqueo por intentos fallidos cuenta la cuenta, no lo que se escribe: alternar cédula y usuario no da más intentos.

## Usuarios de demo (clave de todos: `Demo-12345-xyz`)

La demo tiene 4 años lectivos (3 terminados y el actual), cada uno con 4 periodos, los 4 niveles (Párvulos, Prejardín,
Jardín y Transición), 9 propósitos, 56 niños y 6 docentes. Las evidencias de aprendizaje se crearon el primer año y se copiaron a los siguientes.

| Cédula     | Usuario      | Rol            | Qué probar |
|------------|--------------|----------------|------------|
| `91000001` | `padre1`     | Acudiente      | Sofía: estuvo los **4 años** (Párvulos → Prejardín → Jardín → Transición). Mateo: 3 años, hoy en Jardín |
| `91000002` | `madre2`     | Acudiente      | Valentina (llegó en Jardín), con 2 meses de pensión pendientes |
| `91000004` | `madre4`     | Acudiente      | Tomás (Párvulos) |
| `91000005` | `padre5`     | Acudiente      | Isabella (Prejardín) |
| `91000003` | `padre3`     | Acudiente      | Cuenta sin vincular: mensaje de espera |
| `63000011` | `docente`    | Docente        | Directora de Transición: califica, ve todo el boletín del curso, firma y envía (hay un boletín devuelto) |
| `63000012` | `docente2`   | Docente        | Directora de Jardín |
| `63000013` | `docente3`   | Docente        | Directora de Prejardín (periodo 3 a medio calificar) |
| `63000014` | `docente4`   | Docente        | Directora de Párvulos |
| `63000015` | `docente5`   | Docente        | Inglés en los 4 cursos |
| `63000016` | `docente6`   | Docente        | Educación física (Dimensión Corporal) en los 4 cursos |
| `63000002` | `rectora`    | Administrativo | Aprueba y firma boletines (Transición y Párvulos tienen el periodo 3 esperando), certificados |
| `63000001` | `secretaria` | Administrativo | Docentes, pagos, certificados, documentos, familias, exportar |
| —          | `admin`      | Superusuario   | Todo (entra con su usuario) |

## Módulos

Todo se navega igual: **año → curso → niño**. Cada niño aparece una sola vez y, dentro de él,
todos sus propósitos con el docente que los califica.

| Módulo | Acudiente | Docente | Administrativo |
|---|---|---|---|
| Boletín (propósitos → evidencias de aprendizaje: Logrado / En proceso, resoluciones del colegio, asistencia, observaciones, firmas, código de verificación) | ve los periodos publicados e imprime/guarda PDF | califica las evidencias de sus propósitos; el director(a) ve todo el boletín del curso | crea propósitos y evidencias; todo; imprime los boletines del curso |
| Docentes | — | — | lista de docentes → marca sus propósitos por curso y la dirección de grupo |
| Estudiantes (ficha) | — | ficha de los niños de sus cursos | ficha completa con acudientes y pensiones |
| Mensajería | lee y responde **solo a quien le escribió** | escribe a todo el curso o a familias escogidas | igual, y a todos los cursos |
| Pagos de pensión | ve meses pagados/pendientes y recibe el aviso | — | tabla por curso: un clic marca/desmarca; recordatorio por correo |
| Certificados de estudio | ve e imprime los emitidos | — | «estudia actualmente» o «estudió» (años, grados y periodos); vista previa y luego «Autorizar» (hasta entonces la familia no lo ve); número y código de verificación |
| Documentos del colegio | ve/descarga | ve/descarga | sube PDF/Word/Excel/imagen, elige quién lo ve y si es de un curso |
| Tareas, observador, asistencia, prematrícula | consulta | registra por curso | todo |

### Reglas importantes

- **Flujo del boletín** (por niño y periodo): los docentes califican las evidencias de sus propósitos → el **director de grupo**
  revisa todo el boletín, firma y envía (solo si todas las evidencias están calificadas) → la **rectoría/administración** aprueba y firma → la familia lo ve
  y recibe un correo. La administración también puede devolverlo con un motivo. Hay botones para enviar y aprobar
  todo un curso de una vez. Una vez enviado, el docente ya no puede cambiarlo, salvo que se lo devuelvan.
- **Firmas**: cada docente o administrativo sube su firma en *Panel → Mi firma* (foto en papel blanco; el fondo se quita solo).
  Se pone sola en el boletín al firmar/aprobar y en los certificados que genere.
- **4 periodos**: al crear un año lectivo se crean solos sus 4 periodos (ajusta fechas y días de clase en *Periodos*).
- **Evidencias por curso y año**: son las mismas en los 4 periodos. Se copian de otro curso (Propósitos y evidencias →
  «Copiar») o todo el año a otro con *Boletines → Copiar cursos, propósitos y evidencias a otro año* (no sobrescribe nada).
- **Valoración**: cada evidencia es «Logrado» o «En proceso». No hay promedios ni puesto en el boletín nuevo.
- **Pensiones**: solo generan aviso los meses ya iniciados (el actual y los anteriores) que no estén marcados.
  Los meses futuros nunca generan aviso. Los meses que se cobran se configuran por año en *Configuración de pensiones*
  (por defecto febrero a noviembre). Una matrícula puede marcarse «exenta de pensión».
- Para enviar los recordatorios de pensión automáticamente cada mes: `python manage.py enviar_recordatorios_pago` (con cron o el programador de tareas).
- **Mensajes**: un envío a un curso crea una conversación privada por niño; el aviso por correo no incluye el contenido.
- **Datos del colegio** (NIT, DANE, resolución, rector(a), dirección): en Panel → Datos del colegio. Salen en boletines y certificados.

## Notas de diseño

- **Fotos de estudiantes**: se guardan dentro de la base de datos (no en carpetas) y NO tienen enlace público:
  solo las ve el acudiente vinculado, el docente del curso y los administrativos. Entran en las copias de seguridad de la base de datos.
- **Logo**: se guarda también en la base de datos; es público porque se necesita en la pantalla de ingreso.
- **Prematrícula**: abre el año siguiente marcando «prematrícula abierta» en *Años lectivos*. Para sugerir el grado siguiente,
  crea los *Grados* y asígnalos a los *Cursos*.

## Seguridad (versión 4)

- **Ingreso**: 5 claves erradas seguidas para un mismo usuario (o 30 desde una misma conexión) bloquean el ingreso 15 minutos.
  Para desbloquear antes, borra sus intentos en Admin → Intentos fallidos de ingreso. El admin de Django usa el mismo ingreso.
- **Robots** (versión 7.1): si al ingresar o en «Olvidé mi contraseña» alguien llena una casilla invisible, envía el
  formulario en menos de un segundo o hace 10 intentos fallidos en un minuto, se bloquea **su conexión (IP) 24 horas**
  y se avisa por correo a los superusuarios. Nunca se bloquea la cuenta atacada (las cédulas no son secretas).
  Desbloquear: Admin → Conexiones bloqueadas (robots) → «Desbloquear».
- **Docentes**: solo ven y califican sus cursos; ya no pueden entrar por dirección directa al admin de logros, calificaciones ni notas.
- **Secretaría**: no puede darse permisos de superusuario, ni ver o cambiar la cuenta o contraseña del superusuario.
- **Archivos**: los documentos se revisan por dentro (un archivo web disfrazado de «.pdf» se rechaza); las imágenes
  (fotos, logo, firmas) se rechazan si tienen más de 60 megapíxeles o no son imágenes reales.
- **Navegador**: el portal no se puede incrustar en otras páginas y solo carga recursos propios (cabeceras CSP y similares).
- **Simultaneidad**: si dos personas aprueban o marcan lo mismo a la vez, solo cuenta una vez; si aprueban un boletín
  mientras un docente lo edita, el docente recibe un aviso y no se pisa nada; los certificados nunca repiten número.
- **Modo de depuración**: solo se enciende con `runserver`. En el servidor queda apagado, y si falta `DJANGO_SECRET_KEY`
  el servidor no arranca (para que nadie pueda falsificar sesiones).

## Pruebas automáticas

```bash
python manage.py test        # 190 pruebas, incluidas las de ataques, simultaneidad y rendimiento
```

## Publicar en Railway

El proyecto ya trae lo necesario: `gunicorn` (servidor), `whitenoise` (sirve el CSS), PostgreSQL con `DATABASE_URL`
y el arranque en `start.sh` (collectstatic → migrate → crear_grupos → primer superusuario/demo → gunicorn).

1. En Railway: *New Project → Deploy from GitHub repo* y elegir este repositorio. Agregar *Database → PostgreSQL*.
2. En el servicio web → *Settings → Deploy → Custom Start Command*: `bash start.sh`.
3. En *Variables* del servicio web:

| Variable | Valor |
|---|---|
| `DATABASE_URL` | `${{Postgres.DATABASE_URL}}` (referencia a la base de Railway) |
| `DJANGO_SECRET_KEY` | una clave larga y aleatoria (nunca la subas al repositorio) |
| `DETRAS_DE_PROXY` | `1` |
| `DJANGO_SUPERUSER_USERNAME` / `DJANGO_SUPERUSER_PASSWORD` / `DJANGO_SUPERUSER_EMAIL` | primer superusuario (no uses «admin») |
| `CARGAR_DEMO` | `1` solo si se quiere la demo (se carga una vez) |

4. *Settings → Networking → Generate Domain*. La dirección `*.up.railway.app` se acepta sola (Railway la entrega en
   `RAILWAY_PUBLIC_DOMAIN`). Para un dominio propio, agrégalo en `DJANGO_ALLOWED_HOSTS` y `DJANGO_CSRF_TRUSTED_ORIGINS`
   (con `https://`).
5. Correo real (recuperar contraseña, avisos y recordatorios): Railway bloquea SMTP en los planes Trial y Hobby, así
   que se envía por la API de [Resend](https://resend.com) (gratis hasta 3.000 correos al mes). Verifica el dominio en
   Resend y define `RESEND_API_KEY` y `DEFAULT_FROM_EMAIL` (p. ej. `La Casita de Malena <info@tudominio>`).

Con `CARGAR_DEMO=1` y un superusuario propio, al «admin» de la demo se le quita la clave. Las demás cuentas de demo
usan la clave pública `Demo-12345-xyz`: no cargues datos reales mientras la demo esté en la base.

## Copia de seguridad diaria en Google Drive

Cada noche la plataforma saca una copia de **todos los datos** y la deja en una carpeta de tu Google Drive:

- `copia_AAAA-MM-DD.xlsx`: un Excel para mirar. Las tres primeras hojas son:
  - **Estudiantes por año**: una fila por niño y año (si estuvo varios años, aparece una vez por año), con su grado,
    curso, datos, acudiente principal (y los demás) y, por propósito y periodo, las evidencias logradas («3 de 5»).
  - **Evidencias por estudiante**: el detalle de ese «3 de 5». Una fila por niño, año y evidencia de aprendizaje
    (con su propósito y el texto completo), y una columna por periodo: «Logrado» (verde), «En proceso» (amarillo)
    o vacío si aún no se califica. Con el filtro de Excel se ve un niño, un curso o un propósito.
  - **Pensiones**: una fila por niño y año, con los meses en columnas: «Pagado» (verde), «No pagado» (rojo),
    «Exento» o vacío si ese mes no se cobra.

  Después vienen las demás tablas, una por hoja, con nombres en lugar de números (p. ej. el niño y el curso de cada
  nota). Las fotos, firmas y documentos aparecen como «(archivo de N KB)».
- `copia_AAAA-MM-DD_completa.jsonl.gz`: la copia completa, con fotos y documentos, para restaurar la plataforma.

Nunca se copian las contraseñas (ni cifradas), las sesiones abiertas ni los intentos de ingreso. Se guardan los
últimos 60 días; las más viejas pasan a la papelera de Drive.

**Por qué un script de Google y no una «cuenta de servicio»:** las cuentas de servicio de Google no tienen espacio
propio en Drive y no pueden guardar archivos en un Drive personal (Gmail). El script corre con tu cuenta, usa tu
espacio, no caduca y no hay que darle tu clave a nadie.

### Paso 1. El script en tu Google Drive (5 minutos, una sola vez)

1. Entra a <https://script.google.com> con la cuenta de Google donde quieres las copias → **Proyecto nuevo**.
2. Borra lo que aparece y pega todo el contenido de [`respaldo/apps_script.gs`](respaldo/apps_script.gs).
3. En la línea `const CLAVE = 'PEGA-AQUI-TU-CLAVE';` cambia el texto por una clave larga inventada
   (p. ej. 30 letras y números al azar). Guárdala: la usarás en el paso 2.
4. Guarda (ícono del disquete). Arriba, elige la función **probar** y pulsa **Ejecutar**. Google pedirá permiso:
   *Revisar permisos* → tu cuenta → *Configuración avanzada* → *Ir a … (no seguro)* → *Permitir*.
   (El aviso sale porque el script es tuyo y no está publicado; solo puede tocar tu Drive.) En tu Drive aparece la
   carpeta «Copias de seguridad - Plataforma».
5. **Implementar → Nueva implementación** → tipo **Aplicación web**. *Ejecutar como*: **Yo**.
   *Quién tiene acceso*: **Cualquier persona**. → **Implementar** y copia la **URL de la aplicación web**
   (empieza por `https://script.google.com/macros/s/…/exec`).

«Cualquier persona» solo significa que la plataforma puede llegar al script; sin la clave, el script no guarda nada.
Si algún día cambias el código del script, usa *Implementar → Gestionar implementaciones → editar → Versión nueva*
para que la URL siga siendo la misma.

### Paso 2. La tarea diaria en Railway (una sola vez)

1. En Railway, en el servicio web: menú **⋯ → Duplicate**. Al nuevo servicio ponle de nombre «copia-diaria».
2. En «copia-diaria» → **Settings**:
   - **Custom Start Command**: `python manage.py respaldo_drive`
   - **Cron Schedule**: `0 8 * * *` (todos los días a las 3:00 a. m. de Colombia; Railway usa hora UTC).
   - En **Networking**, quítale el dominio público si lo copió (no lo necesita).
3. En **Variables** de «copia-diaria» deben estar las mismas del servicio web (`DATABASE_URL`, `DJANGO_SECRET_KEY`,
   `RESEND_API_KEY`…) y además:

| Variable | Valor |
|---|---|
| `RESPALDO_DRIVE_URL` | la URL de la aplicación web del paso 1 |
| `RESPALDO_CLAVE` | la misma clave que pusiste en el script |
| `RESPALDO_AVISO_CORREO` | (opcional) correo que recibe un aviso si una copia falla |

4. **Deploy**. Para probar sin esperar a la noche: en «copia-diaria» → *Deployments* → **Run now** (o redeploy).
   En los registros debe decir «Subido a Google Drive» dos veces y «Copia de seguridad terminada».

En tu computador puedes generar la copia sin Drive: `python manage.py respaldo_drive --carpeta copias`.

### Restaurar desde una copia (técnico)

Sobre una base vacía: `python manage.py migrate` y luego
`python manage.py loaddata copia_AAAA-MM-DD_completa.jsonl.gz`. Las cuentas quedan sin contraseña:
cada persona crea una nueva con «Olvidé mi contraseña» (el superusuario, con `python manage.py changepassword`).

## Antes de producción (pendiente)

- Reemplazar el texto de autorización (`templates/cuentas/consentimiento.html`) por la política oficial, revisada por un abogado.
- Variables de entorno: `DJANGO_SECRET_KEY` (obligatoria), `DJANGO_ALLOWED_HOSTS`, `DB_*`, correo SMTP real (`EMAIL_BACKEND`),
  y `DETRAS_DE_PROXY=1` si el servidor está detrás de Nginx o Cloudflare. **No** definas `DJANGO_DEBUG`.
- PostgreSQL, gunicorn + Nginx con HTTPS (las copias de seguridad diarias ya están: ver arriba).
- Recomendado: verificación en dos pasos para administrativos.
- No cargar la demo en producción y borrar las cuentas de demo (`VACIAR_PLATAFORMA=1`, ver «Empezar con datos reales»).
