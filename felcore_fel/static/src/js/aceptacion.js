/** @odoo-module **/

function iniciarAceptacion() {
    const formulario = document.getElementById("fel_aceptacion");
    if (!formulario) {
        return;
    }
    const dpi = formulario.querySelector("#fel_dpi");
    const acepta = formulario.querySelector("#fel_acepta");
    const lienzo = formulario.querySelector("canvas");
    const borrar = formulario.querySelector('button[type="button"]');
    const enviar = formulario.querySelector('button[type="submit"]');
    const resultado = document.getElementById("fel_resultado");
    const ctx = lienzo.getContext("2d");
    const escala = window.devicePixelRatio || 1;
    lienzo.width = Math.round(lienzo.clientWidth * escala);
    lienzo.height = Math.round(lienzo.width / 2);
    ctx.lineWidth = 2 * escala;
    ctx.lineCap = "round";
    let puntero = null;
    let firmado = false;

    function limpiar() {
        ctx.fillStyle = "white";
        ctx.fillRect(0, 0, lienzo.width, lienzo.height);
        firmado = false;
        puntero = null;
    }
    limpiar();
    borrar.addEventListener("click", limpiar);

    function trazar(evento) {
        if (evento.pointerId !== puntero) {
            return;
        }
        const rect = lienzo.getBoundingClientRect();
        const x = (evento.clientX - rect.left) * lienzo.width / rect.width;
        const y = (evento.clientY - rect.top) * lienzo.height / rect.height;
        if (evento.type === "pointermove") {
            ctx.lineTo(x, y);
            ctx.stroke();
            firmado = true;
        }
        ctx.beginPath();
        ctx.moveTo(x, y);
    }
    lienzo.addEventListener("pointerdown", (evento) => {
        if (puntero !== null || evento.button !== 0 || enviar.disabled) {
            return;
        }
        puntero = evento.pointerId;
        lienzo.setPointerCapture(puntero);
        trazar(evento);
    });
    lienzo.addEventListener("pointermove", trazar);
    lienzo.addEventListener("lostpointercapture", (evento) => {
        if (evento.pointerId === puntero) {
            puntero = null;
        }
    });

    function firmaPNG() {
        let imagen = lienzo;
        let firma = imagen.toDataURL("image/png");
        while (firma.length >= 300000) {
            const copia = document.createElement("canvas");
            copia.width = Math.floor(imagen.width / 2);
            copia.height = Math.floor(imagen.height / 2);
            copia.getContext("2d").drawImage(imagen, 0, 0, copia.width, copia.height);
            imagen = copia;
            firma = imagen.toDataURL("image/png");
        }
        return firma;
    }

    formulario.addEventListener("submit", async (evento) => {
        evento.preventDefault();
        if (enviar.disabled) {
            return;
        }
        if (!firmado) {
            resultado.className = "alert alert-danger mt-3";
            resultado.textContent = "Firme en el recuadro antes de aceptar.";
            lienzo.focus();
            return;
        }
        enviar.disabled = borrar.disabled = dpi.disabled = acepta.disabled = true;
        resultado.className = "mt-3";
        resultado.textContent = "Enviando su aceptación…";
        try {
            const params = { dpi: dpi.value, firma: firmaPNG(), acepta: acepta.checked };
            const respuesta = await fetch(formulario.action, {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ jsonrpc: "2.0", method: "call", params }),
            });
            const { result } = await respuesta.json();
            if (respuesta.ok && result && result.ok) {
                formulario.hidden = true;
                resultado.className = "alert alert-success mt-3";
                resultado.textContent = "Factura aceptada por " + result.nombre + ".";
                resultado.focus();
                return;
            }
            resultado.textContent = (result && result.error) || "No se pudo aceptar la factura. Inténtelo de nuevo.";
        } catch {
            resultado.textContent = "No se pudo enviar su aceptación. Revise su conexión e inténtelo de nuevo.";
        }
        enviar.disabled = borrar.disabled = dpi.disabled = acepta.disabled = false;
        resultado.className = "alert alert-danger mt-3";
        resultado.focus();
    });
}

if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", iniciarAceptacion);
} else {
    iniciarAceptacion();
}
