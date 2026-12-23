/** @odoo-module **/

import { _t } from "@web/core/l10n/translation";
import { onMounted, onWillUnmount, useState } from "@odoo/owl";
import { patch } from "@web/core/utils/patch";
import { ReceiptScreen } from "@point_of_sale/app/screens/receipt_screen/receipt_screen";
import { PosOrder } from "@point_of_sale/app/models/pos_order";

patch(PosOrder.prototype, {
    export_for_printing() {
        const datos = super.export_for_printing(...arguments);
        if (this.config.fel_facturar) datos.fel = this.uiState.fel;
        return datos;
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

patch(ReceiptScreen.prototype, {
    setup() {
        super.setup(...arguments);
        if (!this.pos.config.fel_facturar) return;

        const pedido = this.currentOrder;
        const referencia = pedido.pos_reference;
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
        onMounted(() => {
            fin = Date.now() + 60000;
            this.actualizarFel();
        });
        onWillUnmount(detener);
    }
});
