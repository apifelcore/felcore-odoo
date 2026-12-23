/** @odoo-module **/

import { _t } from "@web/core/l10n/translation";
import { proxy, untrack, useEffect } from "@odoo/owl";
import { patch } from "@web/core/utils/patch";
import { FeedbackScreen } from "@point_of_sale/app/screens/feedback_screen/feedback_screen";
import { GeneratePrinterData } from "@point_of_sale/app/utils/printer/generate_printer_data";

patch(GeneratePrinterData.prototype, {
    generateReceiptData() {
        const data = super.generateReceiptData(...arguments);
        data.extra_data.fel = this.config.fel_facturar && this.order.uiState.fel;
        return data;
    },
});

const estados = () => ({
    manual: _t("To issue"),
    pending: _t("In progress"),
    processing: _t("In progress"),
    issued: _t("Issued"),
    failed: _t("Error"),
    uncertain: _t("Unverified"),
});

patch(FeedbackScreen.prototype, {
    setup() {
        super.setup(...arguments);
        if (!this.pos.config.fel_facturar) return;

        this.fel = proxy({ texto: "", actualizar: false });
        let intervalo, limite, consulta, fin;

        const detener = () => {
            clearInterval(intervalo);
            clearTimeout(limite);
            intervalo = null;
            consulta = null;
        };
        this.actualizarFel = async () => {
            if (consulta) return;
            const pedido = this.currentOrder;
            const referencia = pedido.pos_reference;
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
                datos = await this.env.services.orm.silent.call(
                    "pos.order", "fel_pos_estado_por_referencia", [referencia]
                );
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
        useEffect(() => {
            // FeedbackScreen desactiva loading al terminar props.waitFor.
            if (this.loading()) return;
            fin = Date.now() + 60000;
            untrack(this.actualizarFel);
            return detener;
        });
    }
});
