// [[==16]]
odoo.define("felcore_fel_pos.recibo", function (require) {
"use strict";
const Registries = require("point_of_sale.Registries");
const ReceiptScreen = require("point_of_sale.ReceiptScreen");
const { onMounted, onWillUnmount, useState } = owl;
// [[end]]
// [[>=17]]
/** @odoo-module **/

import { onMounted, onWillUnmount, useState } from "@odoo/owl";
import { patch } from "@web/core/utils/patch";
import { ReceiptScreen } from "@point_of_sale/app/screens/receipt_screen/receipt_screen";
// [[end]]
// [[==17]]
import { Order } from "@point_of_sale/app/store/models";

patch(Order.prototype, {
    export_for_printing() {
        const datos = super.export_for_printing(...arguments);
        if (this.pos.config.fel_facturar) datos.fel = this.uiState.fel;
        return datos;
    },
});
// [[end]]
// [[==18]]
import { PosOrder } from "@point_of_sale/app/models/pos_order";

patch(PosOrder.prototype, {
    export_for_printing() {
        const datos = super.export_for_printing(...arguments);
        if (this.config.fel_facturar) datos.fel = this.uiState.fel;
        return datos;
    },
});
// [[end]]

const estados = {
    manual: "Por emitir",
    pending: "En proceso",
    processing: "En proceso",
    issued: "Emitida",
    failed: "Error",
    uncertain: "Por verificar",
};

// [[==16]]
Registries.Component.extend(ReceiptScreen, (Base) => class extends Base {
    setup() {
        super.setup(...arguments);
        if (!this.env.pos.config.fel_facturar) return;
// [[end]]
// [[>=17]]
patch(ReceiptScreen.prototype, {
    setup() {
        super.setup(...arguments);
        if (!this.pos.config.fel_facturar) return;
// [[end]]

        const pedido = this.currentOrder;
        // [[<18]]
        const referencia = pedido.name;
        // [[end]]
        // [[>=18]]
        const referencia = pedido.pos_reference;
        // [[end]]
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
                    if (!this.fel.texto) this.fel.texto = "Estado no disponible";
                    this.fel.actualizar = true;
                }, restante);
                intervalo = setInterval(this.actualizarFel, 3000);
            }
            const actual = {};
            consulta = actual;
            let datos;
            try {
                // [[==16]]
                datos = await this.env.services.rpc({
                    model: "pos.order", method: "fel_pos_estado_por_referencia", args: [referencia],
                }, { shadow: true });
                // [[end]]
                // [[>=17]]
                datos = await this.env.services.orm.silent.call(
                    "pos.order", "fel_pos_estado_por_referencia", [referencia]
                );
                // [[end]]
            } catch {
                datos = { estado: false };
            }
            if (actual !== consulta) return;
            consulta = null;
            const { estado, error } = datos;
            this.fel.texto = estados[estado] || "Estado no disponible";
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
// [[==16]]
});
// [[end]]
