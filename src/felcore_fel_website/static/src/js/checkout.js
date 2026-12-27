/** @odoo-module **/

import { _t } from "@web/core/l10n/translation";

function iniciarCheckout() {
    const bloque = document.querySelector(".o_felcore_checkout");
    if (!bloque) {
        return;
    }
    const factura = bloque.querySelector("#fel_factura");
    const datos = bloque.querySelector("#fel_datos");
    const receptor = bloque.querySelector("#fel_receptor");
    const validar = bloque.querySelector("button");
    const estado = bloque.querySelector("#fel_estado");
    let requiereNit = bloque.dataset.requiereNit === "1";
    let facturaGuardada = factura.defaultChecked;
    let receptorGuardado = receptor.defaultValue;
    let guardando = null;
    let pendiente = false;
    let error = false;

    function hayCambios() {
        return factura.checked !== facturaGuardada ||
            (factura.checked && receptor.value.trim() !== receptorGuardado);
    }

    async function guardar() {
        const params = { factura: factura.checked, receptor: receptor.value.trim() };
        if (guardando) {
            pendiente = params.factura !== guardando.factura || params.receptor !== guardando.receptor
                ? params : false;
            return;
        }
        guardando = params;
        validar.disabled = true;
        estado.classList.remove("text-danger");
        estado.textContent = _t("Saving…");
        let result;
        try {
            const respuesta = await fetch("/shop/fel", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ jsonrpc: "2.0", method: "call", params }),
            });
            if (respuesta.ok) {
                result = (await respuesta.json()).result;
            }
        } catch {
            result = { error: _t("Check your connection and try again.") };
        }
        error = !result || !result.ok;
        if (!error) {
            requiereNit = requiereNit || result.requiere_nit;
            facturaGuardada = params.factura;
            if (params.factura) {
                receptorGuardado = params.receptor;
            }
        }
        guardando = null;
        if (pendiente) {
            // Una validación pendiente no autoriza consultar otro número.
            const valor = receptor.value.trim();
            const repetir = !factura.checked || !valor ||
                (pendiente.factura && pendiente.receptor === valor);
            pendiente = false;
            if (repetir) {
                return guardar();
            }
        }
        validar.disabled = false;
        if (error) {
            estado.classList.add("text-danger");
            estado.textContent = (result && result.error) || _t("Could not save. Try again.");
        } else if (hayCambios()) {
            estado.textContent = "";
        } else if (requiereNit) {
            window.location.reload();
        } else {
            estado.textContent = result.nombre || (params.factura
                ? _t("Invoice to final consumer (CF).") : _t("Order without invoice."));
        }
    }

    factura.addEventListener("change", () => {
        datos.hidden = !factura.checked;
        if (!factura.checked || !receptor.value.trim()) {
            guardar();
        } else {
            pendiente = false;
            if (!guardando && hayCambios()) {
                estado.classList.remove("text-danger");
                estado.textContent = _t("Validate your NIT or CUI before paying.");
            }
        }
    });
    validar.addEventListener("click", guardar);
    receptor.addEventListener("input", () => {
        estado.textContent = "";
    });
    receptor.addEventListener("blur", () => {
        if (!receptor.value.trim() && (hayCambios() || guardando || error)) {
            guardar();
        }
    });
    receptor.addEventListener("keydown", (evento) => {
        if (evento.key === "Enter") {
            evento.preventDefault();
            guardar();
        }
    });
    document.addEventListener("click", (evento) => {
        if (evento.target.closest('button[name="o_payment_submit_button"], a[name="website_sale_main_button"]')
            && (guardando || error || hayCambios() || requiereNit)) {
            evento.preventDefault();
            evento.stopImmediatePropagation();
            if (!guardando && (!error || !estado.textContent)) {
                estado.classList.remove("text-danger");
                estado.textContent = _t("Validate your NIT or CUI before paying.");
                receptor.focus();
            }
        }
    }, true);
}

if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", iniciarCheckout);
} else {
    iniciarCheckout();
}
