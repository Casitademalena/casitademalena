// Recibe la copia de seguridad diaria de la plataforma y la guarda en tu Google Drive.
// Pega este código en https://script.google.com (Proyecto nuevo) y sigue las instrucciones del README.

const CLAVE = 'PEGA-AQUI-TU-CLAVE';   // la misma que pongas en RESPALDO_CLAVE en Railway
const CARPETA = 'Copias de seguridad - Plataforma';   // se crea sola en tu Drive
const DIAS_A_GUARDAR = 60;   // las copias más viejas van a la papelera de Drive

function doPost(e) {
  let pedido;
  try {
    pedido = JSON.parse(e.postData.contents);
  } catch (err) {
    return responder({ ok: false, error: 'pedido inválido' });
  }
  if (CLAVE === 'PEGA-AQUI-TU-CLAVE' || pedido.clave !== CLAVE) {
    return responder({ ok: false, error: 'clave incorrecta' });
  }
  const carpeta = obtenerCarpeta();
  const blob = Utilities.newBlob(Utilities.base64Decode(pedido.datos), pedido.tipo, pedido.nombre);
  const archivo = carpeta.createFile(blob);
  borrarViejas(carpeta);
  return responder({ ok: true, id: archivo.getId() });
}

function obtenerCarpeta() {
  const encontradas = DriveApp.getFoldersByName(CARPETA);
  return encontradas.hasNext() ? encontradas.next() : DriveApp.createFolder(CARPETA);
}

function borrarViejas(carpeta) {
  const limite = new Date(Date.now() - DIAS_A_GUARDAR * 24 * 60 * 60 * 1000);
  const archivos = carpeta.getFiles();
  while (archivos.hasNext()) {
    const f = archivos.next();
    if (f.getDateCreated() < limite) f.setTrashed(true);
  }
}

function responder(objeto) {
  return ContentService.createTextOutput(JSON.stringify(objeto)).setMimeType(ContentService.MimeType.JSON);
}

// Ejecuta esta función una vez desde el editor (botón «Ejecutar») para dar permiso y crear la carpeta.
function probar() {
  obtenerCarpeta();
}
