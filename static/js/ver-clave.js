/* «Ojito» para ver la contraseña que se escribe: se agrega solo a cada campo de contraseña. */
(function () {
  "use strict";
  var OJO = '<svg viewBox="0 0 24 24" width="22" height="22" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/></svg>';
  var OJO_TACHADO = '<svg viewBox="0 0 24 24" width="22" height="22" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M2 12s3.6-7 10-7c2 0 3.7.7 5.1 1.6M22 12s-3.6 7-10 7c-2 0-3.7-.7-5.1-1.6"/><path d="M9.9 9.9a3 3 0 0 0 4.2 4.2"/><path d="M3 3l18 18"/></svg>';

  function preparar(campo) {
    if (campo.dataset.ojito) return;
    campo.dataset.ojito = "1";

    var envoltura = document.createElement("span");
    envoltura.className = "clave-envoltura";
    envoltura.style.cssText = "position:relative;display:block;max-width:100%;";
    campo.parentNode.insertBefore(envoltura, campo);
    envoltura.appendChild(campo);
    campo.style.paddingRight = "3rem";
    campo.style.boxSizing = "border-box";
    if (!campo.style.width) campo.style.width = "100%";

    var boton = document.createElement("button");
    boton.type = "button";
    boton.className = "ver-clave";
    boton.style.cssText = "position:absolute;right:.35rem;top:50%;transform:translateY(-50%);" +
      "width:2.5rem;height:2.5rem;display:grid;place-items:center;padding:0;margin:0;" +
      "border:0;background:transparent;color:#4b5563;cursor:pointer;border-radius:8px;";
    envoltura.appendChild(boton);

    function pintar() {
      var visible = campo.type === "text";
      boton.innerHTML = visible ? OJO_TACHADO : OJO;
      boton.setAttribute("aria-label", visible ? "Ocultar contraseña" : "Mostrar contraseña");
      boton.title = visible ? "Ocultar contraseña" : "Mostrar contraseña";
      boton.setAttribute("aria-pressed", visible ? "true" : "false");
    }
    boton.addEventListener("click", function () {
      campo.type = campo.type === "password" ? "text" : "password";
      pintar();
      campo.focus();
    });
    // Al enviar el formulario se vuelve a ocultar, para que el navegador no la trate como texto normal.
    if (campo.form) campo.form.addEventListener("submit", function () { campo.type = "password"; pintar(); });
    pintar();
  }

  function iniciar() {
    var campos = document.querySelectorAll('input[type="password"]');
    for (var i = 0; i < campos.length; i++) preparar(campos[i]);
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", iniciar);
  else iniciar();
})();
