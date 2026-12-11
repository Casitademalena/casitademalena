// Cierre de sesión por inactividad: un minuto antes avisa con un botón «Seguir conectado»;
// si nadie responde, lleva al ingreso para que la pantalla no siga mostrando datos.
(function () {
  "use strict";
  var datos = document.getElementById("sesion-inactividad");
  if (!datos || !window.fetch) return;
  var urlEstado = datos.dataset.estado, urlSeguir = datos.dataset.seguir, urlIngreso = datos.dataset.ingreso;
  var limite = parseInt(datos.dataset.limite, 10) || 900;
  var AVISO_SEG = Math.min(60, Math.floor(limite / 3));
  var temporizador = null, cuenta = null, aviso = null, vence = 0;

  function ahora() { return Date.now() / 1000; }

  function salir() {
    window.location.href = urlIngreso + "?inactividad=1&next=" + encodeURIComponent(location.pathname + location.search);
  }

  function programar(restante) {
    clearTimeout(temporizador);
    vence = ahora() + restante;
    if (restante <= AVISO_SEG) { mostrarAviso(); return; }
    ocultarAviso();
    temporizador = setTimeout(revisar, (restante - AVISO_SEG) * 1000);
  }

  // Pregunta al servidor: quizás la persona siguió trabajando en otra pestaña.
  function revisar() {
    fetch(urlEstado, { credentials: "same-origin", cache: "no-store" })
      .then(function (r) { return r.json(); })
      .then(function (d) { if (!d.activa || d.restante <= 0) salir(); else programar(d.restante); })
      .catch(function () { programar(Math.max(vence - ahora(), 0) || AVISO_SEG); });
  }

  function mostrarAviso() {
    if (!aviso) {
      aviso = document.createElement("div");
      aviso.className = "aviso-sesion";
      aviso.setAttribute("role", "alertdialog");
      aviso.setAttribute("aria-live", "assertive");
      aviso.innerHTML = '<p><strong>¿Sigues ahí?</strong> Por seguridad, tu sesión se cerrará en ' +
        '<span class="aviso-sesion-seg"></span> segundos.</p>' +
        '<button type="button" class="boton">Seguir conectado</button>';
      aviso.querySelector("button").addEventListener("click", seguir);
      document.body.appendChild(aviso);
    }
    aviso.hidden = false;
    clearInterval(cuenta);
    var pintar = function () {
      var s = Math.max(Math.ceil(vence - ahora()), 0);
      aviso.querySelector(".aviso-sesion-seg").textContent = s;
      if (s <= 0) { clearInterval(cuenta); revisar(); }
    };
    pintar();
    cuenta = setInterval(pintar, 1000);
  }

  function ocultarAviso() {
    clearInterval(cuenta);
    if (aviso) aviso.hidden = true;
  }

  function seguir() {
    var token = document.querySelector("input[name=csrfmiddlewaretoken]");
    fetch(urlSeguir, {
      method: "POST", credentials: "same-origin",
      headers: { "X-CSRFToken": token ? token.value : "", "X-Requested-With": "fetch" }
    })
      .then(function (r) { return r.json(); })
      .then(function (d) { if (!d.activa) salir(); else programar(d.restante); })
      .catch(revisar);
  }

  // Al volver a la pestaña o al despertar el computador los relojes pueden haberse atrasado: se revisa ya.
  document.addEventListener("visibilitychange", function () { if (!document.hidden) revisar(); });
  window.addEventListener("pageshow", function (e) { if (e.persisted) revisar(); });

  programar(limite);
})();
