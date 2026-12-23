odoo.define("felcore_fel_pos.recibo", function (require) {
"use strict";
const { _t } = require("@web/core/l10n/translation");
const Registries = require("point_of_sale.Registries");
const ReceiptScreen = require("point_of_sale.ReceiptScreen");
const { onMounted, onWillUnmount, useState } = owl;

const estados = () => ({
    manual: _t("To issue"),
    pending: _t("In progress"),
    processing: _t("In progress"),
    issued: _t("Issued"),
    failed: _t("Error"),
    uncertain: _t("Unverified"),
});

Registries.Component.extend(ReceiptScreen, (Base) => class extends Base {
    setup() {
        super.setup(...arguments);
        if (!this.env.pos.config.fel_facturar) return;

        const pedido = this.currentOrder;
        const referencia = pedido.name;
        this.fel = useState({ texto: "", actualizar: false });
        let intervalo, limite, consulta, fin;

        const detener = () => {
            clearInterval(intervalo);
            clearTimeout(limite);
            intervalo = null;
            consulta = null;
        };
        this.actualizarFel = async () => {
            if (consulta) return;
            // Un reintento manual conserva el plazo original de la pantalla.
            const restante = fin - Date.now();
            if (!intervalo && restante > 0) {
                this.fel.actualizar = false;
                limite = setTimeout(() => {
                    detener();
                    if (!this.fel.texto) this.fel.texto = _t("Status not available");
                    this.fel.actualizar = true;
                }, restante);
                intervalo = setInterval(this.actualizarFel, 3000);
            }
            const actual = {};
            consulta = actual;
            let datos;
            try {
                datos = await this.env.services.rpc({
                    model: "pos.order", method: "fel_pos_estado_por_referencia", args: [referencia],
                }, { shadow: true });
            } catch {
                datos = { estado: false };
            }
            if (actual !== consulta) return;
            consulta = null;
            const { estado, error } = datos;
            this.fel.texto = estados()[estado] || _t("Status not available");
            if (estado === "failed" && error) this.fel.texto += " — " + error;
            if (estado === "pending" || estado === "processing") return;

            detener();
            this.fel.actualizar = estado !== "issued";
            if (estado === "issued") {
                pedido.uiState.fel = datos;
            }
        };
        onMounted(() => {
            fin = Date.now() + 60000;
            this.actualizarFel();
        });
        onWillUnmount(detener);
    }
});
});
